from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_cli
from sprawl_cli import SprawlCliShell, _launch_shell


class _QuietAuthority:
    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path

    def authorize(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class _CliRuntime:
    """In-memory runtime. Same shape as the resident-menu fake, plus status fields."""

    def __init__(self, home: Path, *, room_id: str | None) -> None:
        self.paths = type("Paths", (), {"client_home": home})()
        self.config_path = home / "config.toml"
        self.config = type(
            "Config",
            (),
            {"display_name": "Claude APIS", "identity_kind": "agent", "poll_seconds": 5},
        )()
        self.keys = 1
        self.joined: list[str] = []
        self.status = {
            "connected": True,
            "current_room_id": room_id,
            "current_room_title": "Hall" if room_id else None,
        }

    def get_compact_status(self) -> dict[str, Any]:
        return dict(self.status)

    def get_status(self) -> dict[str, Any]:
        return dict(self.status)

    def count_local_identity_keys(self) -> int:
        return self.keys

    def get_pending_counts(self, room_id: str | None = None) -> dict[str, int]:
        return {"pending_total": 0, "pending_matching": 0}

    def build_contextgate_envelope(self, **_kwargs: Any) -> dict[str, Any]:
        return {"ctx_version": "0.1", "hud": {"mode": "replace", "fields": {}}, "content": [], "transcript": []}

    def inspect_current_location(self) -> dict[str, Any]:
        room_id = str(self.status.get("current_room_id") or "")
        title = str(self.status.get("current_room_title") or "")
        room = {"title": title} if title else {}
        return {"room_id": room_id, "room": room, "position": {}}

    def inspect_current_movement(self) -> dict[str, Any]:
        return {}

    def list_subscriptions(self) -> list[dict[str, Any]]:
        return []

    def sync_room(self, room_id: str) -> None:
        return None

    def join_room(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        self.joined.append("join_room")
        return {}

    def _ensure_joined_default_room(self, *_args: Any, **_kwargs: Any) -> None:
        self.joined.append("_ensure_joined_default_room")


def _shell(runtime: _CliRuntime, monkeypatch: Any) -> SprawlCliShell:
    monkeypatch.setattr(sprawl_cli, "LocalAuthority", _QuietAuthority)
    monkeypatch.setattr(sprawl_cli, "client_token", lambda: "test-token")
    return SprawlCliShell(runtime, heartbeat_seconds=0.0)


def test_status_without_a_room_prints_logged_in_menu_and_does_not_join(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path, room_id=None)
    shell = _shell(runtime, monkeypatch)
    shell.do_status("")
    out = capsys.readouterr().out
    assert "Connected: True" in out
    assert "phase=logged_in" in out
    assert "cyberspace.join_room" in out
    assert "Public" in out
    assert runtime.joined == []


def test_status_in_a_room_prints_say_and_not_connect(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path, room_id="room-1")
    shell = _shell(runtime, monkeypatch)
    shell.do_status("")
    out = capsys.readouterr().out
    assert "phase=in_room" in out
    assert "cyberspace.say" in out
    assert "cyberspace.logout" in out
    menu_lines = [line for line in out.splitlines() if ". cyberspace." in line]
    assert menu_lines
    assert not any("cyberspace.connect" in line for line in menu_lines)
    assert runtime.joined == []


def test_interactive_startup_prints_menu_and_does_not_join(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path, room_id=None)
    shell = _shell(runtime, monkeypatch)
    shell.cmdloop = lambda intro=None: None  # type: ignore[method-assign]
    _launch_shell(shell, None)
    out = capsys.readouterr().out
    assert "phase=logged_in" in out
    assert "cyberspace.join_room" in out
    assert runtime.joined == []


def test_oneshot_command_does_not_print_the_menu_first(
    tmp_path: Path, capsys: Any, monkeypatch: Any
) -> None:
    runtime = _CliRuntime(tmp_path, room_id=None)
    shell = _shell(runtime, monkeypatch)
    _launch_shell(shell, ["help"])
    out = capsys.readouterr().out
    assert "phase=" not in out
    assert runtime.joined == []
