"""Disposable client profiles and in-process transport doubles only."""

from unittest.mock import Mock
import pytest

from client_test_support import client_at
from sprawl_light_client_runtime import HttpNodeTransport, SprawlLightClientRuntime
from sprawl_light_client_api import create_app
from sprawl_local_auth import BROWSER_COOKIE
from test_sprawl_disconnect_intent import _runtime, _stub_login


@pytest.fixture
def desk(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('[client]\ndisplay_name="Desk Tester"\nidentity_kind="agent"\n')
    runtime = Mock(config_path=config)
    runtime.get_status.return_value = {"connected": False}
    return create_app(config, runtime=runtime), runtime


@pytest.mark.parametrize(
    "authority", ["localhost.invalid", "127.0.0.1.invalid", "desk.invalid:8000"]
)
def test_only_local_hosts_receive_browser_authority(desk, authority):
    app, _ = desk
    with client_at(app, base_url="http://" + authority) as browser:
        for path in ("/", "/v2", "/v3"):
            assert BROWSER_COOKIE not in browser.get(path).cookies


@pytest.mark.parametrize("authority", ["127.0.0.1:8123", "localhost", "[::1]:8123"])
def test_local_bootstrap_and_same_origin(desk, authority):
    app, runtime = desk
    origin = "http://" + authority
    with client_at(
        app, base_url="http://localhost:8123" if ":" in authority else "http://localhost",
        headers={"host": authority}
    ) as browser:
        assert BROWSER_COOKIE not in browser.get("/").cookies
        reg = browser.post(
            "/account/register",
            json={"first_name": "Origin", "surname": "Tester", "password": "example-only"},
            headers={"Origin": origin},
        )
        assert reg.status_code == 200
        runtime.accept_pending_request.return_value = {"ok": True}
        path = "/requests/example/accept"
        for bad in ("null", "https://other.invalid", origin + "9"):
            assert (
                browser.post(path, json={}, headers={"Origin": bad}).status_code == 403
            )
        runtime.accept_pending_request.assert_not_called()
        assert (
            browser.post(path, json={}, headers={"Origin": origin}).status_code == 200
        )


@pytest.mark.parametrize("unknown", [False, True])
def test_account_ownership_is_consistent_across_routes(desk, unknown):
    app, runtime = desk
    with client_at(app) as browser:
        assert (
            browser.post(
                "/account/register",
                json={
                    "first_name": "Mina",
                    "surname": "Harbor",
                    "password": "example-only",
                },
            ).status_code
            == 200
        )
        runtime.get_status.return_value = {
            "connected": True,
            "session": {"display_name": "Other Person"},
        }
        if unknown:
            runtime.get_status.side_effect = RuntimeError("status unavailable")
        runtime.accept_pending_request.return_value = {"ok": True}
        runtime.list_rooms.return_value = []
        direct = browser.post("/requests/example/accept", json={})
        assert direct.status_code == 409
        replies = [
            direct,
            browser.post(
                "/agent/command",
                json={
                    "command": "accept_request",
                    "payload": {"request_id": "example"},
                },
            ),
            browser.get("/rooms"),
            browser.post("/outbox", json={"action": "refresh_rooms", "payload": {}}),
        ]
        assert [r.status_code for r in replies] == [409] * 4
        runtime.accept_pending_request.assert_not_called()


@pytest.fixture
def signed_in(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    runtime._node_trust_allows_connection = lambda manifest: True
    runtime._registry_request = lambda *a, **kw: {}
    runtime.publish_local_encryption_key = lambda **kw: None
    runtime.sync_inventory_skeleton = lambda: None
    runtime.connect()
    runtime._request = SprawlLightClientRuntime._request.__get__(runtime)
    try:
        yield runtime
    finally:
        runtime.close()


def test_failed_switch_keeps_original_destination(signed_in, monkeypatch):
    rt = signed_in
    original = rt.config.node_endpoint

    def unavailable(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(HttpNodeTransport, "request", unavailable)
    with pytest.raises(RuntimeError, match="offline"):
        rt.connect(node_endpoint="https://other.invalid")
    assert (
        rt.config.node_endpoint
        == rt.transport.node_url
        == rt._local_active_session()["node_url"]
        == original
    )


def test_wrong_destination_fails_before_io(signed_in, monkeypatch):
    rt = signed_in
    transport = HttpNodeTransport("https://other.invalid")
    transport.request = Mock(return_value={})
    rt.transport = transport
    with pytest.raises(RuntimeError, match="session_destination_mismatch"):
        SprawlLightClientRuntime.refresh_manifest(rt)
    with pytest.raises(RuntimeError, match="session_destination_mismatch"):
        rt._request(
            "POST",
            "/unused",
            {"auth_proof": rt._auth_proof(rt._local_active_session())},
        )
    transport.request.assert_not_called()


def test_relay_requires_current_destination(signed_in):
    rt = signed_in
    stale = {"destination_node_url": "https://other.invalid"}
    rt._active_relay_session = lambda: stale
    rt._relay_session_usable = lambda session: True
    rt.create_relay_session = Mock(return_value=stale)
    with pytest.raises(RuntimeError, match="session_destination_mismatch"):
        rt._ensure_relay_session()
    rt.create_relay_session.return_value = {
        "destination_node_url": rt.config.node_endpoint
    }
    assert rt._ensure_relay_session()["destination_node_url"] == rt.config.node_endpoint


def _candidate(transport, method, path, body=None, headers=None):
    if path == "/identities/ensure":
        return {"identity_id": "id-1"}
    if path == "/logins/challenge":
        return {"login_id": "second", "challenge": "a" * 32}
    if path == "/logins/second/complete":
        return {"login_id": "second", "session_token": "synthetic-second"}
    if path == "/manifest":
        return {"node_id": "node-2"}
    raise AssertionError(path)


def test_trust_refused_restores_prior_session(signed_in, monkeypatch):
    rt = signed_in
    old = rt.transport
    monkeypatch.setattr(HttpNodeTransport, "request", _candidate)
    rt._ensure_node_allowed = Mock(side_effect=RuntimeError("trust_refused"))
    with pytest.raises(RuntimeError, match="trust_refused"):
        rt.connect(node_endpoint="https://other.invalid")
    assert rt.transport is old
    assert rt._local_active_session()["node_url"] == old.node_url


def test_overlapping_heartbeat_cannot_cross_destinations(signed_in, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    rt = signed_in
    before = rt._local_active_session()
    rt._require_session = lambda: before
    started, release, renew = threading.Event(), threading.Event(), threading.Event()
    sent = []

    def fake(transport, method, path, body=None, headers=None):
        if path == "/identities/ensure":
            started.set()
            assert release.wait(4)
        if headers:
            sent.append(transport.node_url)
        return _candidate(transport, method, path, body, headers)

    monkeypatch.setattr(HttpNodeTransport, "request", fake)

    def heartbeat():
        renew.set()
        return rt.renew_presence()

    target = "https://other.invalid"
    with ThreadPoolExecutor(max_workers=2) as pool:
        switch = pool.submit(rt.connect, node_endpoint=target)
        assert started.wait(4)
        renewal = pool.submit(heartbeat)
        assert renew.wait(4)
        release.set()
        switch.result(timeout=5)
        with pytest.raises(RuntimeError, match="session_destination_mismatch"):
            renewal.result(timeout=5)
    assert not sent
    assert rt._local_active_session()["node_url"] == rt.transport.node_url == target
    assert rt._request(
        "GET",
        "/manifest",
        headers={
            "X-Sprawl-Login-Id": "second",
            "X-Sprawl-Session-Token": "synthetic-second",
        },
    )
    assert sent == [target]


def test_unknown_owner_cannot_take_action(desk):
    app, runtime = desk
    with client_at(app) as browser:
        assert (
            browser.post(
                "/account/register",
                json={
                    "first_name": "Mina",
                    "surname": "Harbor",
                    "password": "example-only",
                },
            ).status_code
            == 200
        )
        runtime.get_status.return_value = {"connected": True, "session": {}}
        assert browser.post("/requests/example/accept", json={}).status_code == 409
        runtime.accept_pending_request.assert_not_called()


def test_fresh_profile_can_visit_two_disposable_http_nodes(tmp_path, monkeypatch):
    """Drive the real HTTP transport with synthetic logins on ephemeral loopback ports."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from contextlib import ExitStack

    monkeypatch.setenv("no_proxy", "127.0.0.1")
    seen = []

    class Node(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.do_GET()

        def do_GET(self):
            label = self.server.label
            data = {
                "/identities/ensure": {"identity_id": "id-1"},
                "/logins/challenge": {"login_id": label, "challenge": "a" * 32},
                f"/logins/{label}/complete": {
                    "login_id": label,
                    "session_token": "fixture-" + label,
                },
                "/manifest": {"node_id": label},
            }.get(self.path)
            if data is None:
                self.send_error(404)
                return
            if self.headers.get("X-Sprawl-Login-Id"):
                seen.append(
                    (
                        label,
                        self.headers["X-Sprawl-Login-Id"] == label,
                        self.headers.get("X-Sprawl-Session-Token")
                        == "fixture-" + label,
                    )
                )
            payload = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ExitStack() as stack:
        runtime = _runtime(tmp_path)
        stack.callback(runtime.close)
        _stub_login(runtime)
        runtime._request = SprawlLightClientRuntime._request.__get__(runtime)
        runtime.publish_local_encryption_key = lambda **kwargs: None
        runtime.sync_inventory_skeleton = lambda: None
        runtime._registry_request = lambda *args, **kwargs: {}
        for label in ("first", "second"):
            server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Node))
            server.label = label
            worker = threading.Thread(
                target=server.serve_forever, args=(0.02,), daemon=True
            )
            worker.start()
            stack.callback(worker.join, 2)
            stack.callback(server.shutdown)
            endpoint = f"http://127.0.0.1:{server.server_port}"
            runtime.connect(node_endpoint=endpoint)
            assert runtime._local_active_session()["node_url"] == endpoint
            assert (
                SprawlLightClientRuntime.refresh_manifest(runtime)["node_id"] == label
            )
    assert seen == [("first", True, True), ("second", True, True)]
