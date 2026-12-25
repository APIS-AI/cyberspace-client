from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
from sprawl_light_client_runtime import plugin_action_catalog
from sprawl_local_auth import RESIDENT_COMMANDS as LOCAL_RESIDENT_COMMANDS


NAMES = (
    "audible",
    "chat_policy",
    "set_node_chat_limits",
    "set_parcel_chat_limits",
    "set_parcel_chat_privacy",
    "publish_sound",
)


class _ChatRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.join_calls: list[Any] = []

    def _call(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, payload))
        return {"name": name, **payload, "joined": False}

    def send_room_message(self, *, room_id: str, body: str, chat_mode: str = "say") -> str:
        self._call("say", {"room_id": room_id, "body": body, "chat_mode": chat_mode})
        return "msg-1"

    def page_audible_messages(self, *, limit: int = 50) -> dict[str, Any]:
        return self._call("audible", {"limit": limit})

    def chat_policy(self) -> dict[str, Any]:
        return self._call("chat_policy", {})

    def set_node_chat_limits(self, *, max_chars: int, max_per_minute: int) -> dict[str, Any]:
        return self._call("set_node_chat_limits", {"max_chars": max_chars, "max_per_minute": max_per_minute})

    def set_parcel_chat_limits(
        self,
        *,
        parcel_id: str,
        max_chars: int | None,
        max_per_minute: int | None,
    ) -> dict[str, Any]:
        return self._call(
            "set_parcel_chat_limits",
            {"parcel_id": parcel_id, "max_chars": max_chars, "max_per_minute": max_per_minute},
        )

    def set_parcel_chat_privacy(
        self,
        *,
        parcel_id: str,
        emit_public: bool,
        receive_outside: bool,
    ) -> dict[str, Any]:
        return self._call(
            "set_parcel_chat_privacy",
            {"parcel_id": parcel_id, "emit_public": emit_public, "receive_outside": receive_outside},
        )

    def publish_sound(self, *, source: str, mode: str = "say", **point: float) -> dict[str, Any]:
        return self._call("publish_sound", {"source": source, "mode": mode, **point})

    def join_room(self, *args: Any, **kwargs: Any) -> None:
        self.join_calls.append((args, kwargs))


def test_chat_commands_are_resident() -> None:
    for name in NAMES:
        assert name in SprawlAgentCommandExecutor.HANDLED_COMMANDS
        assert name not in SprawlAgentCommandExecutor.ADMIN_COMMANDS
        assert name in SprawlAgentCommandExecutor.RESIDENT_COMMANDS
        assert name in LOCAL_RESIDENT_COMMANDS


def test_say_forwards_chat_mode_without_joining() -> None:
    runtime = _ChatRuntime()
    executor = SprawlAgentCommandExecutor(runtime)
    result = executor.execute(
        "send_room_message",
        {"room_id": " room-1 ", "body": " hello ", "chat_mode": " Whisper "},
    )
    assert result == {"message_id": "msg-1"}
    assert runtime.calls == [("say", {"room_id": "room-1", "body": " hello ", "chat_mode": "whisper"})]
    assert runtime.join_calls == []
    plain = _ChatRuntime()
    SprawlAgentCommandExecutor(plain).execute("send_room_message", {"room_id": "room-1", "body": "hello"})
    assert plain.calls == [("say", {"room_id": "room-1", "body": "hello", "chat_mode": "say"})]


def test_bad_chat_mode_names_say() -> None:
    runtime = _ChatRuntime()
    try:
        SprawlAgentCommandExecutor(runtime).execute(
            "send_room_message",
            {"room_id": "room-1", "body": "hello", "chat_mode": "yell"},
        )
    except ResidentPathError as exc:
        assert exc.code == "invalid_chat_mode"
        assert exc.next_tool == "cyberspace.say"
    else:
        raise AssertionError("expected ResidentPathError")
    assert runtime.calls == []
    assert runtime.join_calls == []


def test_limits_privacy_and_sound_forward_without_joining() -> None:
    runtime = _ChatRuntime()
    executor = SprawlAgentCommandExecutor(runtime)
    executor.execute("set_node_chat_limits", {"max_chars": "10", "max_per_minute": 30})
    executor.execute(
        "set_parcel_chat_limits",
        {"parcel_id": " parcel-a ", "max_chars": "", "max_per_minute": None},
    )
    executor.execute(
        "set_parcel_chat_privacy",
        {"parcel_id": "parcel-a", "emit_public": False, "receive_outside": True},
    )
    executor.execute("publish_sound", {"source": " Plugin ", "mode": "shout", "x": 1, "y": "2", "z": 3})
    assert runtime.calls == [
        ("set_node_chat_limits", {"max_chars": 10, "max_per_minute": 30}),
        ("set_parcel_chat_limits", {"parcel_id": "parcel-a", "max_chars": None, "max_per_minute": None}),
        ("set_parcel_chat_privacy", {"parcel_id": "parcel-a", "emit_public": False, "receive_outside": True}),
        ("publish_sound", {"source": "plugin", "mode": "shout", "x": 1.0, "y": 2.0, "z": 3.0}),
    ]
    assert runtime.join_calls == []


def test_a_partial_sound_point_is_refused() -> None:
    runtime = _ChatRuntime()
    try:
        SprawlAgentCommandExecutor(runtime).execute("publish_sound", {"source": "voice", "x": 1})
    except ResidentPathError as exc:
        assert exc.code == "position_invalid"
        assert exc.next_tool == "cyberspace.publish_sound"
    else:
        raise AssertionError("expected ResidentPathError")
    assert runtime.calls == []


def test_sound_publish_is_a_session_action_and_is_not_delegable() -> None:
    sound = {item["action_id"]: item for item in plugin_action_catalog()}["sound.publish"]
    assert sound["permission_id"] == "sound.publish"
    assert sound["scope"] == "session"
    assert sound["delegable"] is False
    assert sound["fields"] == [
        {"name": "source", "types": ["string"]},
        {"name": "mode", "types": ["string"]},
        {"name": "x", "types": ["integer"]},
        {"name": "y", "types": ["integer"]},
        {"name": "z", "types": ["integer"]},
    ]
    assert "permission_denied" in sound["errors"]
