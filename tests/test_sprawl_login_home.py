from __future__ import annotations

from pathlib import Path

import pytest
from unittest.mock import Mock

from dataclasses import replace

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
from sprawl_light_client_runtime import SprawlLightClientRuntime
from test_sprawl_disconnect_intent import _runtime, _stub_login


def _calls() -> dict[str, list]:
    found: dict[str, list] = {"join": [], "position": []}

    def join_room(room_id: str) -> None:
        found["join"].append(room_id)

    def set_position(**kwargs) -> None:
        found["position"].append(kwargs)

    return found | {"join_room": join_room, "set_position": set_position}


def _arm(runtime: SprawlLightClientRuntime, calls: dict[str, list]) -> None:
    runtime.join_room = calls["join_room"]  # type: ignore[method-assign]
    runtime.set_current_participant_position = calls["set_position"]  # type: ignore[method-assign]
    runtime._require_session = lambda: {  # type: ignore[method-assign]
        "seen_node_id": "node-9",
        "identity_id": "id-1",
        "participant_id": "participant-1",
        "login_id": "login-1",
        "session_token": "tok",
    }


def test_connect_with_no_home_does_not_join(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    calls = _calls()
    _arm(runtime, calls)

    status = runtime.connect()

    assert calls["join"] == []
    assert calls["position"] == []
    assert "home_landing" not in status
    assert "home_landing_error" not in status
    assert status == runtime.get_status()


def test_connect_with_a_saved_place_lands_there(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    calls = _calls()
    _arm(runtime, calls)
    runtime._write_login_home(
        node_endpoint="http://127.0.0.1:9",
        node_id="node-9",
        room_id="room-1",
        x=1.0,
        y=2.0,
        z=3.0,
        keep_place=False,
    )

    status = runtime.connect()

    assert calls["join"] == ["room-1"]
    assert calls["position"] == [{"room_id": "room-1", "x": 1.0, "y": 2.0, "z": 3.0}]
    assert status["home_landing"] == {"room_id": "room-1", "x": 1.0, "y": 2.0, "z": 3.0}
    assert "home_landing_error" not in status


def test_an_explicit_other_node_does_not_land(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    calls = _calls()
    _arm(runtime, calls)
    runtime._write_login_home(
        node_endpoint="http://127.0.0.1:9",
        node_id="node-9",
        room_id="room-1",
        x=1.0,
        y=2.0,
        z=3.0,
        keep_place=False,
    )

    status = runtime.connect(node_endpoint="http://127.0.0.1:10")

    assert calls["join"] == []
    assert calls["position"] == []
    assert "home_landing" not in status
    assert "home_landing_error" not in status
    assert runtime.config.node_endpoint == "http://127.0.0.1:10"


def test_a_different_node_id_does_not_land(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    calls = _calls()
    _arm(runtime, calls)
    runtime._require_session = lambda: {"seen_node_id": "node-other"}  # type: ignore[method-assign]
    runtime._write_login_home(
        node_endpoint="http://127.0.0.1:9",
        node_id="node-9",
        room_id="room-1",
        x=1.0,
        y=2.0,
        z=3.0,
        keep_place=False,
    )

    status = runtime.connect()

    assert calls["join"] == []
    assert "home_landing" not in status
    assert "home_landing_error" not in status


def test_a_failed_join_does_not_fail_connect(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    calls = _calls()
    _arm(runtime, calls)

    def join_room(room_id: str) -> None:
        raise RuntimeError("room_closed")

    runtime.join_room = join_room  # type: ignore[method-assign]
    runtime._write_login_home(
        node_endpoint="http://127.0.0.1:9",
        node_id="node-9",
        room_id="room-1",
        x=1.0,
        y=2.0,
        z=3.0,
        keep_place=False,
    )

    status = runtime.connect()

    assert status["home_landing_error"] == "room_closed"
    assert "home_landing" not in status
    assert calls["position"] == []
    assert status["connected"] is True


def test_login_home_round_trip_keeps_or_clears_the_place(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    runtime._require_session = lambda: {"seen_node_id": "node-9"}  # type: ignore[method-assign]
    runtime.inspect_current_location = lambda: {  # type: ignore[method-assign]
        "room_id": "room-7",
        "position": {"x": 4, "y": 5, "z": 6},
    }

    placed = runtime.set_login_place()
    assert placed["node_endpoint"] == "http://127.0.0.1:9"
    assert placed["node_id"] == "node-9"
    assert placed["room_id"] == "room-7"
    assert placed["x"] == 4.0
    assert placed["y"] == 5.0
    assert placed["z"] == 6.0

    runtime.config = replace(runtime.config, node_endpoint="http://127.0.0.1:8")
    runtime._require_session = lambda: {"seen_node_id": "node-8"}  # type: ignore[method-assign]
    kept = runtime.set_login_node(keep_place=True)
    assert kept["node_endpoint"] == "http://127.0.0.1:8"
    assert kept["node_id"] == "node-8"
    assert kept["room_id"] == "room-7"
    assert kept["x"] == 4.0

    dropped = runtime.set_login_node(keep_place=False)
    assert dropped["node_endpoint"] == "http://127.0.0.1:8"
    assert dropped["room_id"] is None
    assert dropped["x"] is None

    cleared = runtime.clear_login_home()
    assert cleared == {
        "node_endpoint": "",
        "node_id": "",
        "room_id": None,
        "x": None,
        "y": None,
        "z": None,
        "updated_at": None,
    }
    assert runtime.get_login_home() == cleared


def test_executor_routes_login_home_and_rejects_a_foreign_endpoint() -> None:
    runtime = Mock()
    runtime.get_login_home.return_value = {"node_endpoint": "", "room_id": None}
    runtime.set_login_node.return_value = {"node_endpoint": "http://127.0.0.1:9", "room_id": "kept"}
    runtime.set_login_place.return_value = {"room_id": "room-1"}
    runtime.clear_login_home.return_value = {"node_endpoint": ""}
    runtime.set_arrival_here.return_value = {"item": {"node_id": "node-9"}}
    executor = SprawlAgentCommandExecutor(runtime)

    assert executor.execute("get_login_home")["login_home"]["room_id"] is None
    runtime.config.node_endpoint = "http://127.0.0.1:9"
    with pytest.raises(ResidentPathError) as refused:
        executor.execute("set_login_node", {"node_endpoint": "https://other.invalid"})
    assert refused.value.code == "node_endpoint_not_accepted"
    runtime.set_login_node.assert_not_called()
    landed = executor.execute("set_login_node", {"keep_place": "false"})
    runtime.set_login_node.assert_called_once_with(keep_place=False)
    assert landed["login_home"]["node_endpoint"] == runtime.config.node_endpoint
    assert executor.execute("set_login_place")["login_home"]["room_id"] == "room-1"
    assert executor.execute("clear_login_home")["login_home"]["node_endpoint"] == ""
    assert executor.execute("set_arrival_here")["item"]["node_id"] == "node-9"

def test_set_login_place_refuses_a_private_parcel(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    runtime._require_session = lambda: {"seen_node_id": "node-9"}  # type: ignore[method-assign]
    runtime.inspect_current_location = lambda: {  # type: ignore[method-assign]
        "room_id": "room-7",
        "room": {"room_id": "room-7", "privacy_mode": "private"},
        "position": {"x": 4, "y": 5, "z": 6},
    }

    with pytest.raises(RuntimeError, match="parcel_excluded"):
        runtime.set_login_place()

    assert runtime.get_login_home()["room_id"] is None

