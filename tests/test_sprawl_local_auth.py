from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from client_test_support import client_at
from sprawl_local_auth import LocalAuthority, LocalAuthError


@pytest.fixture
def profile(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[client]\ndisplay_name = "Hester Tester"\nidentity_kind = "agent"\n')
    authority = LocalAuthority(path)
    token = authority.provision(operations=["kick_room_participant", "http:post:/rooms/{room_id}/kick"])
    return path, authority, token


def test_credentials_profile_revocation_and_claims(profile, tmp_path):
    path, authority, token = profile
    authority.authorize(token, " status ")
    authority.authorize(token, " KICK_ROOM_PARTICIPANT ")
    for bad in (None, "", "wrong"):
        with pytest.raises(LocalAuthError):
            authority.authorize(bad, "status")
    for payload in ({"scope": "admin"}, {"config_path": str(path)}, {"display_name": "Other Tester"}):
        with pytest.raises(LocalAuthError):
            authority.authorize(token, "connect", payload)
    other = tmp_path / "other"
    other.mkdir()
    other_path = other / "config.toml"
    other_path.write_text(path.read_text())
    other_auth = LocalAuthority(other_path)
    other_auth.provision()
    with pytest.raises(LocalAuthError):
        other_auth.authorize(token, "status")
    grants = json.loads(authority.path.read_text())
    grants["credentials"][0]["revoked"] = True
    authority.path.write_text(json.dumps(grants))
    with pytest.raises(LocalAuthError):
        authority.authorize(token, "status")


def test_resident_aliases_and_unknown_commands(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[client]\n")
    authority = LocalAuthority(path)
    token = authority.provision()
    for command in (
        " SUBSCRIPTIONS ",
        "requests",
        "quit",
        "set_participant_position",
        "opening_room",
    ):
        authority.authorize(token, command)
    for command in (
        "send_direct_message",
        "direct_messages_card",
        "kick_room_participant",
        "set_governing_group",
        "set_plugin_role_policy",
        "start_plugin_resident",
        "stop_plugin_resident",
        "plugin_resident_status",
        "new_admin_verb",
    ):
        with pytest.raises(LocalAuthError):
            authority.authorize(token, command)


@pytest.mark.parametrize("browser", [False, True])
def test_http_boundary_rejects_before_effects(profile, browser):
    from sprawl_agent_client_api import create_app as agent_app
    from sprawl_light_client_api import create_app as human_app
    path, authority, token = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.get_compact_status.return_value = {"connected": False}
    runtime.get_status.return_value = {"connected": False}
    runtime.connect.return_value = {"connected": True}
    app = (human_app if browser else agent_app)(path, runtime=runtime)
    # No lifespan: the test must not start a background presence thread.
    client = client_at(app)
    assert client.get("/health").json() == {
        "ok": True,
        "service": "sprawl-light-client" if browser else "sprawl-agent-client",
        "profile_id": authority.profile,
    }
    runtime.assert_not_called()
    for route, body in (("/agent/command", {"command": "connect"}), ("/connect", {})):
        runtime.reset_mock()
        assert client.post(route, json=body).status_code == 401
        assert runtime.mock_calls == []
    headers = {"Authorization": "Bearer " + token}
    assert client.get("/status", headers=headers).status_code == 200
    for command in ("ban_room_identity", "set_governing_group", "set_plugin_role_policy"):
        runtime.reset_mock()
        response = client.post("/agent/command", headers=headers, json={"command": command})
        assert response.status_code == 403
        assert runtime.mock_calls == []
    runtime.reset_mock()
    response = client.post("/agent/command", headers=headers, json={
        "command": "connect", "payload": {"config_path": "another-profile"}
    })
    assert response.status_code == 403
    assert runtime.mock_calls == []
    response = client.post("/agent/command", headers=headers, json={"command": "status", "scope": "admin"})
    assert response.status_code == 400
    if browser:
        response = client.post("/rooms/test/ban", headers=headers, json={})
        assert response.status_code == 403


def test_human_page_opens_a_loopback_session(profile):
    from sprawl_light_client_api import create_app
    path, _, _ = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.get_status.return_value = {"connected": False}
    runtime.list_available_registry_surnames.return_value = {
        "items": [{"surname_display": "Nova", "surname_key": "nova"}],
        "count": 1,
    }
    app = create_app(path, runtime=runtime)
    local = client_at(app)
    page = local.get("/")
    assert page.status_code == 200
    assert "sprawl_browser_session" not in page.cookies
    assert "Local runtime access token" not in local.get("/app.js").text
    assert local.get("/status").status_code == 401
    listed = local.get("/registry/surnames/available")
    assert listed.status_code == 200
    assert listed.json()["items"] == [{"surname_display": "Nova", "surname_key": "nova"}]
    # Registering a human account on loopback issues the authenticated human session cookie.
    registered = local.post(
        "/account/register",
        json={"first_name": "Mina", "surname": "Harbor", "password": "password1"},
    )
    assert registered.status_code == 200
    assert "HttpOnly" in registered.headers["set-cookie"]
    assert "sprawl_human_session" in local.cookies
    assert local.get("/status").status_code == 200
    catalog = local.get("/registry/surnames")
    assert catalog.status_code == 403
    assert catalog.json()["detail"]["code"] == "local_capability_denied"
    denied = local.post("/agent/command", json={"command": "connect", "payload": {"config_path": "another-profile"}})
    assert denied.status_code == 403
    remote = client_at(app, "203.0.113.4")
    assert "set-cookie" not in remote.get("/").headers
    assert remote.get("/status").status_code == 401
    assert remote.get("/registry/surnames/available").status_code == 200
    assert remote.get("/registry/surnames").status_code == 401


def test_browser_session_may_open_the_starting_room(profile):
    from sprawl_light_client_api import create_app

    path, _, _ = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.get_status.return_value = {
        "connected": True,
        "current_room_id": "room-public",
        "session": {"display_name": "Mina Harbor"},
    }
    runtime.enter_opening_room.return_value = {
        "room_id": "room-public",
        "joined": False,
        "reason": "already_placed",
    }
    app = create_app(path, runtime=runtime)
    local = client_at(app)
    assert local.get("/v2").status_code == 200
    assert "sprawl_browser_session" not in local.cookies
    # Unauthenticated loopback page load cannot invoke resident commands.
    unauth = local.post("/agent/command", json={"command": "opening_room", "payload": {}})
    assert unauth.status_code == 401
    runtime.enter_opening_room.assert_not_called()
    # Authenticated human session can open the starting room.
    assert local.post(
        "/account/register",
        json={"first_name": "Mina", "surname": "Harbor", "password": "password1"},
    ).status_code == 200
    opened = local.post("/agent/command", json={"command": "opening_room", "payload": {}})
    assert opened.status_code == 200
    assert opened.json()["result"]["room_id"] == "room-public"
    runtime.enter_opening_room.assert_called_once_with()


def test_daemon_rejects_before_recovery(profile, monkeypatch):
    import sprawl_agent_daemon as module
    _, authority, token = profile
    daemon = object.__new__(module.SprawlAgentDaemon)
    daemon.local_authority = authority
    daemon._run_with_session_recovery = Mock()
    emit = Mock()
    monkeypatch.setattr(module, "_emit", emit)
    for line in ('hello', '[]', '{"command":"stop"}', '{"command":"connect","local_token":"wrong"}'):
        daemon.handle_command(line)
    daemon._run_with_session_recovery.assert_not_called()
    daemon.handle_command(json.dumps({"command": "status", "local_token": token}))
    daemon._run_with_session_recovery.assert_called_once()
    assert token not in str(emit.mock_calls)


def test_mcp_denies_before_context_or_fallback(profile, monkeypatch):
    import sprawl_agent_mcp_server as module
    path, _, token = profile
    config = module.McpServerConfig(path)
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", token)
    context = Mock()
    monkeypatch.setattr(module, "_context_for", context)
    monkeypatch.setattr(module, "_daemon_available", Mock(side_effect=LocalAuthError()))
    with pytest.raises(LocalAuthError):
        module.call_tool(config, "cyberspace.status", {})
    context.assert_not_called()
    with pytest.raises(LocalAuthError):
        module.call_tool(config, "cyberspace.connect", {"display_name": "Other Tester"})
    context.assert_not_called()


def test_auth_store_permissions_and_reprovision(profile):
    _, authority, token = profile
    with pytest.raises(LocalAuthError):
        authority.provision()
    authority.path.chmod(0o644)
    with pytest.raises(LocalAuthError):
        authority.authenticate(token)


def test_rotation_revokes_only_old_credential(profile):
    import hashlib
    _, authority, old_token = profile
    new_token = authority.issue(resident=True)
    authority.revoke(hashlib.sha256(old_token.encode()).hexdigest())
    with pytest.raises(LocalAuthError, match="local_auth_invalid"):
        authority.authorize(old_token, "status")
    authority.authorize(new_token, "status")


def test_admin_alias_uses_canonical_grant(profile):
    _, authority, _ = profile
    token = authority.issue(operations=["set_governing_group"])
    authority.authorize(token, "set_node_governing_group")
    authority.authorize(token, " SET_GOVERNING_GROUP ")
    with pytest.raises(LocalAuthError):
        authority.authorize(token, "set_plugin_role_policy")


def test_contextgate_scope_is_domain_not_authority(profile):
    _, authority, token = profile
    authority.authorize(token, "contextgate_focus", {"scope": "requests", "action": "set_ttl"})
    for command, payload in [
        ("contextgate_focus", {"scope": "admin"}),
        ("contextgate_focus", {"scope": ["requests"]}),
        ("status", {"scope": "requests"}),
        ("contextgate_focus", {"scope": "requests", "scopes": ["admin"]}),
    ]:
        with pytest.raises(LocalAuthError):
            authority.authorize(token, command, payload)


def test_browser_multipart_requires_explicit_grant(profile):
    from sprawl_light_client_api import create_app
    path, authority, _ = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.upload_registry_identity_profile_portrait.return_value = {"uploaded": True}
    client = client_at(create_app(path, runtime=runtime))
    token = authority.issue(resident=True)
    headers = {"Authorization": "Bearer " + token}
    response = client.post("/profile/portrait", headers=headers,
                           files={"file": ("portrait.png", b"image", "image/png")})
    assert response.status_code == 403
    runtime.upload_registry_identity_profile_portrait.assert_not_called()
    token = authority.issue(operations=["http:post:/profile/portrait"])
    response = client.post("/profile/portrait", headers={"Authorization": "Bearer " + token},
                           files={"file": ("portrait.png", b"image", "image/png")})
    assert response.status_code == 200
    runtime.upload_registry_identity_profile_portrait.assert_called_once()


def test_browser_admin_alternate_route_uses_same_grant(profile):
    from sprawl_light_client_api import create_app
    path, authority, _ = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.set_node_governing_group.return_value = {"group_id": "group-1"}
    client = client_at(create_app(path, runtime=runtime))
    token = authority.issue(operations=["set_governing_group"])
    response = client.post("/node/governance/group",
                           headers={"Authorization": "Bearer " + token},
                           json={"group_id": "group-1"})
    assert response.status_code == 200
    runtime.set_node_governing_group.assert_called_once()


def test_outbox_checks_inner_operation_and_profile(profile):
    from sprawl_light_client_api import create_app
    path, authority, _ = profile
    runtime = Mock()
    runtime.config_path = path
    client = client_at(create_app(path, runtime=runtime))
    token = authority.issue(resident=True, operations=["http:post:/outbox"])
    headers = {"Authorization": "Bearer " + token}
    for action, payload in [
        ("connect", {"display_name": "Other Tester"}),
        ("delete_room", {"room_id": "room-1"}),
        ("unknown", {}),
    ]:
        response = client.post("/outbox", headers=headers,
                               json={"action": action, "payload": payload})
        assert response.status_code == 403
    runtime.handle_outbox_action.assert_not_called()
    runtime.handle_outbox_action.return_value = {"message_id": "message-1"}
    response = client.post("/outbox", headers=headers,
                           json={"action": "say", "payload": {"room_id": "room-1", "body": "hi"}})
    assert response.status_code == 200
    runtime.handle_outbox_action.assert_called_once()


@pytest.mark.parametrize("browser", [False, True])
def test_http_invalid_revoked_and_wrong_profile_have_no_effects(profile, tmp_path, browser):
    import hashlib
    from sprawl_agent_client_api import create_app as agent_app
    from sprawl_light_client_api import create_app as human_app

    path, authority, token = profile
    other = tmp_path / "other"
    other.mkdir()
    other_path = other / "config.toml"
    other_path.write_text("[client]\n")
    wrong_profile_token = LocalAuthority(other_path).provision()
    authority.revoke(hashlib.sha256(token.encode()).hexdigest())
    runtime = Mock()
    runtime.config_path = path
    client = client_at((human_app if browser else agent_app)(path, runtime=runtime))
    for rejected in ("unrecognized-test-credential", token, wrong_profile_token):
        runtime.reset_mock()
        response = client.post("/agent/command",
                               headers={"Authorization": "Bearer " + rejected},
                               json={"command": "connect"})
        assert response.status_code == 401
        assert runtime.mock_calls == []
        assert rejected not in response.text


def test_fifo_sender_denies_before_forwarding(profile, monkeypatch):
    import sprawl_agent_send as module

    path, authority, _ = profile
    token = authority.issue(resident=True)
    fifo = authority.home / "ipc" / "agent_control.fifo"
    fifo.parent.mkdir()
    # Existence is sufficient: os.open must never be reached on a denied command.
    fifo.touch()
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", token)
    open_fifo = Mock(side_effect=AssertionError("must not forward"))
    # Patch only the sender's os object; LocalAuthority still needs real file reads.
    monkeypatch.setattr(module, "os", SimpleNamespace(open=open_fifo))
    with pytest.raises(LocalAuthError, match="local_capability_denied"):
        module.main(["--config", str(path), "--no-wait",
                     "--json", '{"command":"set_governing_group","group_id":"group-1"}'])
    open_fifo.assert_not_called()


def test_resident_process_commands_need_an_explicit_grant(profile):
    from sprawl_light_client_api import create_app

    path, authority, _ = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.start_plugin_resident.return_value = {"plugin_id": "gate", "phase": "starting"}
    runtime.stop_plugin_resident.return_value = {"plugin_id": "gate", "phase": "stopped"}
    runtime.plugin_resident_status.return_value = {"plugin_id": "gate", "phase": "absent"}
    client = client_at(create_app(path, runtime=runtime))
    resident = authority.issue(resident=True)
    headers = {"Authorization": "Bearer " + resident}
    start_body = {
        "plugin_id": "gate",
        "lifetime_seconds": 60,
        "signals": ["resident.wake"],
    }
    assert client.post("/plugins/resident/start", headers=headers, json=start_body).status_code == 403
    assert client.post(
        "/plugins/resident/stop", headers=headers, json={"plugin_id": "gate"}
    ).status_code == 403
    assert client.get("/plugins/gate/resident", headers=headers).status_code == 403
    denied = client.post(
        "/agent/command",
        headers=headers,
        json={"command": "start_plugin_resident", "payload": start_body},
    )
    assert denied.status_code == 403
    runtime.start_plugin_resident.assert_not_called()
    runtime.stop_plugin_resident.assert_not_called()
    runtime.plugin_resident_status.assert_not_called()

    token = authority.issue(
        operations=[
            "start_plugin_resident",
            "stop_plugin_resident",
            "plugin_resident_status",
        ]
    )
    granted = {"Authorization": "Bearer " + token}
    started = client.post("/plugins/resident/start", headers=granted, json=start_body)
    assert started.status_code == 200
    runtime.start_plugin_resident.assert_called_once_with(
        plugin_id="gate",
        lifetime_seconds=60,
        signals=["resident.wake"],
        scope=None,
        backoff_seconds=None,
    )
    stopped = client.post(
        "/agent/command",
        headers=granted,
        json={"command": "stop_plugin_resident", "payload": {"plugin_id": "gate"}},
    )
    assert stopped.status_code == 200
    runtime.stop_plugin_resident.assert_called_once_with(plugin_id="gate")
    status = client.get("/plugins/gate/resident", headers=granted)
    assert status.status_code == 200
    assert status.json()["item"]["phase"] == "absent"
    runtime.plugin_resident_status.assert_called_once_with(plugin_id="gate")


def test_a_human_account_does_not_act_through_another_session(profile):
    from sprawl_light_client_api import create_app

    path, _, token = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.get_status.return_value = {
        "connected": True,
        "session": {"display_name": "Other Person"},
    }
    runtime.get_compact_status.return_value = {"connected": False}
    runtime.disconnect.return_value = {"ok": True}
    runtime.connect.return_value = {"connected": False}
    app = create_app(path, runtime=runtime)
    client = client_at(app)
    registered = client.post(
        "/account/register",
        json={"first_name": "Mina", "surname": "Harbor", "password": "password1"},
    )
    assert registered.status_code == 200
    held = client.post("/participant/position", json={"x": 1})
    assert held.status_code == 409
    assert held.json()["detail"]["code"] == "account_session_held"
    assert held.json()["detail"]["hint"] == (
        "This client is connected as someone else. Connect to take the node."
    )
    for command in ("status", "ping", "disconnect"):
        response = client.post("/agent/command", json={"command": command})
        assert response.status_code != 409
    connect = client.post("/agent/command", json={"command": "connect", "payload": {}})
    assert connect.status_code != 409
    runtime.get_status.return_value = {"connected": False, "session": None}
    released = client.post("/participant/position", json={"x": 1})
    assert released.status_code != 409
    runtime.get_status.return_value = {
        "connected": True,
        "session": {"display_name": "Mina Harbor"},
    }
    own = client.post("/participant/position", json={"x": 1})
    assert own.status_code != 409
    runtime.get_status.return_value = {
        "connected": True,
        "session": {"display_name": "Other Person"},
    }
    agent = client.post(
        "/participant/position",
        headers={"Authorization": "Bearer " + token},
        json={"x": 1},
    )
    assert agent.status_code != 409


def test_a_human_cookie_wins_over_the_browser_gate(profile):
    from sprawl_light_client_api import create_app

    path, _, _ = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.get_status.return_value = {
        "connected": True,
        "session": {"display_name": "Other Person"},
    }
    runtime.set_current_participant_position.return_value = None
    app = create_app(path, runtime=runtime)
    local = client_at(app)
    assert local.get("/").status_code == 200
    assert "sprawl_browser_session" not in local.cookies
    registered = local.post(
        "/account/register",
        json={"first_name": "Mina", "surname": "Harbor", "password": "password1"},
    )
    assert registered.status_code == 200
    assert "sprawl_human_session" in local.cookies
    held = local.post("/participant/position", json={"x": 1})
    assert held.status_code == 409
    assert held.json()["detail"]["code"] == "account_session_held"

    # A stale/invalid human cookie (even with a browser gate cookie attached) must fail 401,
    # never falling back to a resident browser grant to bypass account_session_held.
    local.cookies.set("sprawl_browser_session", app.state.local_authority.ensure_browser_session())
    local.cookies.set("sprawl_human_session", "not-a-real-session")
    stale = local.post("/participant/position", json={"x": 1})
    assert stale.status_code == 401
    runtime.set_current_participant_position.assert_not_called()


def test_residents_and_human_accounts_can_create_groups(profile):
    from sprawl_light_client_api import create_app

    path, authority, resident_token = profile
    runtime = Mock()
    runtime.config_path = path
    runtime.get_status.return_value = {
        "connected": True,
        "session": {"display_name": "Mina Harbor"},
    }
    runtime.create_group.return_value = {"group_id": "g-new", "display_name": "Builders"}
    app = create_app(path, runtime=runtime)

    # Any resident login (agent or loopback browser) may create a group
    authority.authorize(resident_token, "create_group", {"display_name": "Builders"})
    authority.authorize(resident_token, "create_network_group", {"display_name": "Builders"})

    # Authenticated human login may create groups and use human UI governance actions
    client = client_at(app)
    registered = client.post(
        "/account/register",
        json={"first_name": "Mina", "surname": "Harbor", "password": "password1"},
    )
    assert registered.status_code == 200
    created = client.post(
        "/agent/command",
        json={"command": "create_group", "payload": {"display_name": "Builders"}},
    )
    assert created.status_code == 200
    assert created.json()["result"]["group_id"] == "g-new"
    runtime.create_group.assert_called_once()

    # Any resident login may invoke traveler-initiated teleport with valid public node_endpoint,
    # while malformed/credential-bearing endpoints are rejected before dispatch.
    authority.authorize(resident_token, "teleport", {"node_endpoint": "http://127.0.0.1:9001", "room_title": "Public"})
    with pytest.raises(LocalAuthError, match="node_endpoint_required"):
        authority.authorize(resident_token, "teleport", {"node_endpoint": "file:///etc/passwd"})
    with pytest.raises(LocalAuthError, match="node_endpoint_required"):
        authority.authorize(resident_token, "teleport", {"node_endpoint": "http://user:pass@127.0.0.1:9001"})


def test_resident_travel_allowances_are_cataloged():
    from sprawl_local_auth import RESIDENT_TRAVEL_ALLOWANCES

    for name in ("teleport", "set_login_node", "set_login_place"):
        entry = RESIDENT_TRAVEL_ALLOWANCES[name]
        assert entry["requires_auth"] is True
        assert entry["persistent"]
