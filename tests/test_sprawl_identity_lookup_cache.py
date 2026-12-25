from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sprawl_light_client_runtime import IDENTITY_LOOKUP_CACHE_TTL, SprawlLightClientRuntime


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Cache Probe"',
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


def _identity(identity_id: str, *, name: str) -> dict[str, object]:
    return {
        "identity_id": identity_id,
        "canonical_name_display": name,
        "public_display_name": name,
        "authoritative_display_name": name,
        "display_badge_glyph": "",
        "updated_at": "2026-11-27T00:00:00+00:00",
        "badges": [],
        "profile": {},
        "authority_flags": [],
        "active_badge": None,
        "surname_overlay": "",
        "active_network_group_id": "",
        "active_network_group": None,
    }


def _insert_session(runtime: SprawlLightClientRuntime) -> None:
    now = "2026-11-27T00:00:00+00:00"
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO client_sessions (
                local_session_id, node_url, identity_id, login_id, session_token,
                participant_id, display_name, identity_kind, status, connected_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "local-1",
                "http://127.0.0.1:9",
                "id-self",
                "login-1",
                "tok",
                "part-1",
                "Self",
                "agent",
                "active",
                now,
                now,
            ),
        )
        conn.commit()


def _stub_registry(runtime: SprawlLightClientRuntime) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    def _registry_request(method, path, body=None):
        del body
        calls.append((method, path))
        if method == "GET" and path.startswith("/identities/") and path.count("/") == 2:
            identity_id = path.rsplit("/", 1)[-1]
            record = _identity(identity_id, name="Ada Lovelace" if identity_id == "id-self" else "Other")
            if identity_id == "id-other":
                record["profile"] = {"image": {
                    "url": "/media/users/profile/portrait/id-other.webp",
                    "variants": {"thumb": {"url": "/media/users/profile/portrait/id-other~thumb.webp"}},
                }}
            return record
        if method == "POST" and path.endswith("/badges/active"):
            return {"ok": True}
        raise AssertionError((method, path))

    runtime._registry_request = _registry_request  # type: ignore[method-assign]
    return calls


def _gets(calls: list[tuple[str, str]]) -> list[str]:
    return [path for method, path in calls if method == "GET"]


