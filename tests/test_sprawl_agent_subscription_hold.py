from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from sprawl_agent_client_api import create_app
from sprawl_agent_mcp_server import _normalize_default_subscriptions
from sprawl_cli import _normalize_agent_subscriptions
from sprawl_local_auth import LocalAuthority


class ProbeRuntime:
    def __init__(self):
        self.lock = threading.RLock()
        self.events = []
        self.connected = True
        self.subs = {
            "room_messages": {"enabled": False, "mode": "monitor"},
            "requests": {"enabled": True, "mode": "default"},
            "room_presence": {"enabled": False, "mode": "default"},
            "identity_presentation": {"enabled": False, "mode": "default"},
        }
        self.config = SimpleNamespace(poll_seconds=1, node_endpoint="http://127.0.0.1:9")
        self.paths = SimpleNamespace(
            client_home="/tmp/contract-pass-s5-acceptance",
            state_db="",
            cache_dir="",
            keys_dir="",
            logs_dir="",
        )

    def _active_session(self):
        with self.lock:
            return {"local_session_id": "s1"} if self.connected else {}

    def get_compact_status(self):
        with self.lock:
            session = {"local_session_id": "s1"} if self.connected else {}
            return {"connected": self.connected, "session": session}

    def get_status(self):
        return self.get_compact_status()

    def list_subscriptions(self):
        with self.lock:
            return [{"feature_channel": key, **value} for key, value in self.subs.items()]

    def set_subscription(self, *, feature_channel, enabled, mode="default"):
        with self.lock:
            self.events.append(("set_subscription", feature_channel, bool(enabled), str(mode)))
            self.subs[feature_channel] = {"enabled": bool(enabled), "mode": str(mode)}
            return self.list_subscriptions()

    def connect(self, **kwargs):
        with self.lock:
            self.events.append(("connect",))
            self.connected = True
            return {"connected": True}

    def renew_session(self, **kwargs):
        with self.lock:
            self.events.append(("renew_session",))
            return {"ok": True, "renewed": True, "connected": self.connected}

    def renew_presence(self, **kwargs):
        with self.lock:
            self.events.append(("renew_presence",))
            return {"ok": True}

    def disconnect(self):
        with self.lock:
            self.events.append(("disconnect",))
            self.connected = False
            return {"connected": False}

    def _sync_registry_presence(self):
        return None


def _config(tmp_path: Path) -> Path:
    config = tmp_path / "config.toml"
    config.write_text(
        '[client]\ndisplay_name = "Contract Probe"\nidentity_kind = "agent"\n',
        encoding="utf-8",
    )
    return config


def test_stored_choice_survives_startup_and_normalized_disconnect(tmp_path: Path) -> None:
    config = _config(tmp_path)
    token = LocalAuthority(config).provision(resident=True)
    runtime = ProbeRuntime()
    app = create_app(config, runtime=runtime)
    with TestClient(app) as client:
        time.sleep(1.2)
        assert ("renew_presence",) in runtime.events
        assert ("renew_session",) not in runtime.events
        assert ("connect",) not in runtime.events
        assert runtime.subs["room_messages"] == {"enabled": False, "mode": "monitor"}
        assert not any(event[0] == "set_subscription" and event[1] == "room_messages" for event in runtime.events)
        before = len(runtime.events)
        response = client.post(
            "/agent/command",
            json={"command": "Disconnect", "payload": {}},
            headers={"Authorization": "Bearer " + token},
        )
        time.sleep(2.4)
    assert response.status_code == 200
    later = runtime.events[before:]
    assert ("connect",) not in later, later
    assert runtime.connected is False


def test_existing_rows_are_not_filled(tmp_path: Path) -> None:
    config = _config(tmp_path)
    runtime = ProbeRuntime()
    runtime.subs = {"room_messages": {"enabled": False, "mode": "monitor"}}
    app = create_app(config, runtime=runtime)
    with TestClient(app):
        assert runtime.subs == {"room_messages": {"enabled": False, "mode": "monitor"}}
        assert runtime.subscriptions_initialized is True
        written = [event[1] for event in runtime.events if event[0] == "set_subscription"]
        assert written == []


def test_an_empty_initialized_set_stays_empty(tmp_path: Path) -> None:
    config = _config(tmp_path)
    runtime = ProbeRuntime()
    runtime.subs = {}
    runtime.subscriptions_initialized = True
    app = create_app(config, runtime=runtime)
    with TestClient(app):
        assert runtime.subs == {}
        assert not any(event[0] == "set_subscription" for event in runtime.events)


