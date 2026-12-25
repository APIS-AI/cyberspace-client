from __future__ import annotations

from types import SimpleNamespace

import pytest

from sprawl_agent_client_api import _local_runtime_status
from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor

BOUND = "http://127.0.0.1:9101"
OTHER = "http://127.0.0.1:9201"


def _executor(**runtime_attrs: object) -> SprawlAgentCommandExecutor:
    runtime = SimpleNamespace(
        config=SimpleNamespace(node_endpoint=BOUND),
        list_rooms=lambda: [{"room_id": "r1", "title": "Public"}],
        refresh_rooms=lambda: [],
        **runtime_attrs,
    )
    return SprawlAgentCommandExecutor(runtime)


def test_a_foreign_node_endpoint_is_rejected_instead_of_ignored() -> None:
    with pytest.raises(ResidentPathError) as caught:
        _executor().execute("rooms_overview", {"node_endpoint": OTHER})
    error = caught.value
    assert error.code == "node_endpoint_not_accepted"
    assert error.next_tool == "cyberspace.teleport"
    assert error.detail == {
        "requested_node_endpoint": OTHER,
        "bound_node_endpoint": BOUND,
    }


def test_the_bound_node_endpoint_is_accepted() -> None:
    result = _executor().execute("rooms_overview", {"node_endpoint": BOUND + "/"})
    assert result == {"items": [{"room_id": "r1", "title": "Public"}]}


def test_connect_may_still_name_a_node() -> None:
    seen: dict[str, object] = {}

    def connect(**kwargs: object) -> dict[str, object]:
        seen.update(kwargs)
        return {"ok": True}

    _executor(connect=connect).execute("connect", {"node_endpoint": OTHER})
    assert seen["node_endpoint"] == OTHER


def test_health_reports_the_bound_node_not_the_config() -> None:
    runtime = SimpleNamespace(
        config=SimpleNamespace(node_endpoint="http://127.0.0.1:9001"),
        config_path="/home/probe/config.toml",
        paths=SimpleNamespace(
            client_home="/home/probe",
            state_db="/home/probe/state.sqlite",
            cache_dir="/home/probe/cache",
            keys_dir="/home/probe/keys",
            logs_dir="/home/probe/logs",
        ),
        _local_active_session=lambda: {
            "node_url": OTHER,
            "identity_id": "id-1",
            "session_token": "token-1",
        },
    )
    status = _local_runtime_status(runtime)
    assert status["node_endpoint"] == OTHER
    assert status["session"]["session_token"] == "[redacted]"
    assert "token-1" not in str(status)


def test_health_falls_back_to_the_config_without_a_session() -> None:
    runtime = SimpleNamespace(
        config=SimpleNamespace(node_endpoint=BOUND),
        config_path="/home/probe/config.toml",
        paths=SimpleNamespace(
            client_home="/home/probe",
            state_db="/home/probe/state.sqlite",
            cache_dir="/home/probe/cache",
            keys_dir="/home/probe/keys",
            logs_dir="/home/probe/logs",
        ),
        _local_active_session=lambda: None,
    )
    assert _local_runtime_status(runtime)["node_endpoint"] == BOUND
