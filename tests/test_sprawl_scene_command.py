from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor


def _executor(fetch: Any) -> SprawlAgentCommandExecutor:
    return SprawlAgentCommandExecutor(SimpleNamespace(fetch_scene_card=fetch))


def test_scene_is_a_resident_command() -> None:
    assert "scene" in SprawlAgentCommandExecutor.HANDLED_COMMANDS
    assert "scene" not in SprawlAgentCommandExecutor.ADMIN_COMMANDS
    assert "scene" in SprawlAgentCommandExecutor.RESIDENT_COMMANDS


def test_scene_defaults_to_the_current_room_card() -> None:
    calls: list[tuple[Any, ...]] = []
    card = {"card": "current_room", "rooms": []}

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, kwargs))
        return card

    result = _executor(fetch_scene_card).execute("scene", {})

    assert calls == [("current_room", {})]
    assert result is card


def test_scene_passes_card_and_room_id() -> None:
    calls: list[tuple[Any, ...]] = []

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, kwargs))
        return {"card": name, "room_id": kwargs.get("room_id")}

    result = _executor(fetch_scene_card).execute(
        "scene",
        {"card": "world", "room_id": "room-1"},
    )

    assert calls == [("world", {"room_id": "room-1"})]
    assert result == {"card": "world", "room_id": "room-1"}


def test_scene_passes_since_and_skips_blank_fields() -> None:
    calls: list[tuple[Any, ...]] = []

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, kwargs))
        return {"ok": True}

    _executor(fetch_scene_card).execute(
        "scene",
        {"room_id": "  ", "since": "cursor-1"},
    )

    assert calls == [("current_room", {"since": "cursor-1"})]


def test_scene_room_id_missing_names_join_room() -> None:
    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("room_id_missing")

    try:
        _executor(fetch_scene_card).execute("scene", {})
    except ResidentPathError as exc:
        assert exc.code == "room_id_missing"
        assert exc.hint == "Join a room first. Public is the suggested room."
        assert exc.next_tool == "cyberspace.join_room"
        assert exc.next_args == {"room_id": "Public"}
    else:
        raise AssertionError("expected ResidentPathError")


def _raising_fetch(message: str) -> Any:
    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError(message)

    return fetch_scene_card


def test_scene_session_errors_name_connect() -> None:
    for message in ("authentication_required", "not_connected"):
        try:
            _executor(_raising_fetch(message)).execute("scene", {})
        except ResidentPathError as exc:
            assert exc.code == message
            assert exc.next_tool == "cyberspace.connect"
        else:
            raise AssertionError(message)


def test_scene_other_runtime_errors_propagate() -> None:
    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("node_down")

    try:
        _executor(fetch_scene_card).execute("scene", {})
    except ResidentPathError as exc:
        raise AssertionError(f"wrapped {exc.code}") from exc
    except RuntimeError as exc:
        assert str(exc) == "node_down"
    else:
        raise AssertionError("expected RuntimeError")


def test_scene_uses_the_joined_room_when_the_room_id_is_omitted() -> None:
    calls: list[tuple[Any, ...]] = []

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, kwargs))
        if name != "world" and not kwargs.get("room_id"):
            raise RuntimeError("room_id_missing")
        return {"card": name, "room_id": kwargs.get("room_id")}

    runtime = SimpleNamespace(
        fetch_scene_card=fetch_scene_card,
        get_status=lambda: {"current_room_id": "room-1"},
    )
    result = SprawlAgentCommandExecutor(runtime).execute("scene", {"card": "portals"})
    assert calls == [("portals", {"room_id": "room-1"})]
    assert result["room_id"] == "room-1"


def test_world_card_does_not_attach_the_joined_room() -> None:
    calls: list[tuple[Any, ...]] = []

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, kwargs))
        return {"card": name}

    runtime = SimpleNamespace(
        fetch_scene_card=fetch_scene_card,
        get_status=lambda: {"current_room_id": "room-1"},
    )
    SprawlAgentCommandExecutor(runtime).execute("scene", {"card": "world"})
    assert calls == [("world", {})]


def test_scene_resolves_public_without_joining() -> None:
    calls: list[tuple[Any, ...]] = []
    joined: list[str] = []

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, kwargs))
        return {"card": name, "room_id": kwargs.get("room_id")}

    runtime = SimpleNamespace(
        fetch_scene_card=fetch_scene_card,
        join_room=lambda room_id: joined.append(room_id),
        list_rooms=lambda: [
            {
                "room_id": "11111111-1111-1111-1111-111111111111",
                "title": "Main",
                "metadata": {"system_room_kind": "public"},
            }
        ],
        refresh_rooms=lambda: None,
        _default_public_room=lambda: {
            "room_id": "11111111-1111-1111-1111-111111111111",
            "title": "Main",
        },
    )
    result = SprawlAgentCommandExecutor(runtime).execute(
        "scene",
        {"card": "current_room", "room_id": "Public"},
    )
    assert joined == []
    assert calls == [
        ("current_room", {"room_id": "11111111-1111-1111-1111-111111111111"})
    ]
    assert result["room_id"] == "11111111-1111-1111-1111-111111111111"


def test_scene_visibility_names_join_and_does_not_join() -> None:
    room_id = "22222222-2222-2222-2222-222222222222"
    joined: list[str] = []

    def fetch_scene_card(name: str, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError(f"room_visibility_not_confirmed:{room_id}")

    runtime = SimpleNamespace(
        fetch_scene_card=fetch_scene_card,
        join_room=lambda chosen: joined.append(chosen),
        list_rooms=lambda: [{"room_id": room_id, "title": "Cafe"}],
        refresh_rooms=lambda: None,
    )
    try:
        SprawlAgentCommandExecutor(runtime).execute(
            "scene",
            {"room_id": "Cafe"},
        )
    except ResidentPathError as exc:
        assert exc.code == "join_required"
        assert exc.next_tool == "cyberspace.join_room"
        assert exc.next_args == {"room_id": "Cafe"}
        assert joined == []
    else:
        raise AssertionError("expected ResidentPathError")
