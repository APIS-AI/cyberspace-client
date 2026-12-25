"""Studio is the human front page. The room desk stays at /v1."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient

from client_test_support import client_at
from sprawl_light_client_api import create_app, safe_desk_asset


def _config(tmp_path: Path) -> Path:
    config = tmp_path / "config.toml"
    config.write_text("[client]\ndisplay_name = \"Human Desk\"\n", encoding="utf-8")
    return config


def test_studio_is_the_front_page_and_the_room_desk_stays(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    with client_at(app) as local:
        page = local.get("/")
        assert page.status_code == 200
        assert "/v2/studio/boot.js" in page.text
        room = local.get("/v1")
        assert room.status_code == 200
        assert "/desk/desk.js" in room.text
        assert "Open the land" in room.text
        classic = local.get("/classic")
        assert classic.status_code == 200
        assert "Open the door" in classic.text
        plugins = local.get("/desk/modules/plugins.js")
        assert plugins.status_code == 200
        assert "set_plugin_permission_state" in plugins.text
        assert "set_node_plugin_role_policy" in plugins.text
        assert "Role policy from" in plugins.text
        assert "emergency_disable_plugin" in plugins.text
        assert "dispatch_plugin_command" in plugins.text
        assert local.get("/desk/modules/not-a-panel.txt").status_code == 404
        climbed = local.get("/desk/modules/../../sprawl_local_auth.py")
        # The browser allowlist refuses ".." before the file route can answer 404.
        assert climbed.status_code in {401, 403, 404}
        assert "def " not in climbed.text


def test_desk_assets_stay_inside_the_web_folder(tmp_path: Path) -> None:
    root = tmp_path / "web"
    (root / "modules").mkdir(parents=True)
    module = root / "modules" / "plugins.js"
    module.write_text("ok", encoding="utf-8")
    secret = tmp_path / "secret.py"
    secret.write_text("nope", encoding="utf-8")
    assert safe_desk_asset(root, "modules/plugins.js") == module.resolve()
    assert safe_desk_asset(root, "../secret.py") is None
    assert safe_desk_asset(root, "modules/../../secret.py") is None
    assert safe_desk_asset(root, "/etc/passwd") is None
    assert safe_desk_asset(root, "modules/plugins.js.bak") is None


def test_the_floor_reads_scene_cards_and_a_way_out_does_not_join() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    place = (root / "modules" / "place.js").read_text(encoding="utf-8")
    desk = (root / "desk.js").read_text(encoding="utf-8")
    assert "current_room" in desk
    assert "scene_objects" in desk
    assert "command('scene'" in desk
    assert "join_room" not in place
    assert "The floor reads the scene cards" in place
    assert "scene_objects" in place
    assert "It does not join the destination." in place
    assert "The owner can drag a thing across the floor." in place
    assert "Chat is a separate window." in place
    assert "It does not join a room." in place
    assert "command('traverse'" in place
    assert "portal_id" in place
    assert "destination_room_id" in place


def test_friends_groups_and_moderation_are_desk_cards(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    friends = (root / "modules" / "friends.js").read_text(encoding="utf-8")
    groups = (root / "modules" / "groups.js").read_text(encoding="utf-8")
    moderation = (root / "modules" / "moderation.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        for name in ("friends.js", "groups.js", "moderation.js"):
            page = local.get(f"/desk/modules/{name}")
            assert page.status_code == 200
            assert "join_room" not in page.text
    assert "register(friends)" in desk
    assert "register(groups)" in desk
    assert "register(moderation)" in desk
    assert "command('friends')" in desk
    assert "command('groups_overview')" not in desk
    assert "search_groups" in groups
    assert "Search for a group." in groups
    assert "How many groups" in groups
    assert "command('requests'" in desk
    for name, source in (("friends", friends), ("groups", groups), ("moderation", moderation)):
        assert "join_room" not in source, name
    assert "Asks by identity id." in friends
    assert "Accept or decline a friend request." in friends
    assert "send_friend_request" in friends
    assert "remove_friend" in friends
    assert "Invite here" in friends
    assert "offer_teleport" in friends
    assert "Invite offers where you stand." in friends
    assert "You stay here." in friends
    assert "Accept arrives there." in friends
    assert "accept_request" in friends
    assert "decline_request" in friends
    assert "create_group" in groups
    assert "create_network_group" in groups
    assert "catalog: 'all'" in groups
    assert "Create a network group" in groups
    assert "A surname comes from the catalog." in groups
    assert "It creates either one." in groups
    assert "A network group uses the network commands." in groups
    assert "The owner can remove a group." in groups
    assert "Invite by identity id." in groups
    assert "The page size and the previous and next buttons keep the matches to one page." in groups
    assert "aria-label', 'Groups'" in groups
    assert "Choose a group from the list." in groups
    assert "textContent = 'New group'" in groups
    assert "New group adds one." in groups
    assert "Accept or decline an invitation." in groups
    assert "Make one group the governing group." in groups
    assert "invite_group_member" in groups
    assert "invite_network_group_member" in groups
    assert "accept_group_invite" in groups
    assert "decline_group_invite" in groups
    assert "accept_network_group_invite" in groups
    assert "set_governing_group" in groups
    assert "delete_group" in groups
    assert "delete_network_group" in groups
    assert "create_group_role" in groups
    assert "create_network_group_role" in groups
    assert "update_group_role" in groups
    assert "update_network_group_role" in groups
    assert "delete_group_role" in groups
    assert "delete_network_group_role" in groups
    assert "A role needs a name." in groups
    assert "The owner can add a role, change its name and permissions, and remove it. A protected role stays." in groups
    assert "aria-label', 'Roles'" in groups
    assert "textContent = 'New role'" in groups
    assert "Choose a role from the list." in groups
    assert "Roles stay on" not in groups
    assert "join_room" not in groups
    assert "set_room_policy_rule" in moderation
    assert "kick_room_participant" in moderation
    assert "ban_room_identity" in moderation
    assert "manual_mute" in moderation
    assert "set_room_plugin_assignment" in moderation
    assert "room.on_join_request" in moderation
    assert "subprocess_json_pipe" in moderation
    assert "Who may enter" in moderation
    assert "Who may speak" in moderation
    assert "kind: 'group'" in moderation
    assert "kind: 'role'" in moderation
    assert "target_kind: target.kind" in moderation
    assert "review requests manually under Pending join requests" in moderation
    assert "blocks rejoin" in moderation
    assert "A role or the group with no row stays inherited." in moderation
    assert "Joining a room is the step that puts you in it." in moderation
    assert "It does not join a room." in moderation


def test_search_puts_each_kind_on_a_tab(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    search = (root / "modules" / "search.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/search.js")
        assert page.status_code == 200
        assert "search_registry_identities" in page.text
        assert "type: 'ads'" in page.text
    assert "register(search)" in desk
    assert "layout.refresh('search')" in desk
    assert "search.reset" in desk
    assert "register(find)" not in desk
    assert "register(directory)" not in desk
    assert "register(ads)" not in desk
    assert "role', 'tablist'" in search
    for label in ("People", "Nodes", "Relays", "Network groups", "Badges", "Ads"):
        assert label in search
    assert "search_registry_identities" in search
    assert "send_friend_request" in search
    assert "search_registry_directory" in search
    assert "limit: slot.pageSize" in search
    assert "pageSize: 10" in search
    assert "How many people" in search
    assert "How many results" in search
    assert "How many ads" in search
    assert "Ad categories" in search
    assert "aria-pressed" in search
    assert "For sale" in search
    assert "category-tabs" in search
    assert "Eligible" in search
    assert "codebaseOf" in search
    assert "nodeLabel" in search
    assert "about.implementation" in search
    assert "showNode" in search
    assert "This does not join a room." in search
    assert "A tab picks the kind: people, nodes, relays, network groups, badges, or ads." in search
    assert "Ads show a button for each category." in search
    assert "Previous" in search
    assert "Next" in search
    assert "join_room" not in search
    assert "grant_registry_badge" in search
    assert "revoke_registry_badge" in search
    assert "registry_badges" in search
    assert "bootstrap_authority" in search
    assert "metadata: {}" in search
    assert "!== 'active'" in search
    assert "=== 'active'" in search
    assert "reloadYou" in desk
    assert "Someone who can issue a badge can grant or revoke one." in search
    assert "Ad category'" not in search


def test_hear_toggles_channels_without_joining_or_pulling(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    hear = (root / "modules" / "hear.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/hear.js")
        assert page.status_code == 200
        assert "set_subscription" in page.text
    assert "register(hear)" in desk
    assert "hear.load" in desk
    assert "command('subscriptions')" in hear
    assert "set_subscription" in hear
    assert "room_messages" in hear
    assert "positions" in hear
    assert "join_room" not in hear
    assert "'stream'" not in hear
    assert "Not the room stream." not in hear
    assert "Room messages and where people stand are the room streams." in hear
    assert "It does not join a room and it does not pull a stream." in hear


def test_trust_changes_only_this_place_and_keeps_a_local_place(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    trust = (root / "modules" / "trust.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/trust.js")
        assert page.status_code == 200
        assert "set_node_trust" in page.text
    assert "register(trust)" in desk
    assert "trust.load" in desk
    assert "command('trust_state')" in trust
    assert "set_node_trust" in trust
    assert "manual_trust" in trust
    assert "manual_untrust" in trust
    assert "local_node" in trust
    assert "On this machine" in trust
    assert "!item.current" in trust
    assert "The place you are in can be trusted or stopped." in trust
    assert "A place on this machine stays trusted." in trust
    assert "It does not join a room." in trust
    assert "join_room" not in trust


def test_mail_counts_without_taking_it_or_joining(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    mail = (root / "modules" / "mail.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/mail.js")
        assert page.status_code == 200
        assert "pending_counts" in page.text
    assert "register(mail)" in desk
    assert "mail.load" in desk
    assert "command('status')" in mail
    assert "command('pending_counts'" in mail
    assert "inbox_count" in mail
    assert "outbox_count" in mail
    assert "pending_total" in mail
    assert "pending_matching" in mail
    assert "room_visibility_not_confirmed" in mail
    assert "Opening this does not take the mail." not in mail
    assert "The count for this room is included when the room is confirmed." in mail
    assert "It does not take the mail, and it does not join a room." in mail
    assert "infoMark(" in mail
    assert "Not in a room" in mail
    assert "Not confirmed" in mail
    assert "join_room" not in mail
    assert "collect" not in mail


def test_you_shows_the_signed_in_person_without_joining(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    you = (root / "modules" / "you.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/you.js")
        assert page.status_code == 200
        assert "set_active_badge" in page.text
    assert "register(you)" in desk
    assert "you.load" in desk
    assert "you.registryNode" in desk
    assert "node_registry_record" in you
    assert "search_registry_directory" in you
    assert "command('status')" in you
    assert "search_registry_identities" in you
    assert "authority_flags: Array.isArray(identity.authority_flags)" in you
    assert "set_local_badge" in you
    assert "set_active_badge" in you
    assert "set_display_group" in you
    assert "switch_last_name" in you
    assert "name_holdings" in you
    assert "Last name" in you
    assert "Drawn last name" in you
    assert "Logo icon" in you
    assert "update_node_display_name" in you
    assert "/profile/portrait" in you
    assert "Hide badge" in you
    assert "No additive surname" in you
    assert "No badge to display." in you
    assert "A node needs a name." in you
    assert "Choose a portrait first." in you
    assert "This does not join a room." in you
    assert "the displayed badge" in you
    assert "an additive surname" in you
    assert "and a portrait" in you
    assert "appear at the home location" in you
    assert "The node owner can rename this node, give it a portrait, and set the longest chat message and how often someone may speak." in you
    assert "Status lines can be off on this node." in you
    assert "Home node" in you
    assert "Use this node" in you
    assert "Set home location" in you
    assert "Log in where I stand" not in you
    assert "catalog: 'surnames'" in you
    assert "Clear home" in you
    assert "Arrivals land here" in you
    assert "get_login_home" in you
    assert "set_login_node" in you
    assert "set_login_place" in you
    assert "clear_login_home" in you
    assert "set_arrival_here" in you
    assert "join_room" not in you


def test_the_top_bar_keeps_the_permanent_last_name() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    app = (root / "web_v2" / "app.js").read_text(encoding="utf-8")
    you = (root / "web" / "modules" / "you.js").read_text(encoding="utf-8")
    assert "function displayedName" in app
    assert "function permanentName" in app
    assert "default_last_name" in app
    assert "item.is_default" in app
    names = (root / "web" / "modules" / "names.js").read_text(encoding="utf-8")
    assert "Connected as" in app
    assert "Registered as" in app
    assert "if (registered) topbarWho.textContent += ` \u00b7 Registered as ${registered}`;" in app
    assert "showsRegisteredName(name, registered)" not in app
    assert "name !== registered" not in app
    assert "function adoptSession" in app
    assert "~medium" in names
    assert "function portraitCandidates" in names
    assert "function plainName" in names
    assert "function showsRegisteredName" in names
    assert "canonical_name_display || s.canonical_name_display_cached || s.display_name" not in app
    assert "canonical_name_display: text(identity.canonical_name_display)" in you


def test_roles_assigns_an_active_member_and_keeps_a_protected_role(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    roles = (root / "modules" / "roles.js").read_text(encoding="utf-8")
    groups = (root / "modules" / "groups.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/roles.js")
        assert page.status_code == 200
        assert "function roleMembers" in page.text
        assert "Create a portal" in page.text
        assert "Edit a portal" in page.text
        assert "Delete a portal" in page.text
    assert "register(roles)" not in desk
    assert "layout.refresh('roles')" not in desk
    assert "export function mount" not in roles
    assert "roleMembers(card, role, members" in groups
    for command in (
        "create_group_role", "create_network_group_role",
        "assign_group_role", "assign_network_group_role",
        "unassign_group_role", "unassign_network_group_role",
    ):
        assert f"'{command}'" in groups
    assert "Assigned members" in roles
    assert "Assign role" in roles
    assert "Remove role" in roles
    assert "Delete role" in groups
    assert "role.protected" in roles
    assert "group.admin" in roles
    assert "room.join_request_inspect" in roles
    assert "node.settings.edit" in roles
    assert "parcel.return_object_to_owner" in roles
    assert "Create a portal" in roles
    assert "Edit a portal" in roles
    assert "Delete a portal" in roles
    assert "Kick and ban" in roles
    assert "room.ban" not in roles
    assert "The full permission list stays on" not in roles
    assert "the older desk" not in roles
    assert "Plugin role policy stays on" not in roles
    plugins = (root / "modules" / "plugins.js").read_text(encoding="utf-8")
    assert "set_node_plugin_role_policy" in plugins
    assert "Role policy from" in plugins
    assert "access_mode" in plugins
    assert "'inherit'" in plugins
    assert "join_room" not in plugins
    assert "join_room" not in roles
    assert "Roles stay on" not in groups


def test_things_looks_and_runs_a_public_action_without_joining(tmp_path: Path) -> None:
    runtime = Mock()
    runtime.get_status.return_value = {"connected": False}
    runtime.config_path = _config(tmp_path)
    app = create_app(runtime.config_path, runtime=runtime)
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    desk = (root / "desk.js").read_text(encoding="utf-8")
    things = (root / "modules" / "things.js").read_text(encoding="utf-8")
    with client_at(app) as local:
        page = local.get("/desk/modules/things.js")
        assert page.status_code == 200
        assert "inspect_object" in page.text
    assert "register(things)" in desk
    assert "layout.refresh('things')" in desk
    assert "inspect_object" in things
    assert "execute_object_action" in things
    assert "set_object_action_availability" in things
    assert "owner_override: true" in things
    assert "['Off', 'off'], ['Private', 'private'], ['Public', 'public']" in things
    assert "Set ${label} ${mode}" in things
    assert "current === mode" in things
    assert "Off and private stay with the owner." in things
    assert "actionMode(action) === 'off'" in things
    assert "auto_expand_contextgate: false" in things
    assert "Join a room to see what is here." in things
    assert "Nothing is placed here." in things
    assert "needs a number." in things
    assert "needs a choice." in things
    assert "needs a detail." in things
    assert "allowed_values" in things
    assert "needs details on the older desk." not in things
    assert "panelFocused('things')" in desk
    plugins = (root / "modules" / "plugins.js").read_text(encoding="utf-8")
    assert "This does not join a room." in things
    assert "plugin.status !== 'enabled'" in things
    assert "object_kind" in things
    assert "default_channel" in things
    assert "default_position" in things
    assert "Turn on a plugin that places a thing." in things
    assert "A thing comes from a plugin that is on." in things
    assert "From \\u00b7" in things
    assert "placeDeclared" in things
    assert "signal_lamp_starter" not in things
    assert "door_console_starter" not in things
    assert "moving_beacon_starter" not in things
    assert "Place a signal lamp" not in things
    assert "sequence_id: 1" in things
    assert "Channel repair stays on the older desk." not in things
    assert "Creating a thing, and channel repair, stay on the older desk." not in things
    assert "Looking at one reads it, and a public action or a preset can run." in things
    assert "An action that needs details takes them here." in things
    assert "Repair writes the reading you are looking at." in things
    assert "a fault clears when the reading holds." in things
    assert "declares metadata.object_kind" in things
    assert "The group owner, room edit, and the node owner do not carry that key." in things
    assert "Repair" in things
    assert "divergence_kind: 'confirmed'" in things
    assert "needsRepair" in things
    assert "join_room" not in things
    assert "create_object" in things
    assert "publish_object_channel" in things
    assert "set_object_position" in things
    assert "reconcile_object_channel" in things
    assert "delete_object" in things
    assert "return_object_to_owner" in things
    assert "parcel.return_object_to_owner" in things
    assert "A locked wall stays." in things
    assert "Pick up the" in things
    assert "The owner can pick one up." in things
    assert "search_groups" in things
    assert "membership_state" in things
    assert "room.edit" not in things
    assert "acting_identity_id" not in things
    assert "confirm(" not in things
    assert "placeDeclared" in plugins
    assert "Place here" in plugins
    assert "Join a room before placing this." in plugins
    assert "object_kind" in plugins
    assert "join_room" not in plugins
    assert "item_definition" in things
    assert "item_definition_add" in things
    assert "Class \\u00b7" in things
    assert "Added to this item" in things
    assert "The class now also has" in things
    assert "This item stays as it was." in things
    assert "update_object_state" in things
    assert "definition_type" in things
    assert "is_fungible" in things
    assert "one of a kind" in things
    assert "detail.state" in things
    assert "An addition does not replace the class." in things
    assert "The addition does not replace the class." in things
    assert "grants or denies a permission" in plugins
    assert "aria-label', 'Plugins'" in plugins
    assert "Choose a plugin from the list." in plugins
    assert "sectionHeading('About')" in plugins
    assert "sectionHeading('Settings')" in plugins
    assert "each plugin lists that group's roles" in plugins
    assert "stop one now" in plugins
    assert "does not load its own script" in plugins
    assert "stays off the list" in plugins
    assert "web/panels/" in plugins
    assert "definedClass" in plugins
    assert "definitionAdd" in plugins
    assert "to the class" in plugins
    assert "to one item" in plugins
    assert "delete_object" not in plugins


def test_search_groups_returns_one_page_and_skips_the_rest() -> None:
    from sprawl_agent_command_executor import SprawlAgentCommandExecutor

    runtime = Mock()
    runtime.list_groups.return_value = [
        {
            "group_id": f"g{index}",
            "display_name": f"Group {index:02d}",
            "group_key": f"g{index}",
            "description": "",
        }
        for index in range(30)
    ]
    runtime.list_group_members.side_effect = lambda group_id: [{"identity_id": group_id}]
    runtime.list_group_roles.side_effect = lambda group_id: [{"role_id": group_id}]
    page = SprawlAgentCommandExecutor(runtime).execute(
        "search_groups",
        {"query": "group", "limit": 5, "offset": 5},
    )
    assert page["count"] == 30
    assert [item["group_id"] for item in page["groups"]] == ["g5", "g6", "g7", "g8", "g9"]
    assert set(page["group_members_by_group_id"]) == {"g5", "g6", "g7", "g8", "g9"}
    assert runtime.list_group_members.call_count == 5
    pinned = SprawlAgentCommandExecutor(runtime).execute(
        "search_groups",
        {"group_id": "g12", "limit": 10, "offset": 0},
    )
    assert [item["group_id"] for item in pinned["groups"]] == ["g12"]
    runtime.list_groups.reset_mock()
    runtime.list_identity_registry_network_groups.return_value = {"items": [{"group_id": "n1"}]}
    surnames = SprawlAgentCommandExecutor(runtime).execute("groups_overview", {"catalog": "surnames"})
    assert surnames == {"registry_groups": [{"group_id": "n1"}]}
    runtime.list_groups.assert_not_called()


def test_desk_text_stays_relative_to_the_browser_text_size() -> None:
    import re

    css = (
        Path(__file__).resolve().parents[1] / "human_client" / "web" / "desk.css"
    ).read_text(encoding="utf-8")
    assert "font-size: 100%" in css
    assert re.search(r"font-size:\s*[\d.]+px", css) is None
    assert re.search(r"font:\s*[\d.]+px", css) is None


def test_more_panel_text_follows_the_root_font_size() -> None:
    import re

    css = (Path(__file__).resolve().parents[1] / "style.css").read_text(encoding="utf-8")
    assert css.rfind("font-size: 100%") > css.rfind("font: 16px/1.5")
    blocks = re.findall(r"\.house[^{]*\{[^}]*\}", css, flags=re.S)
    sizes = []
    for block in blocks:
        sizes.extend(re.findall(r"font-size:\s*([^;]+)", block))
    assert sizes
    assert all(size.strip().endswith("rem") or size.strip() == "inherit" for size in sizes)
    assert "width: min(27.5rem, 100%)" in css


def test_the_desk_is_windows_and_a_join_does_not_print_the_cursor_json() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    page = (root / "index.html").read_text(encoding="utf-8")
    layout = (root / "modules" / "layout.js").read_text(encoding="utf-8")
    place = (root / "modules" / "place.js").read_text(encoding="utf-8")
    bus = (root / "modules" / "bus.js").read_text(encoding="utf-8")
    assert 'id="desktop"' in page
    assert 'id="dock"' in page
    assert "Reset windows" in page
    assert "column-right" not in page
    assert "Fill screen" in layout
    assert "Put away" not in layout
    assert "window-close" in layout
    assert "textContent = '\\u00d7'" in layout
    assert "cyberspace.desk.windows.v1" in layout
    assert "snap(" in layout
    assert "Move left" not in layout
    assert "dock-strip" in layout
    assert "scrollLeft" in layout
    assert "`Close ${panel.title}`" in layout
    assert "close(id)" in layout
    css = (root / "desk.css").read_text(encoding="utf-8")
    assert ".window-close" in css
    assert ".dock-strip" in css
    assert "overflow-x: auto" in css
    assert "touch-action: pan-x" in css
    assert "JSON.stringify" not in place
    assert "start_at_now: true" not in place
    chat = (root / "modules" / "chat.js").read_text(encoding="utf-8")
    assert "start_at_now: true" in chat
    assert "JSON.stringify" not in chat
    assert "cursor_expired" in bus
    assert "Reading from the latest one." in bus
    desk = (root / "desk.js").read_text(encoding="utf-8")
    assert "sync: false" in desk
    assert "cursor_expired" in desk


def test_chat_hides_movement_cards_and_the_first_step_stands_in_the_room() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web" / "modules"
    place = (root / "place.js").read_text(encoding="utf-8")
    chat = (root / "chat.js").read_text(encoding="utf-8")
    assert "kind === 'chat' || kind === 'artifact'" in chat
    assert ".filter(said)" in chat
    assert "kind === 'chat' || kind === 'artifact'" not in place
    assert "send_room_message" not in place
    assert "form: 'absolute'" in place
    assert "target_x:" in place
    assert "ownPlace" in place
    assert place.count("form: 'delta'") == 1
    assert "command('scene'" in place
    assert "This room has no floor to stand on yet." in place
    assert "join_room" not in place


def test_parcels_and_plugin_faces_are_on_the_desk() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    rooms = (root / "modules" / "rooms.js").read_text(encoding="utf-8")
    parcel = (root / "modules" / "parcel.js").read_text(encoding="utf-8")
    assert "title = 'Parcels'" in rooms
    assert "min_x" in rooms
    assert "max_y" in rooms
    assert "create_room" in rooms
    assert "purpose: 'chat'" in rooms
    assert "A parcel needs a name." in rooms
    assert "Public already stands." in rooms
    assert "Creating one does not join it." in rooms
    assert "title === 'Public'" in rooms
    assert "openPanel('parcel')" in rooms
    assert "Dialog opens that parcel in its own window." in rooms
    assert "edit_parcel" not in rooms
    assert "delete_room" not in rooms
    assert "join_room" not in rooms
    assert "export const id = 'parcel'" in parcel
    assert "export const title = 'Parcel'" in parcel
    assert "edit_parcel" in parcel
    assert "min_x" in parcel
    assert "The rent lock holds this boundary." in parcel
    assert "delete_room" in parcel
    assert "Anyone standing in it leaves." in parcel
    assert "system_room_kind" in parcel
    assert "title === 'Public'" in parcel
    assert "Chat leaves this parcel" in parcel
    assert "Hear other parcels" in parcel
    assert "Parcel chat cap" in parcel
    assert "and keep the parcel." in parcel
    assert "The bottom window list toggles it." in parcel
    assert "It edits the footprint and privacy, and it can remove a parcel." in parcel
    assert "The owner can set whether chat leaves and whether other parcels are heard." in parcel
    assert "A renter can set a shorter message and a slower rate." in parcel
    assert "join_room" not in parcel
    assert "nodeLink" in parcel
    assert "Open the profile for" in parcel
    assert "On ${name}" in parcel
    node = (root / "modules" / "node.js").read_text(encoding="utf-8")
    assert "Codebase" in node
    assert "Version" in node
    assert "about.implementation" in node
    assert "search_registry_directory" in node
    assert "dock: false" not in parcel
    layout = (root / "modules" / "layout.js").read_text(encoding="utf-8")
    assert "panel.dock === false" in layout
    plugins = (root / "modules" / "plugins.js").read_text(encoding="utf-8")
    assert "interfaceFaces" in plugins
    assert "Options" in plugins
    assert "syncPluginFaces" in plugins
    desk = (root / "desk.js").read_text(encoding="utf-8")
    assert "syncPluginFaces" in desk
    assert "register(parcel)" in desk
    assert "register(nodeProfile)" in desk
    assert "register(chat)" in desk
    assert "This parcel" in desk
    layout_source = (root / "modules" / "layout.js").read_text(encoding="utf-8")
    assert "'chat'" in layout_source
    assert "window-body chat" in layout_source
    page = (root / "index.html").read_text(encoding="utf-8")
    assert "Open the land" in page
    assert "Log in" in page
    assert "<h1>Parcels</h1>" not in page


def test_the_front_gate_logs_in_with_a_solana_wallet() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    page = (root / "index.html").read_text(encoding="utf-8")
    desk = (root / "desk.js").read_text(encoding="utf-8")
    assert "Browser wallet" in page
    assert "Create wallets" in page
    assert '<select id="surname"' not in page
    assert 'id="surname-choice"' in page
    assert "Choose a last name" in page
    assert 'id="surname-text" name="surname"' in page
    assert 'id="saved-login"' in page
    assert "Choose a saved login" in page
    assert 'id="save-password"' in page
    assert "Save password on this browser" in page
    assert 'autocomplete="family-name"' in page
    assert "gate-sky" in page
    assert 'id="gate-rain"' in page
    assert "A Solana wallet is your name." not in page
    assert "/registry/surnames/available" in desk
    assert "loadAvailableSurnames" in desk
    assert "startGateRain" in desk
    assert "prefers-reduced-motion" in desk
    assert "Choose a last name from the list." not in desk
    assert "Choose a last name." in desk
    assert "Type your last name." in desk
    assert "surnameChoices" not in desk
    assert "loadSurnames" not in desk
    css = (root / "desk.css").read_text(encoding="utf-8")
    assert ".gate-rain" in css
    assert "height: 50%" in css
    assert "Open the land" in page
    assert 'name="password"' not in page
    assert 'id="export-password"' in page
    assert 'id="import-password"' in page
    assert "Export encrypted wallets" in page
    assert 'id="mode-import"' in page
    assert 'id="key-password"' in page
    assert 'name="key_password"' in page
    assert 'id="land-password"' in page
    assert 'id="protect-wallets"' in page
    assert "Encrypt stored keys" in page
    assert "id=\"land-row\" class=\"land-row hidden\"" in page
    assert "signMessage" in desk
    assert "/account/wallet/create" in desk
    assert "/account/wallet/login" in desk
    assert "/account/wallet/saved" in desk
    assert "rememberKeyPassword" in desk
    assert "cyberspace.saved-key-passwords" in desk
    assert "/account/wallet/export" in desk
    assert "/account/wallet/import" in desk
    submit = desk.split("async function submitWallet", 1)[1].split("document.getElementById('open-room')", 1)[0]
    assert submit.find("walletMode === 'import'") < submit.find("surname-text")
    assert "surnameChoices" not in submit
    login_branch = submit.split("if (walletMode === 'login')", 1)[1].split("return;", 1)[0]
    assert "await openRoom()" in login_branch
    classic = (Path(__file__).resolve().parents[1] / "app.js").read_text(encoding="utf-8")
    assert "loadAvailableSurnames" not in classic
    assert "/registry/surnames" not in classic
    assert "/account/wallet/browser/start" in desk
    assert "/account/wallet/browser/finish" in desk
    assert "These stay on this client." in desk
    assert "Recovery phrase" in desk
    assert "/account/wallet/protect" in desk
    assert "passphrase" in desk
    browser = desk.split("async function browserLogin", 1)[1].split("async function submitWallet", 1)[0]
    assert "command('connect'" not in browser
    assert "command('connect'" in desk


def test_chat_reach_controls_are_on_the_desk() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    place = (root / "modules" / "place.js").read_text(encoding="utf-8")
    chat = (root / "modules" / "chat.js").read_text(encoding="utf-8")
    you = (root / "modules" / "you.js").read_text(encoding="utf-8")
    assert "Whisper" in chat
    assert "Shout" in chat
    assert "chat_mode" in chat
    assert "Say something in this room" in chat
    assert "export const title = 'Chat'" in chat
    assert "Whisper" not in place
    assert "composer" not in place
    assert "className = 'messages'" not in place
    assert "Chat leaves this parcel" not in place
    assert "Parcel chat cap" not in place
    assert "set_parcel_chat_privacy" not in place
    parcel = (root / "modules" / "parcel.js").read_text(encoding="utf-8")
    assert "Chat leaves this parcel" in parcel
    assert "Hear other parcels" in parcel
    assert "Parcel chat cap" in parcel
    assert ".filter(said)" in chat
    assert "join_room" not in place
    assert "selectionInList" in chat
    assert "deferredPaint" in chat
    assert "The text box sends that line." in chat
    assert "It lists what was said, and Whisper, Say, and Shout choose how far the next line carries." in chat
    assert "The bottom window list opens and closes it." in chat
    assert "Joining is the step that puts you in a room." in chat
    assert "join_room" not in chat
    assert "Longest message" in you
    assert "Messages a minute" in you
    assert "set_node_chat_limits" in you
    assert "chat_policy" in you
    assert "Node chat cap" in you
    assert "join_room" not in you
    people = (root / "modules" / "people.js").read_text(encoding="utf-8")
    desk = (root / "desk.js").read_text(encoding="utf-8")
    css = (root / "desk.css").read_text(encoding="utf-8")
    assert "floor-status" in place
    assert "person.status" in place
    assert "set_status" in people
    assert "person-status" in people
    assert "\\u00b7" not in people
    assert ".person-status" in css
    assert "showProfile" in people
    assert "Open the profile for" in people
    assert "showProfile" in place
    assert "Open the profile for" in place
    profile = (root / "modules" / "profile.js").read_text(encoding="utf-8")
    assert "registry_identity" in profile
    assert "search_registry_identities" in profile
    assert "local_capability_denied" in profile
    assert "Click a name to open a profile." in profile
    assert "infoMark(" not in profile
    assert "join_room" not in profile
    assert "register(profile)" in desk
    assert "showProfile" in desk
    readme = (root.parent / "README.md").read_text(encoding="utf-8")
    assert "A name opens that profile." in readme
    assert "Shown in this parcel, under your name." in people
    assert "Status lines can be off on this node." in people
    assert "Joining a room is the step that puts you in it." in people
    assert "Shown in this room, under your name." in people
    assert "same_room" in people
    assert "maxLength = 32" in people
    assert "join_room" not in people
    assert "set_status_enabled" in you
    assert "Turn status lines off" in you
    assert "Allow status lines" in you
    assert "statusPolicy" in desk
    assert "panelFocused('people')" in desk
    assert "status_line" in desk
    assert ".floor-status" in css
    assert "teleportOffers" in desk
    assert "request_kind === 'teleport.offer'" in desk
    assert "offer_teleport" not in people
    assert "Invite here" not in people
    assert "Accept arrives there." not in people
    assert "You stay here." not in people
    assert "target_identity_id" in people
    assert "A teleport offer can be accepted or declined." in people
    assert "Only in this room when the node says so." in people
    assert "auto_expand_contextgate: false" in people
    assert "offers a teleport" in people
    assert "join_room" not in people


def test_the_floor_drags_a_thing_the_viewer_may_move() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "set_object_position" in place
    assert "room.edit" in place
    assert "A locked wall stays." in place
    assert "Move the " in place
    assert "search_groups" in place
    assert "owner_ref" in place
    assert "walls_locked" in place
    assert "membership_state" in place
    assert "nodeRecord" not in place
    assert "join_room" not in place
    assert place.count("form: 'delta'") == 1
    assert ".floor-movable" in css
    assert "touch-action: none" in css
    assert "A locked wall stays." in readme
    assert "room edit" in readme
    assert "Owning the node does not grant that." in readme
    assert "Dragging someone else's thing needs room edit on an active role. Owning the node does not grant that." in place
    assert "editKey === false" in place


def test_inventory_lists_what_is_rezzed_and_what_you_hold() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    desk = (root / "web" / "desk.js").read_text(encoding="utf-8")
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "register(inventory)" in desk
    assert "register(artifacts)" in desk
    assert "inventory.load(ctx)" in desk
    assert "artifacts.load(ctx)" in desk
    assert "inventory.reset()" in desk
    assert "artifacts.reset()" in desk
    assert "command('rezzed'" not in inventory
    assert "Rezzed here" not in inventory
    assert "command('rezzed'" in artifacts
    assert "command('inventory_skeleton'" in inventory
    assert "command('inventory_folder'" in inventory
    assert "command('inventory'," not in inventory
    assert "Create folder" in inventory
    assert "openTypeMenu" in inventory
    assert "contextmenu" in inventory
    assert "ctrlKey" in inventory
    assert "No inventory type is on." in inventory
    assert "inventory_create" in inventory
    assert "command('take'" not in inventory
    assert "command('take'" in artifacts
    assert "command('copy'" not in inventory
    assert "command('copy'" in artifacts
    assert "command('place'" in inventory
    assert "parcel_id" in inventory
    assert "artifact_id" not in inventory
    assert "artifact_id" in artifacts
    assert "object_id" in inventory
    assert "copyable === true" in inventory
    assert "copyable === true" in artifacts
    assert "Take the " not in inventory
    assert "Take the " in artifacts
    assert "Copy the " in inventory
    assert "Copy the " in artifacts
    assert "Place " in inventory
    assert "Stand on a parcel to see what is rezzed." not in inventory
    assert "Stand on a parcel to see what is rezzed." in artifacts
    assert "Nothing is in this folder." in inventory
    assert "Name the folder." in inventory
    assert "inventory_move" in inventory
    assert "inventory_copy_into" in inventory
    assert "inventory_create" in inventory
    assert "plugin_id" in inventory
    assert "New " in inventory
    assert "contextmenu" in inventory
    assert "data-folder" in inventory
    assert "closest('button')" in inventory
    assert "folder_path: folder" in inventory
    assert "A broken editor hides the type." in inventory
    assert "inventory_read" in inventory
    assert "inventory_edit" in inventory
    assert "Text of the " in inventory
    assert "Save the " in inventory
    assert "copyable === true" in inventory
    assert "Take removes one." not in inventory
    assert "Take removes one." in artifacts
    assert "Take removes it." not in inventory
    assert "Take removes it." not in artifacts
    assert "A new folder needs a name." in inventory
    assert "Create stamps an empty item from an inventory plugin that is on." in inventory
    assert "object is the folder everyone starts with" in inventory
    assert "The card does not print them." not in inventory
    assert "host.append(note)" not in inventory
    assert "join_room" not in inventory
    assert "join_room" not in artifacts
    assert "Drag moves an item." in readme
    assert "A copy leaves it" in readme
    assert "The template stays in that plugin." in readme
    assert "plugins/packages/document" in readme
    assert "blank text" in readme
    assert "Read shows that text." in readme
    assert "A room document stays in the room." in readme
    assert "object is the folder everyone starts with" in readme
    assert "It does not join a room." in readme
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    assert ".folder-tree" in css


def test_inventory_moves_and_turns_a_rezzed_artifact() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "command('edit'" not in inventory
    assert "command('edit'" in artifacts
    assert "rotation_z" in artifacts
    assert "rotation_x" not in artifacts
    assert "rotation_y" not in artifacts
    assert "Move the " in artifacts
    assert "Turn the " in artifacts
    assert "Move sends x, y, and z in meters together." in artifacts
    assert "A location is x, y, and z together." in artifacts
    assert "Turn is degrees around z and keeps the stored point." in artifacts
    assert "Name the turn in degrees." in artifacts
    assert "Name a location before a turn." in artifacts
    assert "Name a location before a turn when there is none." in artifacts
    assert "plugins/packages/document" in inventory
    assert "blank text" in inventory
    assert "Right-click a folder and choose Create, then New, then a type that is on." in inventory
    assert "It does not join a room." in inventory
    assert "It does not join a room." in artifacts
    assert "ask pose" not in inventory
    assert "ask pose" in artifacts
    assert "join_room" not in inventory
    assert "join_room" not in artifacts
    assert ".ask.pose input" in css
    assert "min-width: 6.5rem" in css
    assert "keeps the stored point" in readme
    assert "Name a location before a turn when there is none." in readme


def test_inventory_locks_and_unlocks_a_rezzed_artifact() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "command('lock'" not in inventory
    assert "command('lock'" in artifacts
    assert "command('unlock'" not in inventory
    assert "command('unlock'" in artifacts
    assert "Lock the " in artifacts
    assert "Unlock the " in artifacts
    assert "join_room" not in inventory
    assert "join_room" not in artifacts
    assert "Lock holds it for five minutes, and locking again renews it." in artifacts
    assert "Unlock releases yours." in artifacts
    assert "Someone else's lock stays." in artifacts
    assert "Lock holds it for five minutes, and locking again renews it." in readme
    assert "Unlock releases yours." in readme
    assert "Someone else's lock stays." in readme


def test_inventory_reads_a_rezzed_artifact() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "command('read'" not in inventory
    assert "command('read'" in artifacts
    assert "Read the " in artifacts
    assert "The reading came back empty." in artifacts
    assert "join_room" not in inventory
    assert "join_room" not in artifacts
    assert "Read shows the record, including the path." in artifacts
    assert "It does not take the artifact." in artifacts
    assert "A lock does not block a read." in artifacts
    assert "Read shows that text." in inventory
    assert "Read shows the record, including the path." in readme
    assert "It does not take the artifact." in readme
    assert "A lock does not block a read." in readme


def test_inventory_deletes_a_rezzed_artifact() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "command('delete'" not in inventory
    assert "command('delete'" in artifacts
    assert "Delete the " in artifacts
    assert "join_room" not in inventory
    assert "join_room" not in artifacts
    assert "Delete removes it." in artifacts
    assert "It does not put it in your hands." in artifacts
    assert "Deleting needs the delete permission." in artifacts
    assert "Delete removes it." in readme
    assert "It does not put it in your hands." in readme
    assert "Deleting needs the delete permission." in readme


def test_inventory_grants_an_artifact_action() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    assert "command('grant'," not in inventory
    assert "command('grant'," in artifacts
    assert "command('revoke'," not in inventory
    assert "command('revoke'," in artifacts
    assert "command('grants'," not in inventory
    assert "command('grants'," in artifacts
    assert "Grant on the " in artifacts
    assert "Grant create" in artifacts
    assert "Name the person or the group." in artifacts
    assert "The grant came back empty." in artifacts
    assert "ask grant" not in inventory
    assert "ask grant" in artifacts
    assert "join_room" not in inventory
    assert "join_room" not in artifacts
    assert ".ask.grant select" in css
    assert "min-width: 7rem" in css
    assert "The node owner grants it." in artifacts
    assert "Create names no artifact." in artifacts
    assert "Granting again keeps the same grant." in artifacts
    assert "Revoke removes it." in artifacts
    assert "A missing grant stays missing." in artifacts
    assert "The node owner grants it." in readme
    assert "Create names no artifact." in readme
    assert "Read, edit, take, copy, and delete name one." in artifacts
    assert "Read, edit, take, copy, and delete name one." in readme
    assert "Place puts one from your hands at your feet." in inventory
    assert "Granting again keeps the same grant." in readme
    assert "Revoke removes it." in readme
    assert "A missing grant stays missing." in readme


def test_search_posts_and_withdraws_an_ad() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    search = (root / "web" / "modules" / "search.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "command('post_ad', { title, category, body })" in search
    assert "command('withdraw_ad', { ad_id: adId })" in search
    assert "poster_identity_id" in search
    assert "Give the ad a short title." in search
    assert "Name a category." in search
    assert "Shorten the ad. The limit is 500 characters." in search
    assert "Posted on this profile." in search
    assert "Posted on the board." in search
    assert "A disconnected post stays on this profile." in search
    assert "Take down the " in search
    assert "Category for this ad" in search
    assert "Ad category'" not in search
    assert "join_room" not in search
    assert ".ask.post textarea" in css
    assert "Take down removes an ad you posted." in search
    assert "An empty title and an empty category are refused and are not sent." in search
    assert "A post names a category and a title." in search
    assert "People can be asked to be a friend." in search
    assert "The page size and the previous and next buttons keep the matches to one page." in search
    assert "Take down removes an ad you posted." in readme
    assert "An empty title and an empty category are refused and are not sent." in readme


def test_an_info_mark_is_a_circled_i_and_shows_on_hover() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web"
    info = (root / "modules" / "info.js").read_text(encoding="utf-8")
    css = (root / "desk.css").read_text(encoding="utf-8")
    plugins = (root / "modules" / "plugins.js").read_text(encoding="utf-8")
    moderation = (root / "modules" / "moderation.js").read_text(encoding="utf-8")
    parcel = (root / "modules" / "parcel.js").read_text(encoding="utf-8")
    readme = (root.parent / "README.md").read_text(encoding="utf-8")
    assert "mouseenter" in info
    assert "className = 'info-mark'" in info
    assert "textContent = 'i'" in info
    assert ".title" not in info
    assert "button.info-mark" in css
    assert ".info-tip" in css
    assert "border-radius: 999px" in css
    assert "infoMark(" in plugins
    assert "infoMark(" in moderation
    assert "infoMark(" in parcel
    assert "button.title" not in plugins
    assert "label.title" not in plugins
    assert "Keep one sandboxed process for one hour. It wakes on resident.wake." in plugins
    assert "A circled i holds a longer note" in readme
    for name in ("chat.js", "friends.js", "groups.js", "hear.js", "mail.js", "people.js", "trust.js", "rooms.js", "search.js", "you.js", "things.js", "inventory.js", "artifacts.js"):
        module = (root / "modules" / name).read_text(encoding="utf-8")
        assert "infoMark(" in module
    profile = (root / "modules" / "profile.js").read_text(encoding="utf-8")
    assert "infoMark(" not in profile
    chat = (root / "modules" / "chat.js").read_text(encoding="utf-8")
    assert "Whisper carries 10 meters. Say carries 20. Shout reaches every parcel on this node that hears outside chat." in chat
    assert "// Whisper carries" not in chat


def test_the_floor_shows_a_rezzed_artifact() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    artifacts = (root / "web" / "modules" / "artifacts.js").read_text(encoding="utf-8")
    desk = (root / "web" / "desk.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "floor-artifact" in place
    assert "ctx.state.rezzed" in place
    assert "command('rezzed'" not in place
    assert "command('take'" not in place
    assert "command('edit'" in place
    assert "command('place'" not in place
    assert "join_room" not in place
    assert "A rezzed artifact sits on this land." in place
    assert "Take stays on Room artifacts." in place
    assert "Take and edit stay on Room artifacts." not in place
    assert "ctx.state.rezzed = rezzed" in artifacts
    assert "ctx.place.refresh" in artifacts
    assert "rezzed: null" in desk
    assert "state.rezzed = null" in desk
    assert ".floor-artifact .floor-mark" in css
    assert "A rezzed artifact sits on this land." in readme
    assert "Take stays on Room artifacts." in readme
    assert "Take and edit stay on Room artifacts." not in readme
    assert "join_room" not in artifacts


def test_a_click_on_the_land_walks_there() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "event.target !== floor" in place
    assert "function walkTo(" in place
    assert place.count("form: 'absolute'") == 2
    assert place.count("form: 'delta'") == 1
    assert "target_x" in place
    assert "target_z" in place
    assert "Walk up" in place
    assert "Walk down" in place
    assert "Click the land to walk there." in place
    assert "Up and down move one meter." in place
    assert "join_room" not in place
    assert "cursor: pointer" in css
    assert "Click the land to walk there." in readme
    assert "Up and down move one meter." in readme


def test_a_drag_moves_a_rezzed_artifact() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "function bindArtifact(" in place
    assert "command('edit'" in place
    assert "command('take'" not in place
    assert "artifact_id" in place
    assert "reloadArtifacts" in place
    assert "Move the " in place
    assert "Drag moves one." in place
    assert "Moving needs the edit permission." in place
    assert "Someone else's lock stays." in place
    assert "Name a location before a move." in place
    assert "join_room" not in place
    assert "Drag moves one." in readme
    assert "Moving needs the edit permission." in readme
    assert "Someone else's lock stays." in readme


def test_on_the_land_places_at_the_click() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    inventory = (root / "web" / "modules" / "inventory.js").read_text(encoding="utf-8")
    desk = (root / "web" / "desk.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    listener = place.split("floor.addEventListener('pointerdown'", 1)[1]
    assert "command('place'" not in place
    assert "placeOnLand" in place
    assert "function landPoint(" in place
    assert "Click the land to place this." in place
    assert "On the land places what you carry at the click and keeps your height." in place
    assert "It does not walk." in place
    assert listener.index("ctx.state.landPlace") < listener.index("walkTo(spot)")
    assert "join_room" not in place
    assert place.count("form: 'absolute'") == 2
    assert "export function placeOnLand" in inventory
    assert "command('place'" in inventory
    assert "Place ${name} on the land" in inventory
    assert "On the land waits for a click." in inventory
    assert "keeps your height" in inventory
    assert "It does not walk." in inventory
    assert "It does not join a room." in inventory
    assert "join_room" not in inventory
    assert "landPlace: ''" in desk
    assert desk.count("state.landPlace = ''") >= 3
    assert ".floor.placing" in css
    assert "cursor: crosshair" in css
    assert "On the land places what you carry at the click and keeps your height." in readme
    assert "On the land waits for a click." in readme


def test_a_turn_on_the_land_keeps_the_point() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    turn = place.split("async function turnArtifact", 1)[1].split("function bindArtifact", 1)[0]
    command = turn.split("ctx.command('edit'", 1)[1].split("});")[0]
    assert "function nextTurn(" in place
    assert "function face(" in place
    assert "async function turnArtifact(" in place
    assert "rotation_z:" in command
    assert " x:" not in command
    assert " y:" not in command
    assert " z:" not in command
    assert "command('take'" not in place
    assert "Turn the " in place
    assert "floor-turn" in place
    assert "floor-facing" in place
    assert "Turn steps forty-five degrees around z and keeps the stored point." in place
    assert "Turning needs the edit permission." in place
    assert "Name a location before a turn when there is none." in place
    assert "Someone else's lock stays." in place
    assert "join_room" not in place
    assert ".floor-facing" in css
    assert ".floor-turn" in css
    assert "Turn steps forty-five degrees around z and keeps the stored point." in readme
    assert "Turning needs the edit permission." in readme
    assert "Someone else's lock stays." in readme


def test_a_raise_on_the_land_keeps_the_point_and_the_turn() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    lift = place.split("async function liftArtifact", 1)[1].split("function bindArtifact", 1)[0]
    command = lift.split("ctx.command('edit'", 1)[1].split("});")[0]
    assert "async function liftArtifact(" in place
    assert "meters.toFixed(2)" in place
    assert "x," in command
    assert "y," in command
    assert "z: nextZ" in command
    assert "rotation" not in command
    assert "liftArtifact(item, 1)" in place
    assert "liftArtifact(item, -1)" in place
    assert "Raise the " in place
    assert "Lower the " in place
    assert "floor-lift" in place
    assert "floor-height" in place
    assert "floor-pose" in place
    assert "Raise and lower move one meter and keep the point on the land." in place
    assert "The turn stays." in place
    assert "Raise and lower need the edit permission." in place
    assert "Name a location before a raise when there is none." in place
    assert "Someone else's lock stays." in place
    assert "command('take'" not in place
    assert "join_room" not in place
    assert ".floor-lift" in css
    assert ".floor-height" in css
    assert ".floor-pose" in css
    assert "Raise and lower move one meter and keep the point on the land." in readme
    assert "The turn stays." in readme
    assert "Raise and lower need the edit permission." in readme


def test_the_picture_rises_above_the_room_floor() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    hang = place.split("function hang(", 1)[1].split("async function liftArtifact", 1)[0]
    assert "function hang(" in place
    assert "bounds.min_z" in hang
    assert "Math.round(meters * 14)" in hang
    assert "Math.min(72," in hang
    assert "floor-aloft" in hang
    assert "floor-stem" in hang
    assert "floor-book" in hang
    assert "floor-facing" in hang
    assert "ctx.command" not in hang
    assert "hang(el, bounds, location && location.z)" in place
    assert "The picture rises fourteen pixels a meter above the room floor, to the nearest pixel, and stops at seventy-two." in place
    assert "The shadow stays on the stored point." in place
    assert "Drag still moves that point." in place
    assert "The picture is not a new location." in place
    assert "command('take'" not in place
    assert "join_room" not in place
    assert ".floor-aloft" in css
    assert ".floor-stem" in css
    assert ".floor-book" in css
    assert "The picture rises fourteen pixels a meter above the room floor, to the nearest pixel, and stops at seventy-two." in readme
    assert "The shadow stays on the stored point." in readme
    assert "The picture is not a new location." in readme


def test_you_rise_above_the_room_floor() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    people = place.split("for (const person of people)", 1)[1].split("const objects = Array.isArray(view.objects)", 1)[0]
    book = css.split(".floor-book {", 1)[1].split("}", 1)[0]
    assert "hang(self, bounds, height)" in people
    assert "hang(other, bounds, height)" in people
    assert "marker('floor-you'" in people
    assert "marker('floor-person'" in people
    assert "el.style.zIndex = String(rise)" in place
    assert "You rise fourteen pixels a meter above the room floor, to the nearest pixel, and stop at seventy-two." in place
    assert "Someone else rises the same way." in place
    assert "Clicking the picture does not walk." in place
    assert "A higher picture paints in front." in place
    assert "join_room" not in place
    assert ".floor-mark.floor-aloft" in css
    assert ".floor-you .floor-book" in css
    assert ".floor-person .floor-book" in css
    assert "pointer-events: auto" in book
    assert "You rise fourteen pixels a meter above the room floor, to the nearest pixel, and stop at seventy-two." in readme
    assert "Someone else rises the same way." in readme
    assert "Clicking the picture does not walk." in readme
    assert "A higher picture paints in front." in readme


def test_your_name_rides_on_the_picture() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    hang = place.split("function hang(", 1)[1].split("async function liftArtifact", 1)[0]
    assert "floor-you" in hang
    assert "floor-person" in hang
    assert "floor-rider" in hang
    assert "floor-label" in hang
    assert "floor-status" in hang
    assert "else if (!named) book.setAttribute('aria-hidden', 'true')" in hang
    assert "ctx.command" not in hang
    assert "Your name rides on the picture." in place
    assert "Someone else's name rides the same way." in place
    assert "Clicking the name does not walk." in place
    assert "join_room" not in place
    assert ".floor-rider" in css
    assert "Your name rides on the picture." in readme
    assert "Someone else's name rides the same way." in readme
    assert "Clicking the name does not walk." in readme


def test_your_height_rides_on_the_picture() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    hang = place.split("function hang(", 1)[1].split("async function liftArtifact", 1)[0]
    assert "floor-you" in hang
    assert "floor-person" in hang
    assert "floor-rider" in hang
    assert "floor-height" in hang
    assert "meters.toFixed(2)" in hang
    assert "ctx.command" not in hang
    assert "Your height rides on the picture." in place
    assert "Someone else's height rides the same way." in place
    assert "The number is meters above the room floor, to two places." in place
    assert "On the floor, the number stays off." in place
    assert "Clicking the height does not walk." in place
    assert "join_room" not in place
    assert ".floor-height" in css
    assert "Your height rides on the picture." in readme
    assert "Someone else's height rides the same way." in readme
    assert "The number is meters above the room floor, to two places." in readme
    assert "On the floor, the number stays off." in readme
    assert "Clicking the height does not walk." in readme


def test_the_artifact_rides_on_the_picture() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client"
    place = (root / "web" / "modules" / "place.js").read_text(encoding="utf-8")
    css = (root / "web" / "desk.css").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    hang = place.split("function hang(", 1)[1].split("async function liftArtifact", 1)[0]
    posed = place.find("pose.className = 'floor-pose'")
    lifted = place.find("hang(el, bounds, location && location.z)")
    assert posed != -1 and lifted != -1 and posed < lifted
    assert "floor-pose" in hang
    assert "floor-label" in hang
    assert "floor-height" in hang
    assert "meters.toFixed(2)" in hang
    assert "if (!(meters > 0)) return" in hang
    assert "ctx.command" not in hang
    assert "heightNote" not in place
    assert "The artifact's name rides on the picture." in place
    assert "Its height rides the same way." in place
    assert "Turn, raise, and lower ride with them." in place
    assert "On the floor, they stay with the mark." in place
    assert "Clicking them still turns, raises, and lowers." in place
    assert "join_room" not in place
    assert ".floor-artifact .floor-rider" in css
    assert ".floor-book .floor-pose" in css
    assert "The artifact's name rides on the picture." in readme
    assert "Its height rides the same way." in readme
    assert "Turn, raise, and lower ride with them." in readme
    assert "On the floor, they stay with the mark." in readme
    assert "Clicking them still turns, raises, and lowers." in readme
