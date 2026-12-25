from __future__ import annotations

import json
import shlex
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


def _shell(runtime: _CliRuntime, monkeypatch: Any) -> tuple[SprawlCliShell, _FakeExecutor]:
    monkeypatch.setattr(sprawl_cli, "LocalAuthority", _QuietAuthority)
    monkeypatch.setattr(sprawl_cli, "client_token", lambda: "test-token")
    monkeypatch.setattr(sprawl_cli, "SprawlAgentCommandExecutor", _FakeExecutor)
    shell = SprawlCliShell(runtime, heartbeat_seconds=0.0)
    executor = shell.executor
    assert isinstance(executor, _FakeExecutor)
    executor.calls.clear()
    return shell, executor


def _spy_card(shell: SprawlCliShell) -> list[tuple[str, dict[str, Any]]]:
    calls: list[tuple[str, dict[str, Any]]] = []
    returned = {"accepted": True, "joined": False}

    def fake_card(command: str, **payload: Any) -> dict[str, Any]:
        calls.append((command, dict(payload)))
        return dict(returned)

    shell._card = fake_card  # type: ignore[method-assign]
    return calls


def test_rezzed_calls_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_rezzed("club")
    assert calls == [("rezzed", {"parcel_id": "club"})]
    assert executor.calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ]


def test_rezzed_empty_prints_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_rezzed("")
    shell.do_rezzed("club extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: rezzed <parcel_id>",
        "Usage: rezzed <parcel_id>",
    ]


def test_take_and_copy_call_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_take("art-1")
    shell.do_copy("art-1")
    assert calls == [
        ("take", {"artifact_id": "art-1"}),
        ("copy", {"artifact_id": "art-1"}),
    ]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ]


def test_take_and_copy_empty_print_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_take("")
    shell.do_copy("art-1 extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: take <artifact_id>",
        "Usage: copy <artifact_id>",
    ]


def test_place_calls_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_place("club obj-1 30 30 1")
    shell.do_place("club obj-1 30 30 1 0 -90 180")
    assert calls == [
        ("place", {"parcel_id": "club", "object_id": "obj-1", "x": 30.0, "y": 30.0, "z": 1.0}),
        (
            "place",
            {
                "parcel_id": "club",
                "object_id": "obj-1",
                "x": 30.0,
                "y": 30.0,
                "z": 1.0,
                "rotation_x": 0.0,
                "rotation_y": -90.0,
                "rotation_z": 180.0,
            },
        ),
    ]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ]


def test_place_wrong_arity_prints_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_place("club")
    shell.do_place("")
    shell.do_place("club obj-1 nope 30 1")
    assert calls == []
    assert runtime.joined == []
    usage = "Usage: place <parcel_id> <object_id> <x> <y> <z> [rx ry rz]"
    assert capsys.readouterr().out.splitlines() == [usage, usage, usage]


def test_inventory_calls_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_inventory("")
    assert calls == [("inventory", {})]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ]


def test_inventory_extra_args_print_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_inventory("extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == ["Usage: inventory"]


def test_edit_move_and_turn_call_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_edit("art-1 30 30 1")
    shell.do_edit("art-1 30 30 1 10 20 30")
    shell.do_edit("art-1 rotation 0 90 180")
    assert calls == [
        ("edit", {"artifact_id": "art-1", "x": 30.0, "y": 30.0, "z": 1.0}),
        (
            "edit",
            {
                "artifact_id": "art-1",
                "x": 30.0,
                "y": 30.0,
                "z": 1.0,
                "rotation_x": 10.0,
                "rotation_y": 20.0,
                "rotation_z": 30.0,
            },
        ),
        (
            "edit",
            {
                "artifact_id": "art-1",
                "rotation_x": 0.0,
                "rotation_y": 90.0,
                "rotation_z": 180.0,
            },
        ),
    ]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ] * 3


def test_edit_bad_input_prints_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_edit("")
    shell.do_edit("art-1 30")
    shell.do_edit("art-1 rotation 1 2")
    shell.do_edit("art-1 nope 30 1")
    assert calls == []
    assert runtime.joined == []
    usage = [
        "Usage: edit <artifact_id> <x> <y> <z> [rx ry rz]",
        "       edit <artifact_id> rotation <rx> <ry> <rz>",
    ]
    assert capsys.readouterr().out.splitlines() == usage * 4


def test_lock_and_unlock_call_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_lock("art-1")
    shell.do_unlock("art-1")
    assert calls == [
        ("lock", {"artifact_id": "art-1"}),
        ("unlock", {"artifact_id": "art-1"}),
    ]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ] * 2


def test_read_calls_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_read("art-1")
    assert calls == [("read", {"artifact_id": "art-1"})]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ]