def test_repeated_session_reads_fetch_an_identity_once(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        first = runtime._active_session()
        second = runtime._active_session()
        assert first is not None and second is not None
        assert first["authoritative_display_name"] == "Ada Lovelace"
        assert second["authoritative_display_name"] == "Ada Lovelace"
        assert _gets(calls) == ["/identities/id-self"]
    finally:
        runtime.close()


def test_a_direct_lookup_still_asks_the_registry(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        calls = _stub_registry(runtime)
        runtime.lookup_registry_identity("id-self")
        runtime.lookup_registry_identity("id-self")
        assert _gets(calls) == ["/identities/id-self", "/identities/id-self"]
    finally:
        runtime.close()


def test_participant_names_reuse_the_same_identity_body(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        first = runtime._lookup_identity_display_map(["id-other"])
        second = runtime._lookup_identity_display_map(["id-other"])
        assert first["id-other"] == "Other"
        assert second["id-other"] == "Other"
        people = runtime._sanitize_participant_items([
            dict(identity_id=uid, participant_id=uid, portrait_url="https://unexpected.invalid")
            for uid in ("id-self", "id-other")
        ])
        by_id = {p["identity_id"]: p for p in people}
        assert "portrait_url" not in by_id["id-self"]
        assert by_id["id-other"]["portrait_url"] == "/media/users/profile/portrait/id-other~thumb.webp"
        assert _gets(calls) == ["/identities/id-other"]
    finally:
        runtime.close()


def test_a_cached_identity_is_read_again_after_the_heartbeat_interval(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        runtime._active_session()
        with runtime._identity_lookup_cache_lock:
            _fetched_at, payload = runtime._identity_lookup_cache["id-self"]
            runtime._identity_lookup_cache["id-self"] = (
                datetime.now(UTC) - IDENTITY_LOOKUP_CACHE_TTL - timedelta(seconds=1),
                payload,
            )
        runtime._active_session()
        assert _gets(calls) == ["/identities/id-self", "/identities/id-self"]
    finally:
        runtime.close()


def test_setting_the_active_badge_drops_the_cached_identity(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        runtime._signed_registry_claims = lambda **_kwargs: {  # type: ignore[method-assign]
            "signed_at": "t",
            "nonce": "n",
            "auth_signature": "s",
        }
        runtime._active_session()
        runtime.set_registry_active_badge(identity_id="id-self", badge_id="badge-1")
        runtime._active_session()
        assert _gets(calls) == ["/identities/id-self", "/identities/id-self"]
    finally:
        runtime.close()


def test_presence_sync_does_not_fetch_an_identity(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        runtime._last_registry_presence_heartbeat_at = datetime.now(UTC)
        runtime._sync_registry_presence()
        runtime.heartbeat_registry_identity_presence()
        assert _gets(calls) == []
        assert calls == []
    finally:
        runtime.close()


def test_an_in_flight_identity_read_does_not_restore_a_dropped_body(tmp_path: Path) -> None:
    """A lookup that started before a drop must not put the old body back."""
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        started = threading.Event()
        release = threading.Event()
        calls: list[tuple[str, str]] = []

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "GET" and path == "/identities/id-self":
                if len(_gets(calls)) == 1:
                    started.set()
                    assert release.wait(timeout=5)
                    return _identity("id-self", name="Old Name")
                return _identity("id-self", name="New Name")
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        holder: dict[str, object] = {}

        def _read() -> None:
            holder["session"] = runtime._active_session()

        worker = threading.Thread(target=_read)
        worker.start()
        assert started.wait(timeout=5)
        runtime._drop_cached_registry_identity("id-self")
        release.set()
        worker.join(timeout=5)
        assert not worker.is_alive()
        stale = holder["session"]
        assert isinstance(stale, dict)
        assert stale["authoritative_display_name"] == "Old Name"
        fresh = runtime._active_session()
        assert fresh is not None
        assert fresh["authoritative_display_name"] == "New Name"
        assert _gets(calls) == ["/identities/id-self", "/identities/id-self"]
    finally:
        release.set()
        runtime.close()


def test_local_session_reads_do_not_fetch_an_identity(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        runtime._request = lambda *_args, **_kwargs: {"card": {"card": "world"}}  # type: ignore[method-assign]
        runtime._invoke_node_action = lambda *_args, **_kwargs: {  # type: ignore[method-assign]
            "item": {"owner_identity_id": "id-self"}
        }
        with runtime._connect(runtime.paths.state_db) as conn:
            conn.execute(
                """
                INSERT INTO room_memberships (
                    room_id, participant_id, identity_id, role_label,
                    membership_state, raw_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "room-1",
                    "part-1",
                    "id-self",
                    "Self",
                    "joined",
                    "{}",
                    "2026-11-27T00:00:00+00:00",
                ),
            )
            conn.commit()
        session = runtime._require_session()
        assert session["identity_id"] == "id-self"
        assert session["login_id"] == "login-1"
        runtime.refresh_manifest()
        card = runtime.fetch_scene_card("world")
        assert card.get("card") == "world"
        inspected = runtime.inspect_object("obj-1")
        assert inspected["viewer_can_edit"] is True
        status = runtime.get_compact_status()
        assert status["connected"] is True
        assert _gets(calls) == []
    finally:
        runtime.close()


def test_a_display_name_still_refreshes_through_the_identity_cache(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls = _stub_registry(runtime)
        first = runtime._active_session_display_name()
        second = runtime._active_session_display_name()
        assert first == "Ada Lovelace"
        assert second == "Ada Lovelace"
        assert _gets(calls) == ["/identities/id-self"]
    finally:
        runtime.close()


def _names(identity_id: str) -> dict[str, str]:
    return {
        "id-self": "Old Badge",
        "id-other": "Other",
    }.get(identity_id, identity_id)


def test_a_badge_revocation_on_the_feed_replaces_the_cached_badge_inside_the_ttl(tmp_path: Path) -> None:
    """A security row drops the badge before the 30-second cache expires."""
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls: list[tuple[str, str]] = []
        names = {"id-self": "Old Badge"}

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "GET" and path == "/identities/id-self":
                return _identity("id-self", name=names["id-self"])
            if method == "GET" and path == "/identities/changes":
                names["id-self"] = "New Badge"
                return {
                    "items": [
                        {
                            "seq": 4,
                            "identity_id": "id-self",
                            "change_kind": "badge_revoked",
                            "is_security_sensitive": True,
                            "updated_at": "2026-11-27T00:00:01+00:00",
                        }
                    ],
                    "cursor": "v1:epoch:4",
                }
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        assert runtime._active_session_display_name() == "Old Badge"
        with runtime._identity_lookup_cache_lock:
            fetched_at, _payload = runtime._identity_lookup_cache["id-self"]
        assert datetime.now(UTC) - fetched_at < IDENTITY_LOOKUP_CACHE_TTL
        runtime.poll_identity_changes()
        assert runtime._active_session_display_name() == "New Badge"
        assert _gets(calls) == [
            "/identities/id-self",
            "/identities/changes",
            "/identities/id-self",
        ]
        runtime._active_session_display_name()
        assert _gets(calls) == [
            "/identities/id-self",
            "/identities/changes",
            "/identities/id-self",
        ]
    finally:
        runtime.close()


def test_a_presentation_change_is_read_on_the_next_display(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        calls: list[tuple[str, str]] = []
        names = {"id-other": "Other"}

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "GET" and path == "/identities/id-other":
                return _identity("id-other", name=names["id-other"])
            if method == "GET" and path == "/identities/changes":
                names["id-other"] = "Renamed"
                return {
                    "items": [
                        {
                            "seq": 2,
                            "identity_id": "id-other",
                            "change_kind": "presentation_changed",
                            "is_security_sensitive": False,
                            "updated_at": "2026-11-27T00:00:01+00:00",
                        }
                    ],
                    "cursor": "v1:epoch:2",
                }
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        assert runtime._cached_registry_identity("id-other")["authoritative_display_name"] == "Other"
        runtime.poll_identity_changes()
        assert _gets(calls) == ["/identities/id-other", "/identities/changes"]
        assert runtime._cached_registry_identity("id-other")["authoritative_display_name"] == "Renamed"
        assert _gets(calls) == [
            "/identities/id-other",
            "/identities/changes",
            "/identities/id-other",
        ]
    finally:
        runtime.close()


def test_an_uncached_change_does_not_fetch_that_identity(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        calls: list[tuple[str, str]] = []

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "GET" and path == "/identities/changes":
                return {
                    "items": [
                        {
                            "seq": 1,
                            "identity_id": "id-other",
                            "change_kind": "badge_revoked",
                            "is_security_sensitive": True,
                            "updated_at": "2026-11-27T00:00:01+00:00",
                        }
                    ],
                    "cursor": "v1:epoch:1",
                }
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        runtime.poll_identity_changes()
        assert _gets(calls) == ["/identities/changes"]
    finally:
        runtime.close()


def test_cursor_expired_refreshes_the_signed_in_identity_only(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls: list[tuple[str, str]] = []
        names = {"id-self": "Old Badge", "id-other": "Other"}

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "GET" and path.startswith("/identities/changes"):
                if path == "/identities/changes?since=v1%3Aepoch%3A3":
                    names["id-self"] = "New Badge"
                    raise RuntimeError(
                        json.dumps(
                            {
                                "detail": {
                                    "code": "cursor_expired",
                                    "cursor": "v1:epoch:9",
                                    "resynchronize": "mark_stale",
                                }
                            }
                        )
                    )
                if path == "/identities/changes?since=v1%3Aepoch%3A9":
                    return {"items": [], "cursor": "v1:epoch:9"}
                raise AssertionError((method, path))
            if method == "GET" and path.startswith("/identities/") and path.count("/") == 2:
                identity_id = path.rsplit("/", 1)[-1]
                return _identity(identity_id, name=names[identity_id])
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        runtime._store_identity_change_cursor("v1:epoch:3")
        runtime._cached_registry_identity("id-self")
        runtime._cached_registry_identity("id-other")
        runtime.poll_identity_changes()
        assert runtime._active_session_display_name() == "New Badge"
        assert _gets(calls) == [
            "/identities/id-self",
            "/identities/id-other",
            "/identities/changes?since=v1%3Aepoch%3A3",
            "/identities/id-self",
        ]
        assert runtime._cached_registry_identity("id-other")["authoritative_display_name"] == "Other"
        assert _gets(calls)[-1] == "/identities/id-other"
        runtime.poll_identity_changes()
        assert _gets(calls)[-1] == "/identities/changes?since=v1%3Aepoch%3A9"
    finally:
        runtime.close()


def test_a_failed_change_poll_keeps_the_cursor_and_the_cached_body(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        calls: list[tuple[str, str]] = []

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "GET" and path == "/identities/id-self":
                return _identity("id-self", name="Old Badge")
            if method == "GET" and path.startswith("/identities/changes"):
                raise RuntimeError("registry_unavailable")
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        runtime._store_identity_change_cursor("v1:epoch:3")
        assert runtime._cached_registry_identity("id-self")["authoritative_display_name"] == "Old Badge"
        try:
            runtime.poll_identity_changes()
        except RuntimeError as exc:
            assert str(exc) == "registry_unavailable"
        else:
            raise AssertionError("poll should fail")
        assert runtime._load_identity_change_cursor() == "v1:epoch:3"
        assert runtime._cached_registry_identity("id-self")["authoritative_display_name"] == "Old Badge"
        assert _gets(calls) == [
            "/identities/id-self",
            "/identities/changes?since=v1%3Aepoch%3A3",
        ]
    finally:
        runtime.close()


def test_a_presence_heartbeat_polls_the_change_feed(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _insert_session(runtime)
        calls: list[tuple[str, str]] = []

        def _registry_request(method, path, body=None):
            del body
            calls.append((method, path))
            if method == "POST" and path.endswith("/heartbeat"):
                return {"ok": True}
            if method == "GET" and path == "/identities/changes":
                return {"items": [], "cursor": "v1:epoch:1"}
            raise AssertionError((method, path))

        runtime._registry_request = _registry_request  # type: ignore[method-assign]
        runtime._signed_registry_claims = lambda **_kwargs: {}  # type: ignore[method-assign]
        runtime._load_manifest = lambda: {}  # type: ignore[method-assign]
        result = runtime.heartbeat_registry_identity_presence(force=True)
        assert result == {"ok": True}
        assert [path for method, path in calls if method == "GET"] == ["/identities/changes"]
        assert runtime._load_identity_change_cursor() == "v1:epoch:1"
    finally:
        runtime.close()