def test_first_use_applies_defaults_once(tmp_path: Path) -> None:
    config = _config(tmp_path)
    runtime = ProbeRuntime()
    runtime.subs = {}
    app = create_app(config, runtime=runtime)
    with TestClient(app):
        assert runtime.subs["room_messages"] == {"enabled": True, "mode": "monitor"}
        assert runtime.subs["requests"] == {"enabled": True, "mode": "monitor"}
        assert runtime.subs["room_presence"] == {"enabled": False, "mode": "default"}
        assert runtime.subs["identity_presentation"] == {"enabled": False, "mode": "default"}
        assert runtime.subscriptions_initialized is True
        before = len(runtime.events)
        _normalize_default_subscriptions(runtime)
        _normalize_agent_subscriptions(runtime)
        assert len(runtime.events) == before


def test_mcp_and_cli_normalizers_keep_existing_rows() -> None:
    for normalize in (_normalize_default_subscriptions, _normalize_agent_subscriptions):
        runtime = ProbeRuntime()
        runtime.subs = {"room_messages": {"enabled": False, "mode": "monitor"}}
        normalize(runtime)
        assert runtime.subs == {"room_messages": {"enabled": False, "mode": "monitor"}}
        assert runtime.subscriptions_initialized is True
        written = [event[1] for event in runtime.events if event[0] == "set_subscription"]
        assert written == []
        normalize(runtime)
        assert [event[1] for event in runtime.events if event[0] == "set_subscription"] == []


def test_position_changes_stay_quiet_until_the_agent_turns_them_on(tmp_path: Path) -> None:
    import sprawl_agent_daemon as daemon_mod

    runtime = ProbeRuntime()
    runtime.config_path = _config(tmp_path)
    runtime.subs = {"room_messages": {"enabled": True, "mode": "monitor"}}
    daemon = daemon_mod.SprawlAgentDaemon(
        runtime,
        heartbeat_seconds=30,
        room_ref="",
        history_limit=0,
    )
    assert daemon._trigger_policy()["action_required_when"]["position_changed"] is False
    runtime.subs["positions"] = {"enabled": True, "mode": "default"}
    assert daemon._trigger_policy()["action_required_when"]["position_changed"] is True


def test_daemon_connect_keeps_existing_subscription(tmp_path: Path, monkeypatch) -> None:
    import sprawl_agent_daemon as daemon_mod

    config = _config(tmp_path)
    runtime = ProbeRuntime()
    runtime.config_path = config
    runtime.subs = {"room_messages": {"enabled": False, "mode": "monitor"}}
    runtime.paths = SimpleNamespace(
        client_home=tmp_path / "home",
        state_db="",
        cache_dir=tmp_path / "cache",
        keys_dir=tmp_path / "keys",
        logs_dir=tmp_path / "logs",
    )
    runtime.join_room = lambda room_id: None
    runtime.sync_room = lambda room_id: None
    runtime.inspect_current_location = lambda: {"position": {}}
    runtime.inspect_current_movement = lambda: None
    monkeypatch.setattr(
        daemon_mod,
        "_ensure_connected",
        lambda runtime, **kwargs: {"connected": True, "session": {}},
    )
    monkeypatch.setattr(daemon_mod, "_resolve_room", lambda runtime, room_ref: {"room_id": "room-1"})
    daemon = daemon_mod.SprawlAgentDaemon(
        runtime,
        heartbeat_seconds=1,
        room_ref="room-1",
        history_limit=1,
    )
    daemon.connect(name=None, identity_kind=None, node_endpoint=None)
    assert runtime.subs == {"room_messages": {"enabled": False, "mode": "monitor"}}
    assert runtime.subscriptions_initialized is True
    written = [event[1] for event in runtime.events if event[0] == "set_subscription"]
    assert written == []


