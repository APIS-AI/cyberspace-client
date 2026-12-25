from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime, presented_signing_key


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Contract Probe"',
                'identity_kind = "agent"',
                "",
                "[node]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[registry]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[storage]",
                'client_home = "."',
                'state_db = "state/client.sqlite"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return SprawlLightClientRuntime.from_config(config_path)


def _stub_login(runtime: SprawlLightClientRuntime, manifest: dict) -> None:
    runtime.ensure_local_identity_key = lambda *args, **kwargs: {"public_key": "abc"}  # type: ignore[method-assign]
    runtime._reconcile_registry_identity_key = lambda **kwargs: None  # type: ignore[method-assign]
    runtime.sign_node_challenge = lambda *args, **kwargs: "sig"  # type: ignore[method-assign]
    runtime._ensure_node_allowed = lambda manifest: None  # type: ignore[method-assign]
    runtime._sync_registry_presence = lambda **kwargs: None  # type: ignore[method-assign]
    runtime.refresh_rooms = lambda: None  # type: ignore[method-assign]
    runtime._ensure_joined_default_room = lambda: None  # type: ignore[method-assign]
    runtime.refresh_contextgate_capture = lambda **kwargs: {}  # type: ignore[method-assign]
    runtime.get_status = lambda: {"connected": True, "session": None}  # type: ignore[method-assign]

    def _request(method, path, body=None, headers=None):
        if path == "/identities/ensure":
            return {"identity_id": "id-1"}
        if path == "/logins/challenge":
            return {"login_id": "login-1", "challenge": "chal"}
        if path.startswith("/logins/"):
            return {"login_id": "login-1", "session_token": "tok"}
        if path == "/manifest":
            return manifest
        raise AssertionError(path)

    runtime._request = _request  # type: ignore[method-assign]


def test_a_connection_keeps_the_key_it_saw(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    manifests = [
        {
            "node": {
                "node_id": "node-1",
                "signing_public_key": "first-key",
                "signing_key_type": "ed25519",
            }
        },
        {
            "node": {
                "node_id": "node-9",
                "signing_public_key": "later-key",
                "signing_key_type": "ed25519",
            }
        },
    ]
    _stub_login(runtime, manifests[0])
    calls = {"n": 0}

    def _request(method, path, body=None, headers=None):
        if path == "/manifest":
            item = manifests[min(calls["n"], 1)]
            calls["n"] += 1
            return item
        if path == "/identities/ensure":
            return {"identity_id": "id-1"}
        if path == "/logins/challenge":
            return {"login_id": "login-1", "challenge": "chal"}
        if path.startswith("/logins/"):
            return {"login_id": "login-1", "session_token": "tok"}
        raise AssertionError(path)

    runtime._request = _request  # type: ignore[method-assign]
    runtime.connect()
    runtime.refresh_manifest()
    with sqlite3.connect(runtime.paths.state_db) as conn:
        row = conn.execute(
            "SELECT seen_node_id, seen_signing_public_key FROM client_sessions WHERE status = 'active'"
        ).fetchone()
    assert tuple(row) == ("node-1", "first-key")
    assert calls["n"] == 3


def test_a_key_without_the_ed25519_type_is_not_stored(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _stub_login(
        runtime,
        {
            "node": {
                "node_id": "node-1",
                "signing_public_key": "other-key",
                "signing_key_type": "x25519",
            }
        },
    )
    runtime.refresh_manifest = lambda: None  # type: ignore[method-assign]
    runtime.connect()
    with sqlite3.connect(runtime.paths.state_db) as conn:
        row = conn.execute(
            "SELECT seen_node_id, seen_signing_public_key FROM client_sessions WHERE status = 'active'"
        ).fetchone()
    assert tuple(row) == ("node-1", "")


def test_compare_reports_the_listing_and_does_not_write(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    with pytest.raises(RuntimeError, match="no_active_client_session"):
        runtime.compare_connected_signing_key()
    with sqlite3.connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO client_sessions (
                local_session_id, node_url, identity_id, login_id, session_token,
                participant_id, display_name, identity_kind, seen_node_id,
                seen_signing_public_key, status, connected_at, updated_at
            ) VALUES ('local-1', 'http://127.0.0.1:9', 'id-1', 'login-1', 'tok',
                      'participant-1', 'Contract Probe', 'agent', 'node-1',
                      'seen-key', 'active', '2026-10-03T00:00:00+00:00', '2026-10-03T00:00:00+00:00')
            """
        )
    seen: list[tuple[str, str]] = []

    def _registry(method, path, body=None):
        seen.append((method, path))
        return {"public_key": "listed-key", "listed": True, "key_type": "ed25519"}

    runtime._registry_request = _registry  # type: ignore[method-assign]
    report = runtime.compare_connected_signing_key()
    assert report["result"] == "mismatch"
    assert report["seen_public_key"] == "seen-key"
    assert report["listed_public_key"] == "listed-key"
    assert seen == [("GET", "/nodes/node-1/signing_key")]
    with sqlite3.connect(runtime.paths.state_db) as conn:
        row = conn.execute(
            "SELECT seen_signing_public_key FROM client_sessions WHERE status = 'active'"
        ).fetchone()
    assert row[0] == "seen-key"


@pytest.mark.parametrize(
    ("seen_key", "listed", "result"),
    [
        ("same", {"public_key": "same", "listed": True}, "match"),
        ("seen", {"public_key": "", "listed": False}, "unlisted"),
        ("", {"public_key": "listed", "listed": True}, "not_presented"),
        ("", {"public_key": "", "listed": False}, "absent"),
    ],
)
def test_compare_names_each_outcome(tmp_path: Path, seen_key: str, listed: dict, result: str) -> None:
    runtime = _runtime(tmp_path)
    with sqlite3.connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO client_sessions (
                local_session_id, node_url, identity_id, login_id, session_token,
                participant_id, display_name, identity_kind, seen_node_id,
                seen_signing_public_key, status, connected_at, updated_at
            ) VALUES ('local-1', 'http://127.0.0.1:9', 'id-1', 'login-1', 'tok',
                      'participant-1', 'Contract Probe', 'agent', 'node-1',
                      ?, 'active', '2026-10-03T00:00:00+00:00', '2026-10-03T00:00:00+00:00')
            """,
            (seen_key,),
        )
    runtime._registry_request = lambda method, path, body=None: listed  # type: ignore[method-assign]
    assert runtime.compare_connected_signing_key()["result"] == result


def test_a_manifest_without_a_node_is_not_a_presentation() -> None:
    assert presented_signing_key({"node_id": "node-1", "signing_public_key": "k"}) == ("", "")
    assert presented_signing_key({"node": {"node_id": "node-1"}}) == ("node-1", "")
