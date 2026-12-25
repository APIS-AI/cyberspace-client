from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient

from sprawl_agent_command_executor import SprawlAgentCommandExecutor
from sprawl_local_auth import LocalAuthority


ADMIN_NAMES = frozenset({
    "list_room_join_requests",
    "allow_room_join_request",
    "deny_room_join_request",
    "kick_room_participant",
    "ban_room_identity",
    "grant_registry_badge",
    "revoke_registry_badge",
    "set_local_badge",
    "update_network_group_surname_overlay",
    "set_plugin_permission_state",
    "set_node_plugin_role_policy",
    "set_plugin_role_policy",
    "set_governing_group",
    "set_node_governing_group",
    "create_object",
    "delete_object",
    "return_object_to_owner",
    "set_object_action_availability",
    "set_object_position",
    "publish_object_channel",
    "reconcile_object_channel",
    "update_object_state",
})


def test_resident_discovery_omits_admin_commands_that_still_execute() -> None:
    assert SprawlAgentCommandExecutor.ADMIN_COMMANDS == ADMIN_NAMES
    assert ADMIN_NAMES.isdisjoint(SprawlAgentCommandExecutor.RESIDENT_COMMANDS)
    assert ADMIN_NAMES <= SprawlAgentCommandExecutor.HANDLED_COMMANDS
    for name in (
        "set_active_badge",
        "switch_last_name",
        "inspect_object",
        "execute_object_action",
        "set_participant_position",
        "go_home",
        "get_login_home",
        "set_login_node",
        "set_login_place",
        "clear_login_home",
        "set_arrival_here",
        "edit_parcel",
    ):
        assert name in SprawlAgentCommandExecutor.RESIDENT_COMMANDS


def test_edit_parcel_is_a_resident_command() -> None:
    assert "edit_parcel" in SprawlAgentCommandExecutor.RESIDENT_COMMANDS
    assert "edit_parcel" not in SprawlAgentCommandExecutor.ADMIN_COMMANDS


def test_mcp_list_tools_omits_kick_ban_and_badge_mutation() -> None:
    import sprawl_agent_mcp_server as mcp_server

    tools = mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    names = [str(tool["name"]) for tool in tools]
    for name in names:
        lowered = name.lower()
        assert "kick" not in lowered
        assert "ban" not in lowered
        assert "grant_registry_badge" not in lowered
        assert "revoke_registry_badge" not in lowered


def test_root_advertises_resident_commands_only(tmp_path) -> None:
    from sprawl_agent_client_api import create_app

    path = tmp_path / "config.toml"
    path.write_text('[client]\ndisplay_name = "Hester Tester"\nidentity_kind = "agent"\n')
    token = LocalAuthority(path).provision()
    runtime = Mock()
    runtime.config_path = path
    runtime.get_compact_status.return_value = {"connected": False}
    runtime.get_status.return_value = {"connected": False}
    app = create_app(path, runtime=runtime)
    # No lifespan: the test must not start a background presence thread.
    client = TestClient(app)
    response = client.get("/", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200
    commands = set(response.json()["agent_commands"])
    for name in (
        "kick_room_participant",
        "ban_room_identity",
        "grant_registry_badge",
        "revoke_registry_badge",
    ):
        assert name not in commands
    assert "join_room" in commands
    assert "send_room_message" in commands
    assert ADMIN_NAMES.isdisjoint(commands)


def test_join_review_local_grants(tmp_path):
    from sprawl_agent_client_api import create_app

    path = tmp_path / "config.toml"
    path.write_text('[client]\ndisplay_name = "Hester Tester"\nidentity_kind = "agent"\n')
    authority = LocalAuthority(path)
    resident = authority.provision()
    reviewer = authority.issue(operations=["list_room_join_requests", "allow_room_join_request"])
    runtime = Mock()
    runtime.config_path = path
    runtime.resident_context.return_value = {}
    runtime.inspect_current_location.return_value = {"room_id": "hall"}
    runtime.list_room_join_requests.return_value = [
        dict(join_request_id="one", request_state="pending", client_context_ref="private"),
        dict(join_request_id="two", request_state="allowed"),
    ]
    runtime.allow_room_join_request.return_value = {"request_state": "allowed"}
    client = TestClient(create_app(path, runtime=runtime))

    def command(token, name, **payload):
        return client.post("/agent/command", headers={"Authorization": "Bearer " + token},
                           json={"command": name, "payload": payload})

    assert command(resident, "list_room_join_requests").status_code == 403
    listed = command(reviewer, "list_room_join_requests")
    assert listed.json()["result"] == {
        "room_id": "hall", "items": [{"join_request_id": "one", "request_state": "pending"}],
    }
    args = dict(room_id="hall", join_request_id="one", reason="welcome")
    assert command(resident, "allow_room_join_request", **args).status_code == 403
    assert command(reviewer, "deny_room_join_request", **args).status_code == 403
    runtime.deny_room_join_request.assert_not_called()
    for invalid in ({"join_request_id": "one"}, {"room_id": "hall"},
                    dict(args, room_id=".."), dict(args, join_request_id="one/deny")):
        assert command(reviewer, "allow_room_join_request", **invalid).status_code == 400
    runtime.allow_room_join_request.assert_not_called()
    assert command(reviewer, "allow_room_join_request", **args).status_code == 200
    runtime.allow_room_join_request.assert_called_once_with(**args)
    moderator = authority.issue(operations=["deny_room_join_request"])
    runtime.deny_room_join_request.return_value = {"request_state": "denied"}
    denied = command(moderator, "deny_room_join_request", room_id="hall", join_request_id="three")
    assert denied.json()["result"]["item"]["request_state"] == "denied"
    runtime.deny_room_join_request.assert_called_once_with(room_id="hall", join_request_id="three", reason="")
