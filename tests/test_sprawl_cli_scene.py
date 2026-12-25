from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_cli
from sprawl_cli import SprawlCliShell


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
        return {"card": body.get("card"), "joined": False}


class _CliRuntime:
    """In-memory runtime. Same shape as the resident-menu fake, plus join tracking."""

    def __init__(self, home: Path) -> None:
        self.paths = type("Paths", (), {"client_home": home})()
        self.config_path = home / "config.toml"
        self.config = type(
            "Config",
            (),
            {"display_name": "Claude APIS", "identity_kind": "agent", "poll_seconds": 5},
        )()
        self.joined: list[str] = []
        self.status = {
            "connected": True,
            "current_room_id": None,
            "current_room_title": None,
        }

    def get_compact_status(self) -> dict[str, Any]:
        return dict(self.status)

    def get_status(self) -> dict[str, Any]:
        return dict(self.status)

    def inspect_current_location(self) -> dict[str, Any]:
        return {"room_id": "", "room": {}, "position": {}}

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


def test_scene_calls_scene_card_and_does_not_join(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, executor = _shell(runtime, monkeypatch)
    executor.calls.clear()

    shell.do_scene("")
    shell.do_scene("world")

    assert executor.calls == [
        ("scene", {"card": "current_room"}),
        ("scene", {"card": "world"}),
    ]
    assert all(command != "join_room" for command, _payload in executor.calls)
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"card": "current_room", "joined": False}, sort_keys=True),
        json.dumps({"card": "world", "joined": False}, sort_keys=True),
    ]
