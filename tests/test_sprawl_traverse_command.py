from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor


class _TraverseRuntime:
    def __init__(self, error: BaseException | None = None) -> None:
        self.error = error
        self.traverse_calls: list[str] = []
        self.join_calls: list[Any] = []
        self.move_calls: list[Any] = []
        self.home_calls: list[Any] = []

    def traverse_portal_part(self, *, portal_id: str) -> dict[str, Any]:
        self.traverse_calls.append(portal_id)
        if self.error is not None:
            raise self.error
        return {
            "portal_id": portal_id,
            "destination_room_id": "room-2",
        }

    def join_room(self, *args: Any, **kwargs: Any) -> None:
        self.join_calls.append((args, kwargs))

    def apply_move_intent(self, *args: Any, **kwargs: Any) -> None:
        self.move_calls.append((args, kwargs))

    def go_home(self, *args: Any, **kwargs: Any) -> None:
        self.home_calls.append((args, kwargs))


def _executor(runtime: _TraverseRuntime) -> SprawlAgentCommandExecutor:
    return SprawlAgentCommandExecutor(runtime)


def test_traverse_is_a_resident_command() -> None:
    assert "traverse" in SprawlAgentCommandExecutor.HANDLED_COMMANDS
    assert "traverse" not in SprawlAgentCommandExecutor.ADMIN_COMMANDS
    assert "traverse" in SprawlAgentCommandExecutor.RESIDENT_COMMANDS


def test_traverse_portal_calls_runtime_once_and_returns_its_dict() -> None:
    runtime = _TraverseRuntime()
    result = _executor(runtime).execute("traverse", {"portal_id": " portal-7 "})

    assert runtime.traverse_calls == ["portal-7"]
    assert result == {"portal_id": "portal-7", "destination_room_id": "room-2"}
    assert result["destination_room_id"] == "room-2"
    assert runtime.join_calls == []
    assert runtime.move_calls == []
    assert runtime.home_calls == []


def test_traverse_empty_portal_id_names_traverse_without_calling_runtime() -> None:
    runtime = _TraverseRuntime()
    try:
        _executor(runtime).execute("traverse", {"portal_id": ""})
    except ResidentPathError as exc:
        assert exc.code == "portal_id_missing"
        assert exc.hint == "The portals scene card names the portal part id."
        assert exc.next_tool == "cyberspace.traverse"
    else:
        raise AssertionError("expected ResidentPathError")
    assert runtime.traverse_calls == []
    assert runtime.join_calls == []


def test_traverse_not_connected_names_connect_and_does_not_join() -> None:
    runtime = _TraverseRuntime(error=RuntimeError("not_connected"))
    try:
        _executor(runtime).execute("traverse", {"portal_id": "portal-7"})
    except ResidentPathError as exc:
        assert exc.code == "not_connected"
        assert exc.next_tool == "cyberspace.connect"
    else:
        raise AssertionError("expected ResidentPathError")
    assert runtime.join_calls == []
    assert runtime.move_calls == []
    assert runtime.home_calls == []


def test_traverse_runtime_portal_id_missing_maps_to_resident_path() -> None:
    runtime = _TraverseRuntime(error=RuntimeError("portal_id_missing"))
    try:
        _executor(runtime).execute("traverse", {"portal_id": "portal-7"})
    except ResidentPathError as exc:
        assert exc.code == "portal_id_missing"
        assert exc.hint == "The portals scene card names the portal part id."
        assert exc.next_tool == "cyberspace.traverse"
    else:
        raise AssertionError("expected ResidentPathError")
    assert runtime.join_calls == []