def test_read_bad_input_prints_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_read("")
    shell.do_read("art-1 extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: read <artifact_id>",
        "Usage: read <artifact_id>",
    ]


def test_delete_calls_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_delete("art-1")
    assert calls == [("delete", {"artifact_id": "art-1"})]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ]


def test_delete_bad_input_prints_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_delete("")
    shell.do_delete("art-1 extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: delete <artifact_id>",
        "Usage: delete <artifact_id>",
    ]


def test_grant_calls_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_grant("read identity ident-9 art-1")
    shell.do_grant("create group group-1")
    assert calls == [
        (
            "grant",
            {
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
                "artifact_id": "art-1",
            },
        ),
        ("grant", {"action": "create", "subject_kind": "group", "subject_id": "group-1"}),
    ]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ] * 2


def test_grant_bad_input_prints_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_grant("")
    shell.do_grant("read identity")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: grant <action> <identity|group> <subject_id> [artifact_id]",
        "Usage: grant <action> <identity|group> <subject_id> [artifact_id]",
    ]


def test_revoke_and_grants_call_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_revoke("read identity ident-9 art-1")
    shell.do_grants("")
    shell.do_grants("art-1")
    assert calls == [
        (
            "revoke",
            {
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
                "artifact_id": "art-1",
            },
        ),
        ("grants", {}),
        ("grants", {"artifact_id": "art-1"}),
    ]
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        json.dumps({"accepted": True, "joined": False}, sort_keys=True),
    ] * 3


def test_revoke_and_grants_bad_input_print_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_revoke("read")
    shell.do_grants("art-1 extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: revoke <action> <identity|group> <subject_id> [artifact_id]",
        "Usage: grants [artifact_id]",
    ]


def test_lock_and_unlock_bad_input_print_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_lock("")
    shell.do_lock("art-1 extra")
    shell.do_unlock("")
    shell.do_unlock("art-1 extra")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: lock <artifact_id>",
        "Usage: lock <artifact_id>",
        "Usage: unlock <artifact_id>",
        "Usage: unlock <artifact_id>",
    ]


def test_inventory_folder_commands_call_card(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    body = {"text": "hello"}
    shell.do_inventory_skeleton("")
    shell.do_inventory_folder("object")
    shell.do_inventory_folder_create("object notes")
    shell.do_inventory_move("obj-1 object/notes")
    shell.do_inventory_copy_into("obj-1 object")
    shell.do_inventory_types("")
    shell.do_inventory_create("document object")
    shell.do_inventory_edit("item-1 " + shlex.quote(json.dumps(body)))
    shell.do_inventory_read("item-1")
    assert calls == [
        ("inventory_skeleton", {}),
        ("inventory_folder", {"path": "object"}),
        ("inventory_folder_create", {"parent_path": "object", "name": "notes"}),
        ("inventory_move", {"object_id": "obj-1", "folder_path": "object/notes"}),
        ("inventory_copy_into", {"object_id": "obj-1", "folder_path": "object"}),
        ("inventory_types", {}),
        ("inventory_create", {"plugin_id": "document", "folder_path": "object"}),
        ("inventory_edit", {"object_id": "item-1", "body": body}),
        ("inventory_read", {"object_id": "item-1"}),
    ]
    assert "template" not in calls[6][1]
    assert runtime.joined == []
    printed = capsys.readouterr().out.splitlines()
    assert printed == [json.dumps({"accepted": True, "joined": False}, sort_keys=True)] * 9


def test_inventory_folder_commands_print_usage(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    runtime = _CliRuntime(tmp_path)
    shell, _executor = _shell(runtime, monkeypatch)
    calls = _spy_card(shell)
    shell.do_inventory_skeleton("extra")
    shell.do_inventory_folder("")
    shell.do_inventory_folder_create("object")
    shell.do_inventory_move("obj-1")
    shell.do_inventory_copy_into("obj-1 object extra")
    shell.do_inventory_types("extra")
    shell.do_inventory_create("document object " + shlex.quote(json.dumps({"text": "no"})))
    shell.do_inventory_edit("item-1 not-json")
    shell.do_inventory_edit("item-1 " + shlex.quote(json.dumps(["text"])))
    shell.do_inventory_read("")
    assert calls == []
    assert runtime.joined == []
    assert capsys.readouterr().out.splitlines() == [
        "Usage: inventory_skeleton",
        "Usage: inventory_folder <path>",
        "Usage: inventory_folder_create <parent_path> <name>",
        "Usage: inventory_move <object_id> <folder_path>",
        "Usage: inventory_copy_into <object_id> <folder_path>",
        "Usage: inventory_types",
        "Usage: inventory_create <plugin_id> <folder_path>",
        "Usage: inventory_edit <object_id> <body-json>",
        "Usage: inventory_edit <object_id> <body-json>",
        "Usage: inventory_read <object_id>",
    ]