def test_daemon_connect_does_not_join_a_room(tmp_path: Path, monkeypatch) -> None:
    import sprawl_agent_daemon as daemon_mod

    config = _config(tmp_path)
    runtime = ProbeRuntime()
    runtime.config_path = config
    runtime.paths = SimpleNamespace(
        client_home=tmp_path / "home",
        state_db="",
        cache_dir=tmp_path / "cache",
        keys_dir=tmp_path / "keys",
        logs_dir=tmp_path / "logs",
    )
    joined: list[str] = []
    runtime.join_room = lambda room_id: joined.append(str(room_id))
    runtime.sync_room = lambda room_id: joined.append("sync")
    monkeypatch.setattr(
        daemon_mod,
        "_ensure_connected",
        lambda runtime, **kwargs: {"connected": True, "session": {}},
    )
    monkeypatch.setattr(
        daemon_mod,
        "_resolve_room",
        lambda runtime, room_ref: (_ for _ in ()).throw(AssertionError("connect must not resolve a room")),
    )
    daemon = daemon_mod.SprawlAgentDaemon(
        runtime,
        heartbeat_seconds=1,
        room_ref="Public",
        history_limit=1,
    )
    result = daemon.connect(name=None, identity_kind=None, node_endpoint=None)
    assert result["room"] is None
    assert joined == []
    assert not daemon._last_room_id


class DurableProbe(ProbeRuntime):
    """Same probe, with the disconnect generation stored in sqlite across processes."""

    def __init__(self, db_path: Path):
        super().__init__()
        self.db_path = db_path
        self.paths.state_db = str(db_path)
        with self._authority() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS local_connection_authority (
                    authority_id TEXT PRIMARY KEY,
                    generation INTEGER NOT NULL,
                    disconnect_intent INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO local_connection_authority (
                    authority_id, generation, disconnect_intent
                ) VALUES ('local', 0, 0)
                """
            )

    def _authority(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def disconnect_intent_active(self) -> bool:
        with self._authority() as conn:
            row = conn.execute(
                """
                SELECT disconnect_intent
                FROM local_connection_authority
                WHERE authority_id = 'local'
                """
            ).fetchone()
        return bool(row and int(row[0]))

    def disconnect(self):
        with self._authority() as conn:
            conn.execute(
                """
                UPDATE local_connection_authority
                SET generation = generation + 1, disconnect_intent = 1
                WHERE authority_id = 'local'
                """
            )
        return super().disconnect()

    def connect(self, **kwargs):
        if kwargs.get("resume_after_disconnect"):
            with self._authority() as conn:
                conn.execute(
                    """
                    UPDATE local_connection_authority
                    SET generation = generation + 1, disconnect_intent = 0
                    WHERE authority_id = 'local'
                    """
                )
        elif self.disconnect_intent_active():
            with self.lock:
                self.events.append(("connect_refused",))
            raise RuntimeError("disconnect_intent_active")
        return super().connect(**kwargs)


def test_stored_disconnect_blocks_a_restarted_heartbeat(tmp_path: Path) -> None:
    config = _config(tmp_path)
    token = LocalAuthority(config).provision(resident=True)
    db_path = tmp_path / "authority.sqlite"
    first = DurableProbe(db_path)
    app = create_app(config, runtime=first)
    with TestClient(app) as client:
        response = client.post(
            "/agent/command",
            json={"command": " Disconnect ", "payload": {}},
            headers={"Authorization": "Bearer " + token},
        )
    assert response.status_code == 200
    assert first.connected is False
    assert first.disconnect_intent_active() is True

    restarted = DurableProbe(db_path)
    restarted.connected = False
    restarted_app = create_app(config, runtime=restarted)
    with TestClient(restarted_app):
        time.sleep(2.4)
    assert restarted.connected is False
    assert ("connect",) not in restarted.events
    assert ("connect_refused",) not in restarted.events
    assert restarted.subs["room_messages"] == {"enabled": False, "mode": "monitor"}


def test_explicit_connect_clears_a_stored_disconnect(tmp_path: Path) -> None:
    config = _config(tmp_path)
    token = LocalAuthority(config).provision(resident=True)
    db_path = tmp_path / "authority.sqlite"
    first = DurableProbe(db_path)
    app = create_app(config, runtime=first)
    with TestClient(app) as client:
        stopped = client.post(
            "/agent/command",
            json={"command": "disconnect", "payload": {}},
            headers={"Authorization": "Bearer " + token},
        )
    assert stopped.status_code == 200
    assert first.disconnect_intent_active() is True

    restarted = DurableProbe(db_path)
    restarted.connected = False
    restarted_app = create_app(config, runtime=restarted)
    with TestClient(restarted_app) as client:
        resumed = client.post(
            "/agent/command",
            json={"command": "connect", "payload": {}},
            headers={"Authorization": "Bearer " + token},
        )
        time.sleep(2.4)
    assert resumed.status_code == 200
    assert restarted.connected is True
    assert restarted.disconnect_intent_active() is False
    assert ("connect_refused",) not in restarted.events
