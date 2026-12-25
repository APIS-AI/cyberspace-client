from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_plugin_sandbox import (
    PluginSandboxRunner,
    PluginSandboxSpec,
    bubblewrap_available,
)


PLUGIN_A = "gate"
PLUGIN_B = "neighbor"
COLD_RUNS = 8
SESSION_MESSAGES = 30
GRANT_READS = 100
DELIVERIES = 8
# Ceilings are hang guards on this host, not a promise for another machine.
COLD_MAX_SECONDS = 0.5
ROUND_TRIP_MAX_SECONDS = 0.02
GRANT_MAX_SECONDS = 0.01
READY_MAX_SECONDS = 2.0
DELIVERY_MAX_SECONDS = 0.75

RESIDENT = r"""
import json
import sys

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()

def read():
    line = sys.stdin.readline()
    if not line:
        return None
    return json.loads(line)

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
while True:
    event = read()
    if not isinstance(event, dict) or event.get("type") != "event":
        break
    send({
        "type": "request",
        "request_id": event["event_id"],
        "op": "event.ack",
        "params": {"event_id": event["event_id"]},
    })
    if not (read() or {}).get("ok"):
        raise SystemExit(4)
"""


def _summary(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    mid = ordered[len(ordered) // 2]
    index = max(0, int(len(ordered) * 0.95) - 1)
    return {
        "n": float(len(ordered)),
        "min": ordered[0],
        "p50": mid,
        "p95": ordered[index],
        "max": ordered[-1],
    }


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


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    tmp_path.mkdir(parents=True, exist_ok=True)
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Overhead Probe"',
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


def _install(runtime: SprawlLightClientRuntime, plugin_id: str, source: str) -> None:
    now = "2026-09-30T00:00:00Z"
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
    root = runtime._plugin_root_dir(plugin_id)
    root.mkdir(parents=True, exist_ok=True)
    (root / "main.py").write_text(source, encoding="utf-8")


def _wait_for(predicate, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def _ready(runtime: SprawlLightClientRuntime, plugin_id: str) -> bool:
    status = runtime.plugin_resident_status(plugin_id=plugin_id)
    return bool(status.get("subscriptions")) and status.get("phase") == "ready"


def test_messenger_host_overhead_under_real_bubblewrap(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    if not bubblewrap_available():
        pytest.skip("bwrap missing")
    cold = _cold_starts(tmp_path / "cold")
    trips = _session_round_trips(tmp_path / "session")
    runtime = _runtime(tmp_path / "client")
    try:
        _install(runtime, PLUGIN_A, RESIDENT)
        _install(runtime, PLUGIN_B, RESIDENT)
        grants = _grant_reads(runtime)
        ready_s, deliveries = _resident_deliveries(runtime)
    finally:
        runtime.stop_plugin_resident(plugin_id=PLUGIN_A)
        runtime.stop_plugin_resident(plugin_id=PLUGIN_B)
        runtime.close()
    cold_stats = _summary(cold)
    trip_stats = _summary(trips)
    grant_stats = _summary(grants)
    delivery_stats = _summary(deliveries)
    with capsys.disabled():
        print(
            "overhead",
            json.dumps(
                {
                    "cold_start_s": cold_stats,
                    "session_round_trip_s": trip_stats,
                    "grant_read_s": grant_stats,
                    "residents_ready_s": ready_s,
                    "paired_delivery_s": delivery_stats,
                }
            ),
        )
    assert cold_stats["max"] < COLD_MAX_SECONDS
    assert trip_stats["max"] < ROUND_TRIP_MAX_SECONDS
    assert grant_stats["max"] < GRANT_MAX_SECONDS
    assert ready_s < READY_MAX_SECONDS
    assert delivery_stats["max"] < DELIVERY_MAX_SECONDS


def _cold_starts(tmp_path: Path) -> list[float]:
    root = tmp_path / "plugin"
    data = root / "data"
    data.mkdir(parents=True)
    (root / "main.py").write_text("import json\nprint(json.dumps({\"ok\": True}))\n", encoding="utf-8")
    runner = PluginSandboxRunner(
        PluginSandboxSpec(
            plugin_id="probe",
            plugin_root=root,
            plugin_data_dir=data,
            entrypoint_relative=Path("main.py"),
            timeout_seconds=15,
        )
    )
    samples: list[float] = []
    for _ in range(COLD_RUNS):
        started = time.perf_counter()
        report = runner.invoke({})
        samples.append(time.perf_counter() - started)
        assert report == {"ok": True}
    return samples


def _session_round_trips(tmp_path: Path) -> list[float]:
    root = tmp_path / "plugin"
    data = root / "data"
    data.mkdir(parents=True)
    (root / "main.py").write_text(
        "import json, sys\n"
        f"for index in range({SESSION_MESSAGES}):\n"
        "    sys.stdout.write(json.dumps({\"type\": \"request\", \"request_id\": str(index)}) + \"\\n\")\n"
        "    sys.stdout.flush()\n"
        "    if not sys.stdin.readline():\n"
        "        raise SystemExit(1)\n"
        "sys.stdout.write(json.dumps({\"type\": \"done\"}) + \"\\n\")\n"
        "sys.stdout.flush()\n",
        encoding="utf-8",
    )
    runner = PluginSandboxRunner(
        PluginSandboxSpec(
            plugin_id="probe",
            plugin_root=root,
            plugin_data_dir=data,
            entrypoint_relative=Path("main.py"),
            timeout_seconds=15,
        )
    )
    marks: list[float] = []

    def handler(message: dict) -> tuple[dict, list]:
        marks.append(time.perf_counter())
        return {"type": "response", "request_id": message["request_id"]}, []

    transcript = runner.run_session(handler, max_messages=SESSION_MESSAGES + 2)
    assert [item["type"] for item in transcript][0] == "request"
    assert transcript[-1]["type"] == "done"
    assert len(marks) == SESSION_MESSAGES
    return [marks[index] - marks[index - 1] for index in range(1, len(marks))]


def _grant_reads(runtime: SprawlLightClientRuntime) -> list[float]:
    samples: list[float] = []
    for _ in range(GRANT_READS):
        started = time.perf_counter()
        found = runtime._live_plugin_permission_map(PLUGIN_A)
        samples.append(time.perf_counter() - started)
        assert found["files.external"]["state"] == "granted"
    return samples


def _resident_deliveries(runtime: SprawlLightClientRuntime) -> tuple[float, list[float]]:
    started = time.perf_counter()
    runtime.start_plugin_resident(
        plugin_id=PLUGIN_A,
        lifetime_seconds=60,
        signals=["resident.wake"],
        backoff_seconds=(0, 0, 0),
    )
    runtime.start_plugin_resident(
        plugin_id=PLUGIN_B,
        lifetime_seconds=60,
        signals=["resident.wake"],
        backoff_seconds=(0, 0, 0),
    )
    _wait_for(lambda: _ready(runtime, PLUGIN_A) and _ready(runtime, PLUGIN_B), READY_MAX_SECONDS)
    ready_s = time.perf_counter() - started
    samples: list[float] = []
    for index in range(DELIVERIES):
        mark = time.perf_counter()
        runtime.enqueue_plugin_resident_event(
            plugin_id=PLUGIN_A,
            signal="resident.wake",
            body={"note": str(index)},
        )
        runtime.enqueue_plugin_resident_event(
            plugin_id=PLUGIN_B,
            signal="resident.wake",
            body={"note": str(index)},
        )
        expected = index + 1
        _wait_for(
            lambda expected=expected: (
                runtime.plugin_resident_status(plugin_id=PLUGIN_A).get("acked_count") == expected
                and runtime.plugin_resident_status(plugin_id=PLUGIN_B).get("acked_count") == expected
            ),
            DELIVERY_MAX_SECONDS,
        )
        samples.append(time.perf_counter() - mark)
    return ready_s, samples
