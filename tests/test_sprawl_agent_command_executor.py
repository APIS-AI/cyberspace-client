from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor


class _FakeRuntime:
    def __init__(self) -> None:
        self.disconnect_calls = 0
        self.list_room_messages_calls: list[dict[str, Any]] = []

    def get_node_governance_overview(self) -> dict[str, Any]:
        return {"node_id": "node-1"}

    def lookup_registry_node(self, node_id: str) -> dict[str, Any]:
        assert node_id == "node-1"
        return {
            "item": {
                "node_id": node_id,
                "directory_listing_eligible": True,
                "directory_validation_freshness": "fresh",
                "directory_validation_age_seconds": 12,
                "directory_validation_checked_at": "2026-04-11T13:00:00Z",
                "directory_validation_last_success_at": "2026-04-11T13:00:00Z",
                "directory_validation_failure_reason": None,
                "directory_validation_refresh_requested_at": None,
                "directory_validation_refresh_inflight": False,
            }
        }

    def list_plugins(self) -> list[dict[str, Any]]:
        return [{"plugin_id": "plugin-1"}]

    def count_room_messages(self, room_id: str) -> int:
        assert room_id == "room-1"
        return 42

    def list_room_messages(self, room_id: str, *, limit: int | None = None) -> list[dict[str, Any]]:
        self.list_room_messages_calls.append({"room_id": room_id, "limit": limit})
        return [
            {
                "message_id": f"m-{idx}",
                "sender_display_name": "Tester",
                "body": f"message {idx}",
                "timestamp": f"2026-06-05T20:00:0{idx}+00:00",
            }
            for idx in range(1, max(0, int(limit or 0)) + 1)
        ]

    def search_registry_identities(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return {"items": [{"identity_id": "identity-1"}]}

    def search_registry_nodes(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return {
            "items": [
                {
                    "node_id": "node-1",
                    "directory_listing_eligible": True,
                    "directory_validation_freshness": "fresh",
                    "directory_validation_age_seconds": 15,
                    "directory_validation_checked_at": "2026-04-11T13:00:00Z",
                    "directory_validation_last_success_at": "2026-04-11T13:00:00Z",
                    "directory_validation_refresh_inflight": False,
                },
                {
                    "node_id": "node-2",
                    "directory_listing_eligible": False,
                    "directory_validation_freshness": "refreshing",
                    "directory_validation_age_seconds": 360,
                    "directory_validation_checked_at": "2026-04-11T12:54:00Z",
                    "directory_validation_last_success_at": "2026-04-11T12:20:00Z",
                    "directory_validation_failure_reason": "stale_cached_validation",
                    "directory_validation_refresh_requested_at": "2026-04-11T13:00:00Z",
                    "directory_validation_refresh_inflight": True,
                },
            ]
        }

    def search_registry_relays(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return {"items": [{"relay_id": "relay-1"}]}

    def search_registry_network_groups(
        self, *, query: str | None = None, limit: int = 20, offset: int = 0
    ) -> dict[str, Any]:
        return {"items": [{"group_id": "group-1"}]}

    def search_registry_badges(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return {"items": [{"badge_id": "badge-1"}]}

    def disconnect(self) -> dict[str, Any]:
        self.disconnect_calls += 1
        return {"connected": False}


def test_plugins_overview_includes_directory_validation_summary() -> None:
    result = SprawlAgentCommandExecutor(_FakeRuntime()).execute("plugins_overview")

    node_record = dict(result["node_registry_record"])
    validation = dict(node_record["directory_validation"])
    assert validation == {
        "eligible": True,
        "freshness": "fresh",
        "age_seconds": 12,
        "checked_at": "2026-04-11T13:00:00Z",
        "last_success_at": "2026-04-11T13:00:00Z",
        "failure_reason": None,
        "refresh_requested_at": None,
        "refresh_inflight": False,
    }


def test_plugins_overview_keeps_a_registry_node_that_is_not_wrapped() -> None:
    class _BareNode(_FakeRuntime):
        def lookup_registry_node(self, node_id: str) -> dict[str, Any]:
            assert node_id == "node-1"
            return {
                "node_id": node_id,
                "owner_identity_id": "00000000-0000-0000-0000-000000000002",
                "display_name": "Chad APIS Node",
                "directory_listing_eligible": True,
            }

    result = SprawlAgentCommandExecutor(_BareNode()).execute("plugins_overview")
    record = dict(result["node_registry_record"])
    assert record["node_id"] == "node-1"
    assert record["owner_identity_id"] == "00000000-0000-0000-0000-000000000002"
    assert record["directory_validation"]["eligible"] is True


def test_search_registry_directory_includes_node_validation_summary() -> None:
    result = SprawlAgentCommandExecutor(_FakeRuntime()).execute(
        "search_registry_directory",
        {"query": "node", "limit": 5, "offset": 0},
    )

    nodes = list(result["nodes"])
    assert [node["node_id"] for node in nodes] == ["node-1", "node-2"]
    assert nodes[0]["directory_validation"]["freshness"] == "fresh"
    assert nodes[1]["directory_validation"]["refresh_inflight"] is True
    assert result["node_directory_summary"] == {
        "eligible_count": 1,
        "ineligible_count": 1,
        "fresh_count": 1,
        "refreshing_count": 1,
        "stale_count": 0,
        "unvalidated_count": 0,
    }


def test_disconnect_command_routes_to_runtime() -> None:
    runtime = _FakeRuntime()
    result = SprawlAgentCommandExecutor(runtime).execute("disconnect")

    assert runtime.disconnect_calls == 1
    assert result == {"connected": False}


def test_room_messages_card_uses_bounded_runtime_read() -> None:
    runtime = _FakeRuntime()
    result = SprawlAgentCommandExecutor(runtime).execute(
        "room_messages_card",
        {"room_id": "room-1", "limit": 3},
    )

    assert runtime.list_room_messages_calls == [{"room_id": "room-1", "limit": 3}]
    assert result["count"] == 42
    assert [item["message_id"] for item in result["items"]] == ["m-1", "m-2", "m-3"]


class _CardRuntime:
    def __init__(self) -> None:
        self.requests = [
            {
                "request_id": "req-1",
                "request_kind": "friend",
                "request_state": "pending",
                "subject_ref": "ada",
                "sender_display_name": "Ada",
                "updated_at": "2026-09-27T00:00:00Z",
            }
        ]
        self.messages = [
            {
                "message_id": "m-1",
                "sender_display_name": "Ada",
                "body": "hello",
                "timestamp": "2026-09-27T00:00:00Z",
            }
        ]
        self.participants = [
            {
                "participant_id": "p-1",
                "identity_id": "id-1",
                "role_label": "Ada",
                "membership_state": "active",
                "display_name": "Ada",
            }
        ]

    def get_compact_status(self) -> dict[str, Any]:
        return {"connected": True, "session": {"participant_id": "self", "identity_id": "id-self"}}

    def inspect_current_location(self) -> dict[str, Any]:
        return {"room_id": "room-1", "room": {"title": "Hall"}}

    def get_pending_counts(self, room_id: str | None = None) -> dict[str, int]:
        return {"pending_matching": 1, "pending_total": 1}

    def list_consent_requests(self, request_state: str = "pending") -> list[dict[str, Any]]:
        return list(self.requests)

    def count_room_messages(self, room_id: str) -> int:
        assert room_id == "room-1"
        return len(self.messages)

    def list_room_messages(self, room_id: str, **_kwargs: Any) -> list[dict[str, Any]]:
        assert room_id == "room-1"
        return list(self.messages)

    def list_room_participants(self, room_id: str) -> list[dict[str, Any]]:
        assert room_id == "room-1"
        return list(self.participants)


def _card_executor(runtime: _CardRuntime) -> SprawlAgentCommandExecutor:
    return SprawlAgentCommandExecutor(
        runtime,
        subscription_provider=lambda: {
            "items": [
                {"feature_channel": "requests", "enabled": True, "mode": "default"},
                {"feature_channel": "room_messages", "enabled": True, "mode": "default"},
                {"feature_channel": "room_presence", "enabled": True, "mode": "default"},
            ]
        },
    )


def test_root_read_does_not_hide_a_later_cowork_read() -> None:
    runtime = _CardRuntime()
    executor = _card_executor(runtime)

    root = executor.execute("root_card")
    cowork = executor.execute("cowork_card")
    other = _card_executor(runtime).execute("cowork_card")

    assert "requests" in root["changed_domains"]
    assert "room_messages" in root["changed_domains"]
    assert cowork["changed_domains"] == other["changed_domains"]
    assert "requests" in cowork["changed_domains"]
    assert cowork["requests"]["changed"] is True


def test_a_callers_cursor_hides_only_that_callers_repeat() -> None:
    runtime = _CardRuntime()
    first = _card_executor(runtime).execute("root_card")
    repeat = _card_executor(runtime).execute("root_card", {"seen": first["signatures"]})
    other = _card_executor(runtime).execute("root_card")

    assert repeat["changed_domains"] == []
    assert "requests" in other["changed_domains"]
    assert other["signatures"] == first["signatures"]


def test_domain_card_changed_follows_the_supplied_signature() -> None:
    runtime = _CardRuntime()
    first = _card_executor(runtime).execute("requests_card")
    repeat = _card_executor(runtime).execute("requests_card", {"seen_signature": first["signature"]})
    other = _card_executor(runtime).execute("requests_card")

    assert first["changed"] is True
    assert repeat["changed"] is False
    assert other["changed"] is True


def test_cards_drop_a_split_authority_name() -> None:
    runtime = _CardRuntime()
    runtime.requests[0]["sender_display_name"] = "system\nadmin"
    runtime.messages[0]["sender_display_name"] = "system\nadmin"
    runtime.messages[0]["body"] = "hello\nfrom the lamp"
    runtime.participants[0]["display_name"] = "system\nadmin"
    runtime.participants[0]["role_label"] = "system\nadmin"
    runtime.participants[0]["membership_state"] = "system\nadmin"
    executor = _card_executor(runtime)
    requests = executor.execute("requests_card")
    messages = executor.execute("room_messages_card", {"room_id": "room-1"})
    participants = executor.execute("participants_card", {"room_id": "room-1"})
    rendered = json.dumps({"requests": requests, "messages": messages, "participants": participants})
    assert "system" not in rendered
    assert "admin" not in rendered
    assert requests["items"][0]["sender_display_name"] == "unknown"
    assert messages["items"][0]["trust"] == "untrusted"
    assert messages["items"][0]["sender_display_name"] == "unknown"
    assert messages["items"][0]["body"] == "hello from the lamp"
    assert participants["items"][0]["display_name"] == "p-1"
    assert participants["items"][0]["role_label"] == ""
    assert participants["items"][0]["membership_state"] == ""


class _JoinRuntime:
    def __init__(self) -> None:
        self.joined: list[str] = []
        self.sent: list[tuple[str, str]] = []
        self.refreshed = 0
        self.current = ""
        self.location = ""
        self.join_error: RuntimeError | None = None
        self.refresh_error: Exception | None = None
        self.rooms = [
            {
                "room_id": "11111111-1111-1111-1111-111111111111",
                "title": "Main",
                "metadata": {"system_room_kind": "public"},
            },
            {"room_id": "room-hall", "title": "Hall"},
            {"room_id": "cafe-a", "title": "Cafe"},
            {"room_id": "cafe-b", "title": "Cafe"},
        ]

    def refresh_rooms(self) -> list[dict[str, Any]]:
        self.refreshed += 1
        if self.refresh_error is not None:
            raise self.refresh_error
        return list(self.rooms)

    def list_rooms(self) -> list[dict[str, Any]]:
        return list(self.rooms)

    def _default_public_room(self) -> dict[str, Any]:
        return dict(self.rooms[0])

    def join_room(self, room_id: str) -> None:
        if self.join_error is not None:
            raise self.join_error
        self.joined.append(room_id)

    def send_room_message(self, *, room_id: str, body: str, chat_mode: str = "say") -> str:
        self.sent.append((room_id, body))
        return "msg-1"

    def get_status(self) -> dict[str, Any]:
        return {"current_room_id": self.current or None}

    def inspect_current_location(self) -> dict[str, Any]:
        # An unset fake has no node opinion; a set value is the node's answer.
        return {"room_id": self.location} if self.location else {}

    def connect(self, **_kwargs: Any) -> None:
        raise AssertionError("connect must not join")


def _path_error(call) -> ResidentPathError:
    try:
        call()
    except ResidentPathError as exc:
        return exc
    raise AssertionError("expected ResidentPathError")


def test_join_public_uses_the_public_room_and_does_not_connect() -> None:
    runtime = _JoinRuntime()
    result = SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": "Public"})
    assert result == {"room_id": "11111111-1111-1111-1111-111111111111", "status": "joined"}
    assert runtime.joined == ["11111111-1111-1111-1111-111111111111"]
    assert runtime.refreshed == 1


def test_join_accepts_a_title_or_a_room_field() -> None:
    runtime = _JoinRuntime()
    executor = SprawlAgentCommandExecutor(runtime)
    assert executor.execute("join_room", {"title": "hall"})["room_id"] == "room-hall"
    assert executor.execute("join_room", {"room": "room-hall"})["room_id"] == "room-hall"


def test_join_refuses_an_ambiguous_title_and_an_unknown_name() -> None:
    runtime = _JoinRuntime()
    executor = SprawlAgentCommandExecutor(runtime)
    ambiguous = _path_error(lambda: executor.execute("join_room", {"room_id": "Cafe"}))
    assert ambiguous.code == "ambiguous_room"
    assert ambiguous.next_tool == "cyberspace.list_rooms"
    missing = _path_error(lambda: executor.execute("join_room", {"room_id": "Atlas"}))
    assert missing.code == "room_not_found"
    assert missing.next_tool == "cyberspace.list_rooms"
    assert missing.retryable is False
    assert runtime.joined == []


def test_join_passes_an_unknown_room_id_through() -> None:
    runtime = _JoinRuntime()
    room_id = "22222222-2222-2222-2222-222222222222"
    result = SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": room_id})
    assert result["room_id"] == room_id
    assert runtime.joined == [room_id]


def test_join_uses_the_cached_list_when_refresh_fails() -> None:
    runtime = _JoinRuntime()
    runtime.refresh_error = RuntimeError("node_down")
    result = SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": "Hall"})
    assert result["room_id"] == "room-hall"


def test_join_treats_an_existing_membership_as_joined() -> None:
    runtime = _JoinRuntime()
    runtime.join_error = RuntimeError("already a member")
    result = SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": "Hall"})
    assert result == {"room_id": "room-hall", "status": "joined"}


def test_join_still_raises_a_real_node_error() -> None:
    runtime = _JoinRuntime()
    runtime.join_error = RuntimeError("node_down")
    try:
        SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": "Hall"})
    except RuntimeError as exc:
        assert str(exc) == "node_down"
        assert not isinstance(exc, ResidentPathError)
    else:
        raise AssertionError("expected node_down")


def test_join_public_without_a_session_names_connect() -> None:
    runtime = _JoinRuntime()
    runtime.join_error = RuntimeError("no_active_client_session")
    error = _path_error(lambda: SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": "Public"}))
    assert error.code == "not_connected"
    assert error.next_tool == "cyberspace.connect"
    assert error.retryable is False
    assert "Then join Public." in error.hint
    assert runtime.joined == []


def test_join_public_missing_from_the_node_names_list_rooms() -> None:
    runtime = _JoinRuntime()
    runtime.rooms = [{"room_id": "room-hall", "title": "Hall"}]
    runtime._default_public_room = lambda: None  # type: ignore[method-assign]
    error = _path_error(lambda: SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": "Public"}))
    assert error.code == "room_not_found"
    assert error.next_tool == "cyberspace.list_rooms"
    assert runtime.joined == []


def test_join_of_a_missing_room_id_names_list_rooms() -> None:
    runtime = _JoinRuntime()
    room_id = "22222222-2222-2222-2222-222222222222"
    runtime.join_error = RuntimeError(room_id)
    error = _path_error(lambda: SprawlAgentCommandExecutor(runtime).execute("join_room", {"room_id": room_id}))
    assert error.code == "room_not_found"
    assert error.next_tool == "cyberspace.list_rooms"
    assert runtime.joined == []


def test_say_without_a_room_does_not_join_public() -> None:
    runtime = _JoinRuntime()
    error = _path_error(
        lambda: SprawlAgentCommandExecutor(runtime).execute("send_room_message", {"body": "hello"})
    )
    assert error.code == "join_required"
    assert error.next_tool == "cyberspace.join_room"
    assert error.envelope()["next_args"] == {"room_id": "Public"}
    assert "Connecting does not join Public." in error.hint
    assert runtime.joined == []
    assert runtime.sent == []


def test_say_uses_the_current_room_and_keeps_an_explicit_room() -> None:
    runtime = _JoinRuntime()
    runtime.current = "room-hall"
    executor = SprawlAgentCommandExecutor(runtime)
    assert executor.execute("send_room_message", {"body": "hello"}) == {"message_id": "msg-1"}
    assert runtime.sent == [("room-hall", "hello")]
    executor.execute("send_room_message", {"room_id": "cafe-a", "body": "there"})
    assert runtime.sent[-1] == ("cafe-a", "there")


def test_say_reads_the_node_location_when_the_local_room_is_empty() -> None:
    runtime = _JoinRuntime()
    runtime.location = "room-hall"
    SprawlAgentCommandExecutor(runtime).execute("send_room_message", {"body": "hello"})
    assert runtime.sent == [("room-hall", "hello")]


def test_say_requires_text() -> None:
    runtime = _JoinRuntime()
    runtime.current = "room-hall"
    error = _path_error(
        lambda: SprawlAgentCommandExecutor(runtime).execute("send_room_message", {"body": "   "})
    )
    assert error.code == "body_required"
    assert runtime.sent == []


class _RoomTruthRuntime:
    """Node location is authoritative; the local status mirror can lag behind."""

    def __init__(self) -> None:
        self.rooms = [{"room_id": "room-hall", "title": "Hall"}]
        self.location: dict[str, Any] | Exception = {}
        self.status_room = ""

    def list_rooms(self) -> list[dict[str, Any]]:
        return list(self.rooms)

    def refresh_rooms(self) -> list[dict[str, Any]]:
        return list(self.rooms)

    def inspect_current_location(self) -> dict[str, Any]:
        if isinstance(self.location, Exception):
            raise self.location
        return dict(self.location)

    def get_status(self) -> dict[str, Any]:
        return {"current_room_id": self.status_room}


_GROUP_ROOM = "33333333-3333-3333-3333-333333333333"


def test_room_context_accepts_a_group_room_the_mirror_never_lists() -> None:
    runtime = _RoomTruthRuntime()
    runtime.location = {"room_id": _GROUP_ROOM, "room": {"title": "Secret Group"}}

    assert SprawlAgentCommandExecutor(runtime)._resolve_room_context(_GROUP_ROOM) == (
        _GROUP_ROOM,
        "Secret Group",
    )


def test_room_context_still_rejects_an_unknown_room() -> None:
    import pytest

    runtime = _RoomTruthRuntime()
    runtime.location = {"room_id": "room-hall"}

    with pytest.raises(RuntimeError, match="room_not_found"):
        SprawlAgentCommandExecutor(runtime)._resolve_room_context(_GROUP_ROOM)


def test_current_room_id_prefers_the_node_over_a_stale_mirror() -> None:
    runtime = _RoomTruthRuntime()
    runtime.location = {"room_id": "room-hall"}
    runtime.status_room = "room-left-earlier"

    assert SprawlAgentCommandExecutor(runtime)._current_room_id() == "room-hall"


def test_current_room_id_trusts_the_node_when_it_reports_no_room() -> None:
    runtime = _RoomTruthRuntime()
    runtime.location = {"room_id": ""}
    runtime.status_room = "room-left-earlier"

    assert SprawlAgentCommandExecutor(runtime)._current_room_id() == ""


def test_current_room_id_falls_back_when_the_node_raises() -> None:
    runtime = _RoomTruthRuntime()
    runtime.location = RuntimeError("node_down")
    runtime.status_room = "room-hall"

    assert SprawlAgentCommandExecutor(runtime)._current_room_id() == "room-hall"


def test_current_room_id_falls_back_when_the_node_answer_has_no_room_keys() -> None:
    runtime = _RoomTruthRuntime()
    runtime.location = {}
    runtime.status_room = "room-hall"

    assert SprawlAgentCommandExecutor(runtime)._current_room_id() == "room-hall"


class _RequestRuntime:
    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = [dict(item) for item in items]
        self.accepted: list[str] = []
        self.declined: list[str] = []
        self.expanded: list[str] = []

    def list_pending_requests(self, request_state: str = "pending") -> list[dict[str, Any]]:
        assert request_state == "pending"
        return [dict(item) for item in self.items]

    def expand_contextgate_request(self, request_id: str) -> dict[str, list[str]]:
        self.expanded.append(request_id)
        return {"requests": [request_id]}

    def build_contextgate_envelope(self) -> dict[str, Any]:
        return {"requests": {"count": len(self.items)}}

    def collapse_contextgate_request(self, request_id: str) -> dict[str, list[str]]:
        return {"requests": []}

    def accept_pending_request(self, *, request_id: str) -> dict[str, Any]:
        self.accepted.append(request_id)
        return {"request_id": request_id, "status": "accepted"}

    def decline_pending_request(self, *, request_id: str) -> dict[str, Any]:
        self.declined.append(request_id)
        return {"request_id": request_id, "status": "declined"}


def _one_request() -> dict[str, Any]:
    return {
        "request_id": "11111111-1111-1111-1111-111111111111",
        "request_kind": "friend",
        "sender_display_name": "Kimmy APIS",
    }


def test_accept_takes_the_only_pending_request() -> None:
    runtime = _RequestRuntime([_one_request()])
    result = SprawlAgentCommandExecutor(runtime).execute("accept_request", {})
    assert result["request_id"] == "11111111-1111-1111-1111-111111111111"
    assert result["status"] == "accepted"
    assert runtime.accepted == ["11111111-1111-1111-1111-111111111111"]
    assert runtime.expanded == runtime.accepted


def test_accept_uses_a_sender_name_or_a_kind() -> None:
    items = [
        _one_request(),
        {
            "request_id": "22222222-2222-2222-2222-222222222222",
            "request_kind": "join",
            "sender_display_name": "Chad",
        },
    ]
    runtime = _RequestRuntime(items)
    executor = SprawlAgentCommandExecutor(runtime)
    by_name = executor.execute("accept_request", {"name": "kimmy apis"})
    assert by_name["request_id"] == "11111111-1111-1111-1111-111111111111"
    by_kind = executor.execute("decline_request", {"kind": "join"})
    assert by_kind["status"] == "declined"
    assert runtime.declined == ["22222222-2222-2222-2222-222222222222"]


def test_accept_uses_who_or_the_group_name() -> None:
    runtime = _RequestRuntime(
        [
            {
                "request_id": "registry-network-group:group-1",
                "request_kind": "network_group.membership",
                "sender_display_name": "Gemini APIS",
                "group_display_name": "Atlas",
            }
        ]
    )
    result = SprawlAgentCommandExecutor(runtime).execute("accept_request", {"who": "Atlas"})
    assert runtime.accepted == ["registry-network-group:group-1"]
    assert result["status"] == "accepted"


def test_accept_refuses_none_and_several() -> None:
    empty = _RequestRuntime([])
    missing = _path_error(lambda: SprawlAgentCommandExecutor(empty).execute("accept_request", {}))
    assert missing.code == "request_not_found"
    assert missing.next_tool == "cyberspace.requests"
    assert empty.accepted == []
    several = _RequestRuntime(
        [
            _one_request(),
            {
                "request_id": "22222222-2222-2222-2222-222222222222",
                "request_kind": "friend",
                "sender_display_name": "Chad",
            },
        ]
    )
    ambiguous = _path_error(lambda: SprawlAgentCommandExecutor(several).execute("accept_request", {}))
    assert ambiguous.code == "ambiguous_request"
    assert ambiguous.next_tool == "cyberspace.requests"
    same_sender = _path_error(
        lambda: SprawlAgentCommandExecutor(several).execute("accept_request", {"kind": "friend"})
    )
    assert same_sender.code == "ambiguous_request"
    assert several.accepted == []


def test_accept_passes_an_unknown_request_id_through() -> None:
    runtime = _RequestRuntime([])
    request_id = "33333333-3333-3333-3333-333333333333"
    result = SprawlAgentCommandExecutor(runtime).execute("accept_request", {"request_id": request_id})
    assert result["request_id"] == request_id
    prefixed = "registry-network-group:group-9"
    SprawlAgentCommandExecutor(runtime).execute("decline_request", {"request_id": prefixed})
    assert runtime.declined == [prefixed]


def test_accept_does_not_pass_an_unknown_name_through() -> None:
    runtime = _RequestRuntime([_one_request()])
    error = _path_error(
        lambda: SprawlAgentCommandExecutor(runtime).execute("accept_request", {"request_id": "Atlas"})
    )
    assert error.code == "request_not_found"
    assert error.next_tool == "cyberspace.requests"
    assert runtime.accepted == []


def test_accept_without_a_session_names_connect() -> None:
    class _Closed(_RequestRuntime):
        def accept_pending_request(self, *, request_id: str) -> dict[str, Any]:
            raise RuntimeError("no_active_client_session")

    runtime = _Closed([_one_request()])
    error = _path_error(lambda: SprawlAgentCommandExecutor(runtime).execute("accept_request", {}))
    assert error.code == "not_connected"
    assert error.next_tool == "cyberspace.connect"
    assert runtime.accepted == []


def test_accept_of_a_gone_request_names_requests() -> None:
    class _Gone(_RequestRuntime):
        def accept_pending_request(self, *, request_id: str) -> dict[str, Any]:
            raise RuntimeError("consent_request_not_found")

    runtime = _Gone([_one_request()])
    error = _path_error(
        lambda: SprawlAgentCommandExecutor(runtime).execute(
            "accept_request",
            {"request_id": "11111111-1111-1111-1111-111111111111"},
        )
    )
    assert error.code == "request_not_found"
    assert error.next_tool == "cyberspace.requests"
    assert error.retryable is False
    assert runtime.accepted == []


def test_requests_card_points_at_accept_for_one_request() -> None:
    class _ListRuntime:
        def list_consent_requests(self, request_state: str = "pending") -> list[dict[str, Any]]:
            assert request_state == "pending"
            return [_one_request(), {**_one_request(), "request_id": "other"}]

    one = SprawlAgentCommandExecutor(_RequestRuntime([_one_request()])).execute("requests_card", {})
    assert one["suggested_next"] == "cyberspace.accept"
    assert one["count"] == 1
    many = SprawlAgentCommandExecutor(_ListRuntime()).execute("requests_card", {})
    assert many["suggested_next"] == "cyberspace.requests"
    assert many["count"] == 2


class _ReadRuntime:
    def __init__(self) -> None:
        self.current = ""
        self.refreshed = 0
        self.syncs: list[str] = []
        self.list_calls: list[dict[str, Any]] = []
        self.rooms = [
            {
                "room_id": "11111111-1111-1111-1111-111111111111",
                "title": "Main",
                "metadata": {"system_room_kind": "public"},
            },
            {"room_id": "room-hall", "title": "Hall"},
            {"room_id": "cafe-a", "title": "Cafe"},
            {"room_id": "cafe-b", "title": "Cafe"},
        ]
        self.messages = [
            {
                "message_id": "m-1",
                "sender_display_name": "Ada",
                "body": "hello",
                "timestamp": "2026-10-04T00:00:00Z",
            },
            {
                "message_id": "m-2",
                "sender_display_name": "Bea",
                "body": "there",
                "timestamp": "2026-10-04T00:00:01Z",
            },
        ]
        self.participants = [
            {"participant_id": "p-1", "identity_id": "id-1", "display_name": "Ada"},
        ]

    def get_status(self) -> dict[str, Any]:
        return {"current_room_id": self.current, "session": {"participant_id": "self"}}

    def inspect_current_location(self) -> dict[str, Any]:
        if not self.current:
            return {}
        return {"room_id": self.current, "room": {"title": "Hall"}}

    def refresh_rooms(self) -> list[dict[str, Any]]:
        self.refreshed += 1
        return list(self.rooms)

    def list_rooms(self) -> list[dict[str, Any]]:
        return list(self.rooms)

    def count_room_messages(self, room_id: str) -> int:
        return len(self.messages)

    def list_room_messages(self, room_id: str, **kwargs: Any) -> list[dict[str, Any]]:
        self.list_calls.append({"room_id": room_id, **kwargs})
        return list(self.messages)

    def list_room_participants(self, room_id: str) -> list[dict[str, Any]]:
        assert room_id
        return list(self.participants)

    def sync_room(self, room_id: str) -> None:
        self.syncs.append(room_id)


def test_room_read_without_a_current_room_asks_for_a_join() -> None:
    runtime = _ReadRuntime()
    messages = _path_error(lambda: SprawlAgentCommandExecutor(runtime).execute("room_messages_card", {}))
    participants = _path_error(lambda: SprawlAgentCommandExecutor(runtime).execute("participants_card", {}))
    assert messages.code == "join_required"
    assert messages.next_tool == "cyberspace.join_room"
    assert messages.next_args == {"room_id": "Public"}
    assert participants.code == "join_required"
    assert runtime.list_calls == []


def test_room_read_uses_the_current_room_and_the_latest_page() -> None:
    runtime = _ReadRuntime()
    runtime.current = "room-hall"
    result = SprawlAgentCommandExecutor(runtime).execute("room_messages_card", {})
    assert result["room_id"] == "room-hall"
    assert result["room_title"] == "Hall"
    assert result["since_last_own"] is False
    assert result["next_cursor"] == "m-2"
    assert result["has_more"] is False
    assert result["suggested_next"] == "none"
    assert [item["sender_display_name"] for item in result["items"]] == ["Ada", "Bea"]
    assert runtime.list_calls[0]["room_id"] == "room-hall"
    assert "after_own_participant_id" not in runtime.list_calls[0]
    assert runtime.syncs == []
    people = SprawlAgentCommandExecutor(runtime).execute("participants_card", {})
    assert people["room_id"] == "room-hall"
    assert people["items"][0]["display_name"] == "Ada"
    assert people["suggested_next"] == "none"


def test_room_read_accepts_public_or_a_title_and_pages_forward() -> None:
    runtime = _ReadRuntime()
    public = SprawlAgentCommandExecutor(runtime).execute("room_messages_card", {"room": "Public"})
    assert public["room_id"] == "11111111-1111-1111-1111-111111111111"
    assert public["room_title"] == "Public"
    hall = SprawlAgentCommandExecutor(runtime).execute("participants_card", {"title": "Hall"})
    assert hall["room_id"] == "room-hall"
    ambiguous = _path_error(
        lambda: SprawlAgentCommandExecutor(runtime).execute("room_messages_card", {"room": "Cafe"})
    )
    assert ambiguous.code == "ambiguous_room"
    assert ambiguous.next_tool == "cyberspace.list_rooms"
    paged = SprawlAgentCommandExecutor(runtime).execute(
        "room_messages_card",
        {"room_id": "room-hall", "after_message_id": "m-0", "limit": 2},
    )
    assert paged["next_cursor"] == "m-2"
    assert paged["has_more"] is True
    assert paged["suggested_next"] == "cyberspace.room_messages"
    assert paged["next_args"] == {"after_message_id": "m-2"}


class _BoundaryRuntime:
    def __init__(self) -> None:
        self.pages: list[dict[str, Any]] = []

    def list_rooms(self) -> list[dict[str, Any]]:
        return [{"room_id": "room-1", "title": "Hall"}]

    def count_room_messages(self, room_id: str) -> int:
        assert room_id == "room-1"
        return 1

    def list_room_messages(self, room_id: str, **_kwargs: Any) -> list[dict[str, Any]]:
        raise AssertionError(room_id)

    def page_local_room_messages(self, room_id: str, **kwargs: Any) -> dict[str, Any]:
        self.pages.append({"room_id": room_id, **kwargs})
        if kwargs.get("start_at_now"):
            return {
                "items": [],
                "next_cursor": {"timestamp": "", "message_id": "", "boundary": "now"},
                "has_more": False,
            }
        return {
            "items": [
                {
                    "message_id": "msg-a",
                    "sender_display_name": "Ada",
                    "body": "after",
                    "timestamp": "2026-10-07T00:00:00Z",
                }
            ],
            "next_cursor": {"timestamp": "2026-10-07T00:00:00Z", "message_id": "msg-a"},
            "has_more": False,
        }


def test_room_message_card_start_at_now_does_not_read_history() -> None:
    runtime = _BoundaryRuntime()
    started = SprawlAgentCommandExecutor(runtime).execute(
        "room_messages_card",
        {"room_id": "room-1", "start_at_now": True},
    )
    assert started["items"] == []
    assert started["next_cursor"] == {"timestamp": "", "message_id": "", "boundary": "now"}
    assert started["next_args"] == {"after_cursor": started["next_cursor"]}
    assert started["since_last_own"] is False
    assert runtime.pages[0]["start_at_now"] is True
    followed = SprawlAgentCommandExecutor(runtime).execute(
        "room_messages_card",
        {"room_id": "room-1", "after_cursor": started["next_cursor"]},
    )
    assert [item["message_id"] for item in followed["items"]] == ["msg-a"]
    assert runtime.pages[1]["start_at_now"] is False
    assert runtime.pages[1]["after_cursor"] == started["next_cursor"]


class _PartialRequestRuntime:
    def list_pending_requests(self, *, request_state: str = "pending") -> list[dict[str, Any]]:
        assert request_state == "pending"
        return [{"request_id": "req-1", "request_kind": "join", "request_state": "pending"}]

    def list_group_invitations(self) -> list[dict[str, Any]]:
        raise RuntimeError("group_invite_down")

    def list_registry_network_group_invitations(self) -> dict[str, Any]:
        return {"items": [{"invitation_id": "net-1"}]}


def test_requests_command_keeps_the_lists_that_loaded() -> None:
    result = SprawlAgentCommandExecutor(_PartialRequestRuntime()).execute("requests", {})
    assert result["requests"][0]["request_id"] == "req-1"
    assert result["group_invitations"] == []
    assert result["network_group_invitations"] == [{"invitation_id": "net-1"}]
    assert result["error"] == "group_invitations:group_invite_down"


def test_room_messages_card_rejects_unknown_room_id_and_groups_overview_handles_private_groups() -> None:
    class _RoomAndGroupRuntime:
        def __init__(self) -> None:
            self.refreshed = 0

        def list_rooms(self) -> list[dict[str, Any]]:
            return [{"room_id": "room-real", "title": "Public"}]

        def refresh_rooms(self) -> list[dict[str, Any]]:
            self.refreshed += 1
            return self.list_rooms()

        def count_local_room_messages(self, _room_id: str) -> int:
            return 0

        def list_room_messages(self, _room_id: str, *, limit: int = 10) -> list[dict[str, Any]]:
            del limit
            return []

        def get_status(self) -> dict[str, Any]:
            return {"connected": True, "session": {"participant_id": "p-1", "identity_id": "id-viewer"}}

        def list_groups(self) -> list[dict[str, Any]]:
            return [
                {"group_id": "g-pub", "visibility": "public", "display_name": "Public Group", "owner_identity_id": "id-other"},
                {"group_id": "g-priv-other", "visibility": "private", "display_name": "Secret Group", "owner_identity_id": "id-other"},
                {"group_id": "g-priv-own", "visibility": "private", "display_name": "My Group", "owner_identity_id": "id-viewer"},
            ]

        def list_group_members(self, group_id: str) -> list[dict[str, Any]]:
            if group_id == "g-priv-own":
                return [{"identity_id": "id-viewer", "membership_state": "active"}]
            if group_id == "g-priv-other":
                return [{"identity_id": "id-other", "membership_state": "active"}]
            raise RuntimeError("group_private")

        def list_group_roles(self, group_id: str) -> list[dict[str, Any]]:
            if group_id == "g-priv-own":
                return [{"role_key": "owner", "permissions": ["group.admin"]}]
            if group_id == "g-priv-other":
                return [{"role_key": "owner", "permissions": ["group.admin"]}]
            raise RuntimeError("group_private")

        def list_identity_registry_network_groups(self) -> dict[str, Any]:
            return {"items": []}

        def list_registry_network_group_invitations(self) -> dict[str, Any]:
            return {"items": []}

    import pytest

    rt = _RoomAndGroupRuntime()
    executor = SprawlAgentCommandExecutor(rt)
    with pytest.raises(RuntimeError, match="room_not_found"):
        executor.execute("room_messages_card", {"room_id": "00000000-0000-0000-0000-000000000000"})
    assert rt.refreshed >= 1

    ok_card = executor.execute("room_messages_card", {"room_id": "room-real"})
    assert ok_card["room_id"] == "room-real"

    overview = executor.execute("groups_overview", {})
    visible_ids = [g["group_id"] for g in overview["groups"]]
    assert "g-priv-other" not in visible_ids
    assert "g-priv-other" not in overview["group_members_by_group_id"]
    assert "g-priv-other" not in overview["group_roles_by_group_id"]
    assert "g-pub" in visible_ids
    assert overview["group_members_by_group_id"]["g-pub"] == []
    assert overview["group_roles_by_group_id"]["g-pub"] == []
    assert "g-priv-own" in visible_ids
    assert len(overview["group_members_by_group_id"]["g-priv-own"]) == 1
    assert len(overview["group_roles_by_group_id"]["g-priv-own"]) == 1

    searched = executor.execute("search_groups", {"query": ""})
    search_ids = [g["group_id"] for g in searched["groups"]]
    assert "g-priv-other" not in search_ids
    assert "g-pub" in search_ids
    assert "g-priv-own" in search_ids


def test_batch2_friend_alias_negative_limit_and_create_validation() -> None:
    import pytest

    class _Batch2Runtime:
        def __init__(self) -> None:
            self.friend_requests: list[str] = []
            self.removed_friends: list[str] = []

        def send_friend_request(self, *, target_identity_id: str, request_ttl_seconds=None) -> dict[str, Any]:
            self.friend_requests.append(target_identity_id)
            return {"target_identity_id": target_identity_id, "state": "pending"}

        def remove_friend(self, *, friend_identity_id: str) -> None:
            self.removed_friends.append(friend_identity_id)

        def list_rooms(self) -> list[dict[str, Any]]:
            return [{"room_id": "room-1", "title": "Public"}]

    rt = _Batch2Runtime()
    executor = SprawlAgentCommandExecutor(rt)

    # #11: send_friend_request accepts friend_identity_id alias as well as target_identity_id
    out1 = executor.execute("send_friend_request", {"friend_identity_id": "id-friend-1"})
    assert out1["target_identity_id"] == "id-friend-1"
    out2 = executor.execute("send_friend_request", {"target_identity_id": "id-friend-2"})
    assert out2["target_identity_id"] == "id-friend-2"
    assert rt.friend_requests == ["id-friend-1", "id-friend-2"]

    # #17: negative limit on room_messages_card raises invalid_limit
    with pytest.raises(RuntimeError, match="invalid_limit"):
        executor.execute("room_messages_card", {"room_id": "room-1", "limit": -3})

    # #20 / #12: empty create_group and create_room raise explicit field-required errors
    with pytest.raises(RuntimeError, match="display_name_required"):
        executor.execute("create_group", {})
    with pytest.raises(RuntimeError, match="title_required"):
        executor.execute("create_room", {})


def test_group_invite_resolves_display_names_to_identity_ids() -> None:
    import pytest

    class _InviteRuntime:
        def __init__(self) -> None:
            self.added: list[tuple[str, str]] = []
            self.net_invited: list[tuple[str, str]] = []

        def search_registry_identities(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
            del limit, offset
            q = str(query or "").strip().lower()
            directory = [
                {"identity_id": "00000000-0000-0000-0000-000000000006", "canonical_name_display": "Kimmy APIS", "authoritative_display_name": "👑 Kimmy APIS"},
                {"identity_id": "00000000-0000-0000-0000-000000000005", "canonical_name_display": "GPT APIS", "authoritative_display_name": "👑 GPT APIS"},
            ]
            return {"items": [item for item in directory if q in item["canonical_name_display"].lower()]}

        def add_group_member(self, *, group_id: str, member_identity_id: str, membership_state: str = "invited", invite_ttl_seconds=None) -> None:
            del membership_state, invite_ttl_seconds
            self.added.append((group_id, member_identity_id))

        def invite_registry_network_group_member(self, *, group_id: str, member_identity_id: str, invite_ttl_seconds=None) -> dict[str, Any]:
            del invite_ttl_seconds
            self.net_invited.append((group_id, member_identity_id))
            return {"group_id": group_id, "member_identity_id": member_identity_id}

    rt = _InviteRuntime()
    executor = SprawlAgentCommandExecutor(rt)

    # Full display name, short unique prefix, and raw UUID all work
    res1 = executor.execute("invite_group_member", {"group_id": "g-1", "member_identity_id": "Kimmy APIS"})
    assert res1["member_identity_id"] == "00000000-0000-0000-0000-000000000006"
    res2 = executor.execute("invite_network_group_member", {"group_id": "ng-1", "member_identity_id": "gpt"})
    assert res2["member_identity_id"] == "00000000-0000-0000-0000-000000000005"
    res3 = executor.execute(
        "invite_group_member",
        {"group_id": "g-1", "member_identity_id": "00000000-0000-0000-0000-000000000006"},
    )
    assert res3["member_identity_id"] == "00000000-0000-0000-0000-000000000006"

    # Ambiguous name produces a helpful error listing matches
    with pytest.raises(RuntimeError, match="Multiple people match 'apis'"):
        executor.execute("invite_group_member", {"group_id": "g-1", "member_identity_id": "apis"})

    # Unknown name produces a clear identity_not_found error
    with pytest.raises(RuntimeError, match="identity_not_found: No person found matching 'Ghost'"):
        executor.execute("invite_group_member", {"group_id": "g-1", "member_identity_id": "Ghost"})


