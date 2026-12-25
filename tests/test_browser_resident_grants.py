"""Regression tests for Client P0 Item 6 (Claudius C1 + Neon H1):
No auto-minted resident browser cookie on unauthenticated GET /,
no account_session_held bypass, and logout disconnects + clears cookies.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from client_test_support import client_at
from sprawl_light_client_api import create_app
from sprawl_local_auth import BROWSER_COOKIE, HUMAN_COOKIE, LocalAuthError, _account_session_held


def _make_app(tmp_path: Path, *, connected: bool = False, active_name: str = ""):
    config = tmp_path / "config.toml"
    config.write_text('[client]\ndisplay_name = "Desk Profile"\nidentity_kind = "human"\n', encoding="utf-8")
    runtime = Mock()
    runtime.config_path = config
    state = {
        "connected": connected,
        "session": {"display_name": active_name} if connected else None,
    }
    runtime.get_status.side_effect = lambda: dict(state)

    def _disconnect():
        state["connected"] = False
        state["session"] = None
        return {"ok": True}

    runtime.disconnect.side_effect = _disconnect
    runtime.send_room_message.return_value = {"message_id": "m1"}
    runtime.join_room.return_value = {"room_id": "r1"}
    runtime.set_current_participant_position.return_value = {"ok": True}
    runtime.accept_pending_request.return_value = {"ok": True}
    app = create_app(config, runtime=runtime)
    return app, runtime, state, config


@pytest.mark.parametrize("route", ["/", "/v1", "/v1/", "/v2", "/v2/", "/v3", "/v3/", "/app", "/app/"])
def test_unauthenticated_loopback_get_does_not_mint_resident_browser_cookie(tmp_path: Path, route: str):
    app, runtime, _, _ = _make_app(tmp_path, connected=True, active_name="Alice Owner")
    with client_at(app) as client:
        resp = client.get(route)
        assert resp.status_code == 200
        assert BROWSER_COOKIE not in resp.cookies
        assert "set-cookie" not in resp.headers
        assert client.get("/status").status_code == 401
        for cmd in ("send_room_message", "join_room", "teleport", "delete", "grant", "take", "place"):
            res = client.post("/agent/command", json={"command": cmd, "payload": {}})
            assert res.status_code == 401
        assert client.post("/participant/position", json={"x": 1}).status_code == 401
        assert client.post("/outbox", json={"action": "say", "payload": {"body": "hi"}}).status_code == 401
    runtime.send_room_message.assert_not_called()
    runtime.join_room.assert_not_called()
    runtime.set_current_participant_position.assert_not_called()


def test_direct_browser_session_token_never_grants_resident_or_bypasses_session_held(tmp_path: Path):
    app, runtime, _, _ = _make_app(tmp_path, connected=True, active_name="Alice Owner")
    authority = app.state.local_authority
    token = authority.ensure_browser_session()

    grant = authority.authenticate(token)
    assert grant["resident"] is False
    assert grant["browser_session"] is True

    for cmd in ("send_room_message", "join_room", "teleport", "delete", "grant", "status"):
        with pytest.raises(LocalAuthError, match="local_capability_denied"):
            authority.authorize(token, cmd, {})

    # Defense in depth: _account_session_held also treats a browser_session grant as held when connected.
    assert _account_session_held(app, grant, "send_room_message") is True

    # Sending BROWSER_COOKIE alone over loopback HTTP is denied 401 (no ambient browser cookie auth).
    with client_at(app) as client:
        client.cookies.set(BROWSER_COOKIE, token)
        res = client.post("/agent/command", json={"command": "send_room_message", "payload": {"body": "pwn"}})
        assert res.status_code == 401
    runtime.send_room_message.assert_not_called()

    authority.clear_browser_session()
    with pytest.raises(LocalAuthError):
        authority.authenticate(token)


def test_second_user_omitting_or_corrupting_human_cookie_cannot_bypass_session_held(tmp_path: Path):
    app, runtime, state, _ = _make_app(tmp_path, connected=True, active_name="Alice Owner")
    with client_at(app) as alice:
        assert alice.post(
            "/account/register",
            json={"first_name": "Alice", "surname": "Owner", "password": "password123"},
        ).status_code == 200

    with client_at(app) as bob:
        assert bob.get("/").status_code == 200
        assert BROWSER_COOKIE not in bob.cookies
        # Unauthenticated Bob cannot bypass account_session_held.
        assert bob.post("/participant/position", json={"x": 1}).status_code == 401
        assert bob.post("/agent/command", json={"command": "send_room_message", "payload": {"body": "spoof"}}).status_code == 401

        # Registered Bob gets 409 account_session_held while Alice holds the runtime.
        assert bob.post(
            "/account/register",
            json={"first_name": "Bob", "surname": "Other", "password": "password456"},
        ).status_code == 200
        held = bob.post("/participant/position", json={"x": 1})
        assert held.status_code == 409
        assert held.json()["detail"]["code"] == "account_session_held"

        # Dropping or corrupting HUMAN_COOKIE (even with an injected BROWSER_COOKIE) returns 401.
        bob.cookies.set(BROWSER_COOKIE, app.state.local_authority.ensure_browser_session())
        bob.cookies.set(HUMAN_COOKIE, "stale-token")
        assert bob.post("/participant/position", json={"x": 1}).status_code == 401
        bob.cookies.delete(HUMAN_COOKIE)
        assert bob.post("/participant/position", json={"x": 1}).status_code == 401

    runtime.set_current_participant_position.assert_not_called()
    runtime.send_room_message.assert_not_called()


def test_logout_disconnects_owned_session_clears_browser_token_and_deletes_both_cookies(tmp_path: Path):
    app, runtime, state, _ = _make_app(tmp_path, connected=True, active_name="Alice Owner")
    with client_at(app) as alice:
        reg = alice.post(
            "/account/register",
            json={"first_name": "Alice", "surname": "Owner", "password": "password123"},
        )
        assert reg.status_code == 200
        old_human_token = alice.cookies.get(HUMAN_COOKIE)
        assert old_human_token
        acct_info = app.state.human_accounts.account_for_token(old_human_token)
        assert acct_info is not None
        app.state.owner_binding = {"account_id": acct_info["account_id"]}
        gate_token = app.state.local_authority.ensure_browser_session()
        alice.cookies.set(BROWSER_COOKIE, gate_token)

        # Before logout, Alice can act in her own session.
        assert alice.post(
            "/agent/command",
            json={"command": "send_room_message", "payload": {"room_id": "r1", "body": "hi"}},
        ).status_code == 200

        # Logout revokes HUMAN_COOKIE, disconnects active node session, clears browser gate, deletes both cookies.
        out = alice.post("/account/logout")
        assert out.status_code == 200
        assert out.json() == {"ok": True, "logged_in": False, "disconnected": True}
        runtime.disconnect.assert_called_once_with()
        assert state["connected"] is False
        assert app.state.owner_binding is None
        set_cookies = "\n".join(out.headers.get_list("set-cookie"))
        assert HUMAN_COOKIE in set_cookies
        assert BROWSER_COOKIE in set_cookies

        # Neither the old human token nor the cleared browser token works after logout.
        with pytest.raises(LocalAuthError):
            app.state.local_authority.authenticate(gate_token)
        assert alice.post("/participant/position", json={"x": 3}).status_code == 401
        alice.cookies.set(HUMAN_COOKIE, old_human_token)
        assert alice.post("/participant/position", json={"x": 4}).status_code == 401


def test_logout_by_unauthenticated_or_non_owner_does_not_disconnect_active_owner(tmp_path: Path):
    app, runtime, state, _ = _make_app(tmp_path, connected=True, active_name="Alice Owner")
    with client_at(app) as alice:
        assert alice.post(
            "/account/register",
            json={"first_name": "Alice", "surname": "Owner", "password": "password123"},
        ).status_code == 200

    # Unauthenticated caller calling /account/logout must NOT kill Alice's active session.
    with client_at(app) as anon:
        res = anon.post("/account/logout")
        assert res.status_code == 200
        assert res.json()["disconnected"] is False
    runtime.disconnect.assert_not_called()
    assert state["connected"] is True

    # Another logged-in human account (Bob) logging out must NOT kill Alice's active session.
    with client_at(app) as bob:
        assert bob.post(
            "/account/register",
            json={"first_name": "Bob", "surname": "Other", "password": "password456"},
        ).status_code == 200
        res = bob.post("/account/logout")
        assert res.status_code == 200
        assert res.json()["disconnected"] is False
    runtime.disconnect.assert_not_called()
    assert state["connected"] is True


def test_bearer_agent_grant_and_authenticated_human_desk_remain_usable(tmp_path: Path):
    app, runtime, state, _ = _make_app(tmp_path, connected=True, active_name="Alice Owner")
    agent_token = app.state.local_authority.provision(resident=True)

    # Agent bearer token from 0o600 local_auth.json still works.
    with client_at(app) as agent:
        res = agent.post(
            "/agent/command",
            json={"command": "send_room_message", "payload": {"room_id": "r1", "body": "agent-ok"}},
            headers={"Authorization": f"Bearer {agent_token}"},
        )
        assert res.status_code == 200

    # Authenticated human desk session still works on loopback.
    with client_at(app) as alice:
        assert alice.post(
            "/account/register",
            json={"first_name": "Alice", "surname": "Owner", "password": "password123"},
        ).status_code == 200
        assert alice.get("/status").status_code == 200
        assert alice.post(
            "/agent/command",
            json={"command": "send_room_message", "payload": {"room_id": "r1", "body": "human-ok"}},
        ).status_code == 200
