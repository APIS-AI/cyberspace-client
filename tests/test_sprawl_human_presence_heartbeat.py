from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from sprawl_cli import SprawlCliShell, _renew_open_presence
from sprawl_light_client_api import create_app


class ProbeRuntime:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.events: list[str] = []
        self.last_heartbeat_seconds = None
        self.connected = False
        self.disconnect_intent = False
        self.closed = False
        self.config_path = None
        self.config = SimpleNamespace(node_endpoint="http://127.0.0.1:9")
        self.paths = SimpleNamespace(
            client_home=Path("."),
            state_db=Path("state.sqlite"),
            cache_dir=Path("cache"),
            keys_dir=Path("keys"),
            logs_dir=Path("logs"),
        )

    def _local_active_session(self):
        with self.lock:
            if not self.connected:
                return None
            return {"local_session_id": "local-1", "login_id": "login-1", "session_token": "token-1"}

    def disconnect_intent_active(self) -> bool:
        with self.lock:
            return self.disconnect_intent

    def renew_presence(self, *, heartbeat_seconds=None):
        with self.lock:
            self.last_heartbeat_seconds = heartbeat_seconds
            self.events.append("renew_presence")
            return {"ok": True, "login_id": "login-1"}

    def renew_session(self, **_kwargs):
        with self.lock:
            self.events.append("renew_session")
            return {"ok": True}

    def connect(self, **_kwargs):
        with self.lock:
            self.events.append("connect")
            self.connected = True
            return {"connected": True}

    def _sync_registry_presence(self):
        with self.lock:
            self.events.append("sync_registry_presence")

    def close(self) -> None:
        self.closed = True

    def get_status(self):
        return {"connected": self.connected, "session": None}


def _config(tmp_path: Path) -> Path:
    config = tmp_path / "config.toml"
    config.write_text("[client]\ndisplay_name = \"Human Probe\"\n", encoding="utf-8")
    return config


def _wait_for(events: list[str], name: str, runtime: ProbeRuntime) -> None:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        with runtime.lock:
            if name in events:
                return
        time.sleep(0.05)
    raise AssertionError(name)


def test_connected_human_runtime_renews_the_same_login(tmp_path: Path) -> None:
    runtime = ProbeRuntime()
    runtime.connected = True
    app = create_app(_config(tmp_path), runtime=runtime)
    with TestClient(app):
        _wait_for(runtime.events, "renew_presence", runtime)
        with runtime.lock:
            assert runtime.events[:2] == ["renew_presence", "sync_registry_presence"]
            assert runtime.last_heartbeat_seconds is None
            assert "renew_session" not in runtime.events
            assert "connect" not in runtime.events
    assert runtime.closed is True


def test_idle_human_runtime_does_not_open_a_login(tmp_path: Path) -> None:
    runtime = ProbeRuntime()
    app = create_app(_config(tmp_path), runtime=runtime)
    with TestClient(app):
        time.sleep(0.4)
        with runtime.lock:
            assert runtime.events == []
    assert runtime.closed is True


def test_disconnect_intent_stops_the_human_heartbeat(tmp_path: Path) -> None:
    runtime = ProbeRuntime()
    runtime.connected = True
    runtime.disconnect_intent = True
    app = create_app(_config(tmp_path), runtime=runtime)
    with TestClient(app):
        time.sleep(0.4)
        with runtime.lock:
            assert "renew_presence" not in runtime.events
            assert "connect" not in runtime.events


def test_human_shutdown_stops_the_heartbeat(tmp_path: Path) -> None:
    runtime = ProbeRuntime()
    runtime.connected = True
    app = create_app(_config(tmp_path), runtime=runtime)
    with TestClient(app):
        thread = app.state.presence_heartbeat
        assert thread.is_alive()
        assert thread.name == "human-presence-heartbeat"
    assert runtime.closed is True
    assert thread.is_alive() is False


def test_cli_renew_keeps_an_open_login() -> None:
    runtime = ProbeRuntime()
    runtime.connected = True
    assert _renew_open_presence(runtime) is True
    assert runtime.events == ["renew_presence", "sync_registry_presence"]


def test_cli_renew_skips_a_disconnect_and_an_idle_runtime() -> None:
    disconnected = ProbeRuntime()
    disconnected.connected = True
    disconnected.disconnect_intent = True
    assert _renew_open_presence(disconnected) is False
    idle = ProbeRuntime()
    assert _renew_open_presence(idle) is False
    assert disconnected.events == []
    assert idle.events == []


def test_cli_presence_thread_stops_on_exit() -> None:
    runtime = ProbeRuntime()
    runtime.connected = True
    shell = object.__new__(SprawlCliShell)
    shell.runtime = runtime
    shell.presence_renew_seconds = 0.05
    shell._presence_stop = threading.Event()
    shell._presence_thread = None
    shell._start_presence_renew()
    thread = shell._presence_thread
    assert thread is not None
    _wait_for(runtime.events, "renew_presence", runtime)
    assert runtime.last_heartbeat_seconds is None
    runtime.disconnect_intent = True
    shell._stop_presence_renew()
    assert thread.is_alive() is False
    assert "renew_session" not in runtime.events
    assert "connect" not in runtime.events
