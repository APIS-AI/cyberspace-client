"""The CLI stream command pulls a stored channel and does not join or keep the cursor."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_cli
from sprawl_agent_command_executor import ResidentPathError
from sprawl_cli import SprawlCliShell


_USAGE = [
    "Usage: stream <room_messages|positions> now",
    "       stream <room_messages|positions> <cursor-json>",
]


class _QuietAuthority:
    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path

    def authorize(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class _FakeExecutor:
    """Records (command, payload) and never joins a room."""

    def __init__(self, _runtime: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, command: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = dict(payload or {})
        self.calls.append((command, body))
        return {"accepted": True, "joined": False}


class _CliRuntime:
    def __init__(self, home: Path) -> None:
        self.paths = type("Paths", (), {"client_home": home})()
        self.config_path = home / "config.toml"
        self.config = type(
            "Config",
            (),
            {"display_name": "Claude APIS", "identity_kind": "agent", "poll_seconds": 5},
        )()
        self.joined: list[str] = []
        self.messages: list[dict[str, Any]] = []
        self.status = {
            "connected": True,
            "current_room_id": "room-1",
            "current_room_title": "Hall",
        }

    def get_compact_status(self) -> dict[str, Any]:
        return dict(self.status)

    def get_status(self) -> dict[str, Any]:
        return dict(self.status)

    def inspect_current_location(self) -> dict[str, Any]:
        return {"room_id": "room-1", "room": {}, "position": {}}

    def inspect_current_movement(self) -> dict[str, Any]:
        return {}

    def sync_room(self, room_id: str) -> None:
        return None

    def join_room(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        self.joined.append("join_room")
        return {}

    def _ensure_joined_default_room(self, *_args: Any, **_kwargs: Any) -> None:
        self.joined.append("_ensure_joined_default_room")


def _shell(runtime: _CliRuntime, monkeypatch: Any) -> tuple[SprawlCliShell, _FakeExecutor]:
    monkeypatch.setattr(sprawl_cli, "LocalAuthority", _QuietAuthority)
    monkeypatch.setattr(sprawl_cli, "client_token", lambda: "test-token")
    monkeypatch.setattr(sprawl_cli, "SprawlAgentCommandExecutor", _FakeExecutor)
    shell = SprawlCliShell(runtime, heartbeat_seconds=0.0)
    executor = shell.executor
    assert isinstance(executor, _FakeExecutor)
    return shell, executor


def _spy_card(shell: SprawlCliShell) -> list[tuple[str, dict[str, Any]]]:
    calls: list[tuple[str, dict[str, Any]]] = []
    returned = {
        "name": "room_messages",
        "joined": False,
        "next_cursor": {"id": "m-1", "scope": "room-1"},
    }

    def fake_card(command: str, **payload: Any) -> dict[str, Any]:
        calls.append((command, dict(payload)))
        return dict(returned)

    shell._card = fake_card  # type: ignore[method-assign]
    return calls


def test_stream_now_calls_the_card_and_does_not_join(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, executor = _shell(runtime, monkeypatch)
    executor.calls.clear()
    calls = _spy_card(shell)

    shell.do_stream("room_messages now")
    shell.do_stream("positions now")

    assert calls == [
        ("stream", {"name": "room_messages", "start_at_now": True}),
        ("stream", {"name": "positions", "start_at_now": True}),
    ]
    assert all("room_id" not in payload and "cursor" not in payload for _command, payload in calls)
    assert executor.calls == []
    assert runtime.joined == []
    assert runtime.messages == []
    assert not hasattr(shell, "_stream_cursors")
    printed = capsys.readouterr().out.splitlines()
    assert printed == [json.dumps({"name": "room_messages", "joined": False, "next_cursor": {"id": "m-1", "scope": "room-1"}}, sort_keys=True)] * 2


def test_stream_cursor_json_is_passed_and_not_stored(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, executor = _shell(runtime, monkeypatch)
    executor.calls.clear()
    calls = _spy_card(shell)
    cursor = {"id": "m-1", "scope": "room-1", "route": "kept-off-the-query"}

    shell.do_stream("room_messages " + shlex.quote(json.dumps(cursor)))

    assert calls == [("stream", {"name": "room_messages", "cursor": cursor})]
    assert "start_at_now" not in calls[0][1]
    assert "room_id" not in calls[0][1]
    assert executor.calls == []
    assert runtime.joined == []
    assert runtime.messages == []
    assert not hasattr(shell, "_stream_cursors")
    assert capsys.readouterr().out.splitlines() == [
        json.dumps(
            {"name": "room_messages", "joined": False, "next_cursor": {"id": "m-1", "scope": "room-1"}},
            sort_keys=True,
        )
    ]


def test_stream_bad_shapes_print_usage_and_do_not_call(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, executor = _shell(runtime, monkeypatch)
    executor.calls.clear()
    calls = _spy_card(shell)

    shell.do_stream("")
    shell.do_stream("room_messages")
    shell.do_stream("room.on_message now")
    shell.do_stream("room_messages now extra")
    shell.do_stream("room_messages not-json")
    shell.do_stream("room_messages []")

    assert calls == []
    assert executor.calls == []
    assert runtime.joined == []
    assert runtime.messages == []
    assert capsys.readouterr().out.splitlines() == _USAGE * 6


def test_an_expired_cursor_prints_the_boundary_and_does_not_store(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, executor = _shell(runtime, monkeypatch)
    executor.calls.clear()

    def fake_card(command: str, **payload: Any) -> dict[str, Any]:
        assert command == "stream"
        assert payload["cursor"]["id"] == "gone"
        raise ResidentPathError(
            "cursor_expired",
            hint="That cursor is gone. Pull again from start_at_now.",
            next_tool="cyberspace.stream",
            next_args={"name": "room_messages", "start_at_now": True},
            detail={
                "resynchronize": "start_at_now",
                "retention_boundary": {"id": "m-1", "scope": "room-1"},
            },
        )

    shell._card = fake_card  # type: ignore[method-assign]
    cursor = {"id": "gone", "scope": "room-1"}
    assert shell.onecmd("stream room_messages " + shlex.quote(json.dumps(cursor))) is False
    printed = json.loads(capsys.readouterr().out)
    assert printed["code"] == "cursor_expired"
    assert printed["next_tool"] == "cyberspace.stream"
    assert printed["next_args"] == {"name": "room_messages", "start_at_now": True}
    assert printed["detail"]["resynchronize"] == "start_at_now"
    assert printed["detail"]["retention_boundary"] == {"id": "m-1", "scope": "room-1"}
    assert executor.calls == []
    assert runtime.joined == []
    assert runtime.messages == []
    assert not hasattr(shell, "_stream_cursors")
