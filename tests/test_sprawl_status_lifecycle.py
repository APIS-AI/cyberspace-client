from __future__ import annotations

import sqlite3
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from sprawl_agent_client_api import DEFAULT_AGENT_SUBSCRIPTION_STATE, _local_runtime_status, create_app
from sprawl_agent_daemon import SprawlAgentDaemon
from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_plugin_sandbox import PluginSandboxError, PluginSandboxRunner, PluginSandboxSpec


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Contract Probe"',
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


def _refuse_network(runtime: SprawlLightClientRuntime) -> None:
    def _boom(*_args, **_kwargs):
        raise AssertionError("status touched the network or the mail")

    runtime._active_session = _boom  # type: ignore[method-assign]
    runtime._registry_request = _boom  # type: ignore[method-assign]
    runtime._request = _boom  # type: ignore[method-assign]
    runtime.sync_room = _boom  # type: ignore[method-assign]
    runtime._cleanup_state = _boom  # type: ignore[method-assign]
    runtime._consume_pending_inbox = _boom  # type: ignore[method-assign]
    runtime.refresh_manifest = _boom  # type: ignore[method-assign]
    runtime.refresh_contextgate_capture = _boom  # type: ignore[method-assign]


def test_status_reads_do_not_sync_or_rewrite_the_session(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    stamp = "2026-09-27T12:00:00+00:00"
    with sqlite3.connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO client_sessions (
                local_session_id, node_url, identity_id, login_id, session_token,
                participant_id, display_name, identity_kind, status, connected_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                "local-1",
                "http://127.0.0.1:9",
                "id-1",
                "login-1",
                "token-1",
                "participant-1",
                "Contract Probe",
                "agent",
                stamp,
                stamp,
            ),
        )
        conn.execute(
            """
            INSERT INTO inbox_events (
                event_id, room_id, event_kind, source_id, payload_json, created_at
            ) VALUES ('evt-1', 'room-1', 'room_message', 'msg-1', '{"body":"keep"}', ?)
            """,
            (stamp,),
        )
        conn.commit()
    _refuse_network(runtime)

    compact = runtime.get_compact_status()
    full = runtime.get_status()

    assert compact["connected"] is True
    assert compact["session"]["updated_at"] == stamp
    assert compact["session"]["display_name"] == "Contract Probe"
    assert compact["session"]["session_token"] == "[redacted]"
    assert "token-1" not in str(compact)
    assert "token-1" not in str(full)
    assert runtime._local_active_session()["session_token"] == "token-1"
    local = _local_runtime_status(runtime)
    assert local["session"]["session_token"] == "[redacted]"
    assert "token-1" not in str(local)
    assert "manifest" not in compact
    assert compact["pending_inbox_count"] == 1
    assert full["manifest"] == {"node": {}, "features": [], "plugins": []}
    with sqlite3.connect(runtime.paths.state_db) as conn:
        session = conn.execute(
            "SELECT updated_at, canonical_name_display_cached FROM client_sessions"
        ).fetchone()
        event = conn.execute("SELECT consumed_at, payload_json FROM inbox_events").fetchone()
    assert session == (stamp, None)
    assert event[0] is None
    assert "keep" in event[1]
    runtime.close()


def test_close_lets_a_new_runtime_open_the_same_profile(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    assert runtime.get_compact_status()["ok"] is True
    runtime.close()
    with pytest.raises(RuntimeError, match="runtime_closed"):
        runtime.get_compact_status()
    again = SprawlLightClientRuntime.from_config(runtime.config_path)
    assert again.get_compact_status()["connected"] is False
    again.close()


def test_daemon_shutdown_closes_the_profile(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    runtime.get_compact_status()
    daemon = SprawlAgentDaemon(runtime, heartbeat_seconds=30, room_ref="", history_limit=1)
    daemon.shutdown()
    assert daemon._stop is True
    with pytest.raises(RuntimeError, match="runtime_closed"):
        runtime.get_compact_status()
    again = SprawlLightClientRuntime.from_config(runtime.config_path)
    assert again.get_compact_status()["ok"] is True
    again.close()


class _QuietRuntime:
    def __init__(self) -> None:
        self.closed = False
        self.config = SimpleNamespace(poll_seconds=60)
        self.paths = SimpleNamespace(
            client_home=Path("."),
            state_db=Path("state.sqlite"),
            cache_dir=Path("cache"),
            keys_dir=Path("keys"),
            logs_dir=Path("logs"),
        )

    def close(self) -> None:
        self.closed = True

    def list_subscriptions(self):
        return [
            {"feature_channel": name, "enabled": spec["enabled"], "mode": spec["mode"]}
            for name, spec in DEFAULT_AGENT_SUBSCRIPTION_STATE.items()
        ]

    def _local_active_session(self):
        return None

    def get_status(self):
        return {"connected": False, "session": None, "paths": {}}

    def get_compact_status(self):
        return self.get_status()

    def connect(self, **_kwargs):
        return {"connected": False}

    def disconnect_intent_active(self):
        return False


def test_agent_shutdown_stops_the_heartbeat(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[client]\n", encoding="utf-8")
    runtime = _QuietRuntime()
    app = create_app(config, runtime=runtime)
    with TestClient(app):
        thread = app.state.presence_heartbeat
        assert thread.is_alive()
    assert runtime.closed is True
    assert thread.is_alive() is False


def test_close_cancels_a_running_plugin_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _runtime(tmp_path)
    root = tmp_path / "plugin"
    data = root / "data"
    root.mkdir()
    data.mkdir()
    (root / "main.py").write_text("raise SystemExit(0)\n")
    runner = PluginSandboxRunner(
        PluginSandboxSpec(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=data,
            entrypoint_relative=Path("main.py"),
            timeout_seconds=30,
        )
    )
    monkeypatch.setattr("sprawl_plugin_sandbox.bubblewrap_available", lambda: True)
    monkeypatch.setattr(runner, "_command", lambda: [sys.executable, "-c", "import time; time.sleep(60)"])
    monkeypatch.setattr(runner, "_preexec_fn", lambda: (lambda: None))
    holder: dict[str, BaseException] = {}

    def _run() -> None:
        runtime._begin_plugin_session(runner)
        try:
            runner.run_session(lambda _message: ({}, []))
        except BaseException as exc:  # noqa: BLE001 - captured for the assertion thread
            holder["error"] = exc
        finally:
            runtime._end_plugin_session(runner)

    thread = threading.Thread(target=_run)
    thread.start()
    deadline = time.monotonic() + 2
    while runner._cancel_write is None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert runner._cancel_write is not None
    started = time.monotonic()
    runtime.close()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert time.monotonic() - started < 2
    error = holder["error"]
    assert isinstance(error, PluginSandboxError)
    assert str(error) == "plugin_sandbox_cancelled"
    with pytest.raises(RuntimeError, match="runtime_closed"):
        runtime._begin_plugin_session(runner)
