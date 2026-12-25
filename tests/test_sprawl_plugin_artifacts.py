from __future__ import annotations

import json
from pathlib import Path

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime, plugin_action_catalog


PLUGIN_ID = "renderer"


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Renderer Probe"',
                'identity_kind = "agent"',
                "",
                "[node]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[registry]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[storage]",
                'client_home = "."',
                'state_db = "state/client.sqlite"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return SprawlLightClientRuntime.from_config(config_path)


def _manifest() -> dict:
    return {
        "plugin_id": PLUGIN_ID,
        "version": "1",
        "permission_requirements": ["datapipes.artifacts.read"],
        "runtime_contract": {
            "sandbox_required": True,
            "filesystem_access": "plugin_only",
            "interop_mode": "engine_pipes_only",
            "host_api_access": "declared_only",
            "storage": {"scope": "plugin", "kind": "none"},
            "execution": {
                "mode": "subprocess_json_pipe",
                "host_api_transport": "stdio_json",
                "network_access": "none",
                "filesystem_write_scope": "plugin_data",
                "runtime": "python",
                "entrypoint": "main.py",
                "timeout_seconds": 15,
            },
        },
    }


def _install(runtime: SprawlLightClientRuntime) -> None:
    now = "2026-10-22T00:00:00Z"
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO plugin_status (plugin_id, source, status, required, manifest_json, updated_at)
            VALUES (?, 'test', 'enabled', 0, ?, ?)
            """,
            (PLUGIN_ID, json.dumps(_manifest()), now),
        )
        conn.execute(
            """
            INSERT INTO plugin_permission_grants (plugin_id, permission_id, state, updated_at)
            VALUES (?, 'datapipes.artifacts.read', 'granted', ?)
            """,
            (PLUGIN_ID, now),
        )
        conn.commit()


def _set_grant(runtime: SprawlLightClientRuntime, state: str) -> None:
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            UPDATE plugin_permission_grants
            SET state = ?
            WHERE plugin_id = ? AND permission_id = 'datapipes.artifacts.read'
            """,
            (state, PLUGIN_ID),
        )
        conn.commit()


@pytest.fixture
def runtime(tmp_path: Path):
    client = _runtime(tmp_path)
    _install(client)
    try:
        yield client
    finally:
        client.close()


def test_artifacts_list_is_a_session_action_and_is_not_delegable() -> None:
    by_id = {item["action_id"]: item for item in plugin_action_catalog()}
    listed = by_id["artifacts.list"]
    assert listed["permission_id"] == "datapipes.artifacts.read"
    assert listed["scope"] == "session"
    assert listed["delegable"] is False
    assert listed["fields"] == [{"name": "parcel_id", "types": ["string"]}]
    assert "scope_mismatch" in listed["errors"]
    assert "permission_denied" in listed["errors"]


def test_a_renderer_lists_rezzed_artifacts_without_a_path(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, dict]] = []

    def fake(action_id, *, payload=None, session=None):
        calls.append((action_id, dict(payload or {})))
        return {
            "items": [
                {
                    "artifact_id": "art-1",
                    "parcel_id": "club",
                    "artifact_kind": "document",
                    "title": "DJ Schedule",
                    "copyable": True,
                    "created_by_identity_id": "owner",
                    "content_hash": "hash-1",
                    "path": "secrets/schedule.md",
                    "metadata": {"secret": True},
                    "location": {"x": 30.0, "y": 30.0, "z": 1.0},
                    "rotation": {"x": 0.0, "y": 0.0, "z": 90.0},
                },
                "not-a-record",
            ]
        }

    monkeypatch.setattr(runtime, "_invoke_node_action", fake)
    listed = runtime._execute_plugin_host_action(
        plugin_id=PLUGIN_ID,
        action_id="artifacts.list",
        action_params={"parcel_id": "club"},
    )
    assert calls == [("parcel.artifacts", {"parcel_id": "club"})]
    assert listed["items"] == [
        {
            "artifact_id": "art-1",
            "parcel_id": "club",
            "artifact_kind": "document",
            "title": "DJ Schedule",
            "copyable": True,
            "created_by_identity_id": "owner",
            "content_hash": "hash-1",
            "location": {"x": 30.0, "y": 30.0, "z": 1.0},
            "rotation": {"x": 0.0, "y": 0.0, "z": 90.0},
        }
    ]
    assert "path" not in listed["items"][0]
    assert "metadata" not in listed["items"][0]

    _set_grant(runtime, "revoked")
    with pytest.raises(RuntimeError, match="permission_denied:datapipes.artifacts.read"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="artifacts.list",
            action_params={"parcel_id": "club"},
        )
    assert len(calls) == 1

    _set_grant(runtime, "granted")
    for params in ({}, {"parcel_id": ""}, {"parcel_id": "   "}):
        with pytest.raises(RuntimeError, match="scope_mismatch:parcel_id"):
            runtime._execute_plugin_host_action(
                plugin_id=PLUGIN_ID,
                action_id="artifacts.list",
                action_params=params,
            )
    assert len(calls) == 1


def test_sound_publish_asks_without_a_grant(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple] = []

    def fake_publish(*, source: str, mode: str = "say", x=None, y=None, z=None):
        seen.append((source, mode, x, y, z))
        return {"listeners": ["owner-1"], "stored": False}

    monkeypatch.setattr(runtime, "publish_sound", fake_publish)
    _set_grant(runtime, "revoked")
    result = runtime._execute_plugin_host_action(
        plugin_id=PLUGIN_ID,
        action_id="sound.publish",
        action_params={"source": "plugin", "mode": "shout", "x": 1, "y": 2, "z": 3},
    )
    assert seen == [("plugin", "shout", 1.0, 2.0, 3.0)]
    assert result["listeners"] == ["owner-1"]
    assert result["stored"] is False

    with pytest.raises(RuntimeError, match="schema_rejected"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="sound.publish",
            action_params={"source": "plugin", "mode": "shout", "x": True, "y": 2, "z": 3},
        )
    with pytest.raises(RuntimeError, match="position_invalid"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="sound.publish",
            action_params={"source": "plugin", "mode": "shout", "x": 1},
        )
    assert len(seen) == 1
