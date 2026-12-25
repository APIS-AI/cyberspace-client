from __future__ import annotations

import json
from pathlib import Path

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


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
        "permission_requirements": ["status.set", "status.read"],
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
        for permission_id in ("status.set", "status.read"):
            conn.execute(
                """
                INSERT INTO plugin_permission_grants (plugin_id, permission_id, state, updated_at)
                VALUES (?, ?, 'granted', ?)
                """,
                (PLUGIN_ID, permission_id, now),
            )
        conn.commit()


def _set_grant(runtime: SprawlLightClientRuntime, permission_id: str, state: str) -> None:
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            UPDATE plugin_permission_grants
            SET state = ?
            WHERE plugin_id = ? AND permission_id = ?
            """,
            (state, PLUGIN_ID, permission_id),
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


def test_a_plugin_sets_and_reads_the_signed_in_line(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, dict]] = []

    def fake_set(*, text: str) -> dict:
        calls.append(("set", {"text": text}))
        return {"text": text, "enabled": True, "holds_sol": False}

    def fake_present() -> dict:
        calls.append(("read", {}))
        return {
            "items": [
                {"participant_id": "friend-1", "text": "Ready", "updated_at": "now", "parcel_id": "secret"},
                {"participant_id": "quiet-1", "text": ""},
                "not-a-record",
            ]
        }

    monkeypatch.setattr(runtime, "set_status_line", fake_set)
    monkeypatch.setattr(runtime, "present_status", fake_present)
    saved = runtime._execute_plugin_host_action(
        plugin_id=PLUGIN_ID,
        action_id="status.set",
        action_params={"text": "working..."},
    )
    assert saved["text"] == "working..."
    assert calls == [("set", {"text": "working..."})]
    with pytest.raises(RuntimeError, match="identity_mismatch:participant_id"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="status.set",
            action_params={"text": "nope", "participant_id": "someone-else"},
        )
    assert calls == [("set", {"text": "working..."})]
    listed = runtime._execute_plugin_host_action(
        plugin_id=PLUGIN_ID,
        action_id="status.read",
        action_params={},
    )
    assert listed == {"items": [{"participant_id": "friend-1", "text": "Ready"}]}
    assert "updated_at" not in listed["items"][0]
    assert "parcel_id" not in listed["items"][0]

    _set_grant(runtime, "status.set", "revoked")
    with pytest.raises(RuntimeError, match="permission_denied:status.set"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="status.set",
            action_params={"text": "nope"},
        )
    assert calls == [("set", {"text": "working..."}), ("read", {})]

    _set_grant(runtime, "status.read", "revoked")
    with pytest.raises(RuntimeError, match="permission_denied:status.read"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="status.read",
            action_params={},
        )
    assert len(calls) == 2

    _set_grant(runtime, "status.set", "granted")
    with pytest.raises(RuntimeError, match="status_text_required"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="status.set",
            action_params={},
        )
    with pytest.raises(RuntimeError, match="schema_rejected"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="status.set",
            action_params={"text": "Ready", "mood": "happy"},
        )
    assert len(calls) == 2
