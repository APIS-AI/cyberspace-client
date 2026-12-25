from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from sprawl_agent_command_executor import SprawlAgentCommandExecutor
from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_plugin_resident import (
    MAX_RESIDENT_ATTEMPTS,
    MAX_RESIDENT_QUEUE,
    ResidentControl,
    ResidentDenied,
    ResidentEvent,
    ResidentState,
    serve_resident_process,
)
from sprawl_plugin_sandbox import PluginSandboxRunner, bubblewrap_available


PLUGIN_ID = "gate"
NEIGHBOR_ID = "neighbor"
SECRET = "do-not-return-this"


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Resident Probe"',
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


def _manifest(plugin_id: str) -> dict:
    return {
        "plugin_id": plugin_id,
        "version": "1",
        "permission_requirements": ["files.external"],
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


def _install(runtime: SprawlLightClientRuntime, plugin_id: str) -> None:
    now = "2026-09-29T00:00:00Z"
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO plugin_status (plugin_id, source, status, required, manifest_json, updated_at)
            VALUES (?, 'test', 'enabled', 0, ?, ?)
            """,
            (plugin_id, json.dumps(_manifest(plugin_id)), now),
        )
        conn.execute(
            """
            INSERT INTO plugin_permission_grants (plugin_id, permission_id, state, updated_at)
            VALUES (?, 'files.external', 'granted', ?)
            """,
            (plugin_id, now),
        )
        conn.commit()


def _write_plugin(runtime: SprawlLightClientRuntime, plugin_id: str, source: str) -> None:
    root = runtime._plugin_root_dir(plugin_id)
    root.mkdir(parents=True, exist_ok=True)
    (root / "main.py").write_text(source, encoding="utf-8")


@pytest.fixture
def runtime(tmp_path: Path):
    client = _runtime(tmp_path)
    _install(client, PLUGIN_ID)
    _install(client, NEIGHBOR_ID)
    try:
        yield client
    finally:
        client.close()


def _state(**overrides: object) -> ResidentState:
    values: dict = {
        "plugin_id": PLUGIN_ID,
        "lifetime_seconds": 60,
        "signals": ("resident.wake",),
        "room_id": "",
        "now": 0.0,
        "backoff": (0, 0, 0),
    }
    values.update(overrides)
    return ResidentState.start(**values)


def _wake(event_id: str = "event-1") -> ResidentEvent:
    return ResidentEvent(
        event_id=event_id,
        signal="resident.wake",
        scope={},
        body={"note": "wake"},
    )


def _ready(state: ResidentState) -> None:
    state.accept_ready({"status": "ready"})
    state.subscribe("resident.wake", {})


def test_owner_lifetime_and_signal_are_bounded() -> None:
    with pytest.raises(ResidentDenied, match="resident_lifetime_invalid"):
        _state(lifetime_seconds=30)
    with pytest.raises(ResidentDenied, match="resident_signal_rejected"):
        _state(signals=("resident.wake", "resident.wake"))
    with pytest.raises(ResidentDenied, match="resident_scope_rejected"):
        _state(signals=("room.on_join_request",), room_id="")
    state = _state()
    with pytest.raises(ResidentDenied, match="request_rejected"):
        state.accept_ready({"status": "ready", "lifetime_seconds": 99999})


def test_queue_ack_and_crash_replay_the_same_event() -> None:
    state = _state()
    _ready(state)
    for index in range(MAX_RESIDENT_QUEUE):
        state.enqueue(_wake(f"event-{index}"))
    with pytest.raises(ResidentDenied, match="resident_queue_full"):
        state.enqueue(_wake("overflow"))
    first = state.take_pending_delivery()
    assert first is not None and first.event_id == "event-0"
    assert state.note_crash() == 0
    assert state.subscriptions == {}
    assert state.inflight is not None and state.inflight.event_id == "event-0"
    _ready(state)
    second = state.take_pending_delivery()
    assert second is not None and second.event_id == "event-0"
    state.ack("event-0")
    with pytest.raises(ResidentDenied, match="unknown_event"):
        state.ack("event-0")
    assert state.acked_count == 1


def test_three_failed_deliveries_stop() -> None:
    state = _state()
    _ready(state)
    state.enqueue(_wake())
    assert state.take_pending_delivery() is not None
    for _ in range(MAX_RESIDENT_ATTEMPTS - 1):
        assert state.note_crash() == 0
        _ready(state)
        assert state.take_pending_delivery() is not None
    assert state.note_crash() is None
    assert state.phase == "failed"
    assert state.failure == "delivery_failed"
    assert state.inflight is None


def test_join_request_keeps_one_id_and_a_revoked_signal_drops_it() -> None:
    state = _state(signals=("room.on_join_request",), room_id="room-a")
    state.accept_ready({})
    state.subscribe("room.on_join_request", {"room_id": "room-a"})
    first = ResidentEvent(
        event_id="event-a",
        signal="room.on_join_request",
        scope={"room_id": "room-a"},
        body={"join_request_id": "join-1"},
    )
    second = ResidentEvent(
        event_id="event-b",
        signal="room.on_join_request",
        scope={"room_id": "room-a"},
        body={"join_request_id": "join-1"},
    )
    assert state.enqueue(first) == ("event-a", True)
    assert state.enqueue(second) == ("event-a", False)
    assert len(state.queue) == 1
    state.discard_signal("room.on_join_request", reason="permission_denied")
    assert state.queue == []
    assert state.subscriptions == {}
    assert state.phase == "ready"


def test_unready_process_stops_after_three_crashes() -> None:
    state = _state()
    assert state.note_crash() == 0
    assert state.note_crash() == 0
    assert state.note_crash() is None
    assert state.failure == "restart_failed"


def test_ready_timeout_stops_the_process() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        outcome = serve_resident_process(
            proc,
            handler=lambda _message: ({}, []),
            write_message=lambda _message: None,
            terminate=lambda: os.killpg(proc.pid, 9),
            stop_check=lambda: False,
            pull_outbound=lambda: None,
            deadline=time.monotonic() + 5,
            ready_deadline=time.monotonic() + 0.2,
        )
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, 9)
        proc.wait(timeout=2)
    assert outcome == "ready_timeout"
    assert proc.poll() is not None


def test_resident_command_stays_in_bubblewrap(tmp_path: Path) -> None:
    if not bubblewrap_available():
        pytest.skip("bwrap missing")
    root = tmp_path / "plugin"
    data = root / "data"
    root.mkdir()
    data.mkdir()
    (root / "main.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    runner = PluginSandboxRunner.from_manifest(
        plugin_id=PLUGIN_ID,
        plugin_root=root,
        plugin_data_dir=data,
        state_db=None,
        execution_contract=_manifest(PLUGIN_ID)["runtime_contract"]["execution"],
    )
    command = runner._command()
    assert command[0] == "bwrap"
    assert "--unshare-net" in command
    assert "--unshare-pid" in command


REPLAY = """
import json
import os
import sys
from pathlib import Path

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()

def read():
    line = sys.stdin.readline()
    if not line:
        return None
    return json.loads(line)

counter = Path(os.environ["RESIDENT_COUNTER"])
seen = Path(os.environ["RESIDENT_SEEN"])
pids = Path(os.environ["RESIDENT_PIDS"])
n = int(counter.read_text()) if counter.exists() else 0
counter.write_text(str(n + 1))
with pids.open("a", encoding="utf-8") as handle:
    handle.write(str(os.getpid()) + "\\n")
send({"type": "request", "request_id": "ready", "op": "host.ready", "params": {"status": "ready"}})
if not (read() or {}).get("ok"):
    raise SystemExit(2)
send({
    "type": "request",
    "request_id": "sub",
    "op": "signal.subscribe",
    "params": {"signal": "resident.wake", "scope": {}},
})
if not (read() or {}).get("ok"):
    raise SystemExit(3)
event = read()
if not isinstance(event, dict) or event.get("type") != "event":
    raise SystemExit(4)
with seen.open("a", encoding="utf-8") as handle:
    handle.write(json.dumps(event) + "\\n")
if n == 0:
    raise SystemExit(1)
send({
    "type": "request",
    "request_id": "ack",
    "op": "event.ack",
    "params": {"event_id": event["event_id"]},
})
if not (read() or {}).get("ok"):
    raise SystemExit(5)
while True:
    if not sys.stdin.readline():
        break
"""

WAITER = """
import json
import os
import sys
from pathlib import Path

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()

send({"type": "request", "request_id": "ready", "op": "host.ready", "params": {"status": "ready"}})
sys.stdin.readline()
Path(os.environ["RESIDENT_PIDS"]).write_text(str(os.getpid()) + "\\n", encoding="utf-8")
while True:
    if not sys.stdin.readline():
        break
"""


def _host_python(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "sprawl_light_client_runtime.bubblewrap_available",
        lambda: True,
    )
    monkeypatch.setattr(
        "sprawl_plugin_sandbox.bubblewrap_available",
        lambda: True,
    )

    def command(self: PluginSandboxRunner) -> list[str]:
        return [sys.executable, "-u", str(self.spec.entrypoint_host_path)]

    monkeypatch.setattr(PluginSandboxRunner, "_command", command)


def _wait_for(predicate, timeout: float = 8) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def _dead(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _audits(runtime: SprawlLightClientRuntime, plugin_id: str) -> list[str]:
    with sqlite3.connect(runtime.paths.state_db) as conn:
        rows = conn.execute(
            "SELECT event_kind FROM plugin_audit_events WHERE plugin_id = ? ORDER BY created_at",
            (plugin_id,),
        ).fetchall()
    return [str(row[0]) for row in rows]


def test_resident_replays_one_event_and_then_stops(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _host_python(monkeypatch)
    _write_plugin(runtime, PLUGIN_ID, REPLAY)
    counter = tmp_path / "counter"
    seen = tmp_path / "seen"
    pids = tmp_path / "pids"
    monkeypatch.setenv("RESIDENT_COUNTER", str(counter))
    monkeypatch.setenv("RESIDENT_SEEN", str(seen))
    monkeypatch.setenv("RESIDENT_PIDS", str(pids))
    started = runtime.start_plugin_resident(
        plugin_id=PLUGIN_ID,
        lifetime_seconds=60,
        signals=["resident.wake"],
        backoff_seconds=(0, 0, 0),
    )
    assert started["phase"] == "starting"
    with pytest.raises(RuntimeError, match="resident_already_running"):
        runtime.start_plugin_resident(
            plugin_id=PLUGIN_ID,
            lifetime_seconds=60,
            signals=["resident.wake"],
            backoff_seconds=(0, 0, 0),
        )
    _wait_for(
        lambda: bool(runtime.plugin_resident_status(plugin_id=PLUGIN_ID).get("subscriptions"))
    )
    assert runtime._resident_covers(PLUGIN_ID, "resident.wake", "") is True
    assert runtime._resident_covers(PLUGIN_ID, "room.on_join_request", "room-a") is False
    denied_state = ResidentState.start(
        plugin_id=PLUGIN_ID,
        lifetime_seconds=60,
        signals=("room.on_join_request",),
        room_id="room-a",
        now=time.monotonic(),
        backoff=(0, 0, 0),
    )
    denied_state.accept_ready({})
    denied, _extras = runtime._resident_on_request(
        ResidentControl(denied_state),
        {
            "type": "request",
            "request_id": "sub",
            "op": "signal.subscribe",
            "params": {"signal": "room.on_join_request", "scope": {"room_id": "room-a"}},
        },
    )
    assert denied["ok"] is False
    assert denied["error"]["code"] == "permission_denied"
    queued = runtime.enqueue_plugin_resident_event(
        plugin_id=PLUGIN_ID,
        signal="resident.wake",
        body={"note": "wake", "password": SECRET},
    )
    _wait_for(lambda: runtime.plugin_resident_status(plugin_id=PLUGIN_ID).get("acked_count") == 1)
    lines = [json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert lines[0]["event_id"] == lines[1]["event_id"] == queued["event_id"]
    assert SECRET not in seen.read_text(encoding="utf-8")
    assert lines[0]["payload"]["event"]["password"] == "[redacted]"
    stopped = runtime.stop_plugin_resident(plugin_id=PLUGIN_ID)
    assert stopped["phase"] == "stopped"
    assert runtime.plugin_resident_status(plugin_id=PLUGIN_ID)["phase"] == "absent"
    for line in pids.read_text(encoding="utf-8").splitlines():
        assert _dead(int(line))
    kinds = _audits(runtime, PLUGIN_ID)
    assert "resident.crashed" in kinds
    assert "resident.acked" in kinds
    assert "resident.stopped" in kinds
    with pytest.raises(RuntimeError, match="resident_denied"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="resident.start",
            action_params={},
        )
    with pytest.raises(RuntimeError, match="request_rejected"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="files.read",
            action_params={"root": "notes", "lifetime_seconds": 60},
        )
    with pytest.raises(RuntimeError, match="resident_not_running"):
        runtime.enqueue_plugin_resident_event(
            plugin_id=NEIGHBOR_ID,
            signal="resident.wake",
            body={},
        )


def test_emergency_disable_stops_the_resident_process(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _host_python(monkeypatch)
    _write_plugin(runtime, PLUGIN_ID, WAITER)
    pids = tmp_path / "pids"
    monkeypatch.setenv("RESIDENT_PIDS", str(pids))
    runtime.start_plugin_resident(
        plugin_id=PLUGIN_ID,
        lifetime_seconds=60,
        signals=["resident.wake"],
        backoff_seconds=(0, 0, 0),
    )
    _wait_for(lambda: pids.exists())
    pid = int(pids.read_text(encoding="utf-8").strip())
    runtime.emergency_disable_plugin(plugin_id=PLUGIN_ID, reason="stop")
    _wait_for(lambda: runtime.plugin_resident_status(plugin_id=PLUGIN_ID)["phase"] == "absent")
    _wait_for(lambda: _dead(pid))


def _start_waiter(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> int:
    _host_python(monkeypatch)
    _write_plugin(runtime, PLUGIN_ID, WAITER)
    pids = tmp_path / "pids"
    monkeypatch.setenv("RESIDENT_PIDS", str(pids))
    runtime.start_plugin_resident(
        plugin_id=PLUGIN_ID,
        lifetime_seconds=60,
        signals=["resident.wake"],
        backoff_seconds=(0, 0, 0),
    )
    _wait_for(lambda: pids.exists())
    return int(pids.read_text(encoding="utf-8").strip())


def test_disable_stops_the_resident_process(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = _start_waiter(runtime, tmp_path, monkeypatch)
    runtime.set_plugin_status(plugin_id=PLUGIN_ID, status="disabled")
    _wait_for(lambda: runtime.plugin_resident_status(plugin_id=PLUGIN_ID)["phase"] == "absent")
    _wait_for(lambda: _dead(pid))


def test_revoking_a_permission_stops_the_resident_process(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = _start_waiter(runtime, tmp_path, monkeypatch)
    runtime.set_plugin_permission_state(
        plugin_id=PLUGIN_ID,
        permission_id="files.external",
        state="revoked",
    )
    _wait_for(lambda: runtime.plugin_resident_status(plugin_id=PLUGIN_ID)["phase"] == "absent")
    _wait_for(lambda: _dead(pid))


def test_uninstall_stops_the_resident_process(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pid = _start_waiter(runtime, tmp_path, monkeypatch)
    runtime.uninstall_plugin(plugin_id=PLUGIN_ID)
    _wait_for(lambda: runtime.plugin_resident_status(plugin_id=PLUGIN_ID)["phase"] == "absent")
    _wait_for(lambda: _dead(pid))


def test_owner_command_starts_and_stops_the_process(
    runtime: SprawlLightClientRuntime,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _host_python(monkeypatch)
    _write_plugin(runtime, PLUGIN_ID, WAITER)
    pids = tmp_path / "pids"
    monkeypatch.setenv("RESIDENT_PIDS", str(pids))
    executor = SprawlAgentCommandExecutor(runtime)
    absent = executor.execute("plugin_resident_status", {"plugin_id": PLUGIN_ID})
    assert absent["phase"] == "absent"
    already = executor.execute("stop_plugin_resident", {"plugin_id": PLUGIN_ID})
    assert already["phase"] == "absent"
    with pytest.raises(RuntimeError, match="resident_scope_rejected"):
        executor.execute(
            "start_plugin_resident",
            {
                "plugin_id": PLUGIN_ID,
                "lifetime_seconds": 60,
                "signals": ["resident.wake"],
                "scope": {"room_id": "room-a"},
            },
        )
    with pytest.raises(RuntimeError, match="resident_lifetime_invalid"):
        executor.execute(
            "start_plugin_resident",
            {
                "plugin_id": PLUGIN_ID,
                "lifetime_seconds": True,
                "signals": ["resident.wake"],
            },
        )
    with pytest.raises(RuntimeError, match="plugin_id_required"):
        executor.execute(
            "start_plugin_resident",
            {"lifetime_seconds": 60, "signals": ["resident.wake"]},
        )
    started = executor.execute(
        "start_plugin_resident",
        {
            "plugin_id": PLUGIN_ID,
            "lifetime_seconds": 60,
            "signals": ["resident.wake"],
        },
    )
    assert started["phase"] == "starting"
    _wait_for(lambda: pids.exists())
    pid = int(pids.read_text(encoding="utf-8").strip())
    stopped = executor.execute("stop_plugin_resident", {"plugin_id": PLUGIN_ID})
    assert stopped["phase"] == "stopped"
    _wait_for(lambda: runtime.plugin_resident_status(plugin_id=PLUGIN_ID)["phase"] == "absent")
    _wait_for(lambda: _dead(pid))
