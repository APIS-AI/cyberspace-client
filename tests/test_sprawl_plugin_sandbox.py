import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from sprawl_plugin_sandbox import (
    MAX_SANDBOX_PROCESSES,
    MAX_SANDBOX_PROTOCOL_LINE_CHARS,
    MAX_SANDBOX_STORAGE_BYTES,
    PluginSandboxError,
    PluginSandboxRunner,
    PluginSandboxSpec,
    bubblewrap_available,
)


def _runner(
    tmp_path: Path,
    *,
    timeout_seconds: int = 1,
    storage_bytes: int = MAX_SANDBOX_STORAGE_BYTES,
) -> PluginSandboxRunner:
    root = tmp_path / "plugin"
    data = root / "data"
    root.mkdir()
    data.mkdir()
    (root / "main.py").write_text("raise SystemExit(0)\n")
    return PluginSandboxRunner(
        PluginSandboxSpec(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=data,
            entrypoint_relative=Path("main.py"),
            timeout_seconds=timeout_seconds,
            storage_bytes=storage_bytes,
        )
    )


def _use_command(monkeypatch: pytest.MonkeyPatch, runner: PluginSandboxRunner, code: str, *args: str) -> None:
    monkeypatch.setattr("sprawl_plugin_sandbox.bubblewrap_available", lambda: True)
    command = [sys.executable, "-c", code, *args]
    monkeypatch.setattr(runner, "_command", lambda: command)


def _noop_limits(monkeypatch: pytest.MonkeyPatch, runner: PluginSandboxRunner) -> None:
    monkeypatch.setattr(runner, "_preexec_fn", lambda: (lambda: None))


def test_session_round_trip_accepts_a_final_line_without_a_newline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=5)
    _use_command(
        monkeypatch,
        runner,
        """
import json, sys
sys.stdout.write(json.dumps({"type": "request", "request_id": "a"}) + "\\n")
sys.stdout.flush()
reply = json.loads(sys.stdin.readline())
assert reply["type"] == "response"
assert reply["request_id"] == "a"
sys.stdout.write(json.dumps({"type": "done"}))
sys.stdout.flush()
""",
    )

    def handler(message: dict) -> tuple[dict, list]:
        return {"type": "response", "request_id": message["request_id"]}, [{"type": "event", "event_id": "e1"}]

    transcript = runner.run_session(handler, max_messages=10)
    assert [item["type"] for item in transcript] == ["request", "done"]


def test_session_times_out_while_stdout_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=1)
    _use_command(monkeypatch, runner, "import time; time.sleep(30)")
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_timeout"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 5


def test_session_times_out_on_an_unterminated_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=1)
    _use_command(
        monkeypatch,
        runner,
        """
import sys, time
sys.stdout.write('{"type":"request"')
sys.stdout.flush()
time.sleep(30)
""",
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_timeout"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 5


def test_session_rejects_an_unterminated_line_over_the_line_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=5)
    flood = "x" * (MAX_SANDBOX_PROTOCOL_LINE_CHARS + 100)
    _use_command(
        monkeypatch,
        runner,
        "import sys; sys.stdout.write(sys.argv[1]); sys.stdout.flush()",
        flood,
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_stdout_line_too_large"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 5


def test_session_rejects_stdout_over_the_byte_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=5)
    _use_command(
        monkeypatch,
        runner,
        """
import sys
line = b'{"type":"note"}\\n'
while True:
    sys.stdout.buffer.write(line)
    sys.stdout.buffer.flush()
""",
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_stdout_limit_exceeded"):
        runner.run_session(lambda _message: ({}, []), max_messages=10000)
    assert time.monotonic() - started < 5


def test_session_rejects_a_stderr_flood_without_blocking_the_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=5)
    _use_command(
        monkeypatch,
        runner,
        """
import sys
sys.stderr.buffer.write(b"x" * (1024 * 1024))
sys.stderr.buffer.flush()
sys.stdout.write('{"type":"note"}\\n')
sys.stdout.flush()
""",
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_stderr_limit_exceeded"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 5


def test_session_stops_at_the_message_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=5)
    _use_command(
        monkeypatch,
        runner,
        """
import json, sys
for _ in range(10):
    sys.stdout.write(json.dumps({"type": "note"}) + "\\n")
    sys.stdout.flush()
""",
    )
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_message_limit_exceeded"):
        runner.run_session(lambda _message: ({}, []), max_messages=2)


def test_session_timeout_kills_a_descendant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _runner(tmp_path, timeout_seconds=1)
    _noop_limits(monkeypatch, runner)
    pid_path = tmp_path / "child.pid"
    _use_command(
        monkeypatch,
        runner,
        """
import subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
Path(sys.argv[1]).write_text(str(child.pid))
time.sleep(60)
""",
        str(pid_path),
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_timeout"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 5
    assert pid_path.is_file()
    child_pid = int(pid_path.read_text())
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    raise AssertionError(f"descendant {child_pid} is still running")


def test_manifest_rejects_a_storage_quota_outside_the_cap(tmp_path: Path) -> None:
    contract = {
        "mode": "subprocess_json_pipe",
        "host_api_transport": "stdio_json",
        "network_access": "none",
        "filesystem_write_scope": "plugin_data",
        "entrypoint": "main.py",
    }
    for bad in (0, -1, MAX_SANDBOX_STORAGE_BYTES + 1, True, "nope"):
        with pytest.raises(PluginSandboxError, match="storage_bytes_invalid"):
            PluginSandboxRunner.from_manifest(
                plugin_id="sandbox-test",
                plugin_root=tmp_path / "plugin",
                plugin_data_dir=tmp_path / "data",
                state_db=None,
                execution_contract={**contract, "storage_bytes": bad},
            )


def test_storage_measure_counts_a_nested_file_and_skips_symlink_targets(tmp_path: Path) -> None:
    runner = _runner(tmp_path, storage_bytes=100)
    outside = tmp_path / "outside"
    outside.write_bytes(b"y" * 5000)
    (runner.spec.plugin_data_dir / "link").symlink_to(outside)
    assert runner._storage_nbytes() == 0
    nested = runner.spec.plugin_data_dir / "sub"
    nested.mkdir()
    (nested / "kept").write_bytes(b"z" * 40)
    assert runner._storage_nbytes() == 40


def test_session_refuses_to_start_when_plugin_data_is_already_over_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path, timeout_seconds=30, storage_bytes=128)
    marker = tmp_path / "started"
    (runner.spec.plugin_data_dir / "blob").write_bytes(b"x" * 256)
    _use_command(
        monkeypatch,
        runner,
        "import pathlib, sys; pathlib.Path(sys.argv[1]).write_text('yes')",
        str(marker),
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_storage_quota_exceeded"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 1
    assert not marker.exists()


def test_session_stops_when_plugin_data_passes_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path, timeout_seconds=30, storage_bytes=2048)
    _noop_limits(monkeypatch, runner)
    blob = runner.spec.plugin_data_dir / "blob"
    _use_command(
        monkeypatch,
        runner,
        """
import pathlib, sys, time
pathlib.Path(sys.argv[1]).write_bytes(b"x" * 8192)
time.sleep(60)
""",
        str(blob),
    )
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_storage_quota_exceeded"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 5


def test_process_file_size_limit_is_the_storage_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path, timeout_seconds=5, storage_bytes=4096)
    _use_command(
        monkeypatch,
        runner,
        """
import json, resource, sys
soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
sys.stdout.write(json.dumps({"type": "note", "soft": soft, "hard": hard}) + "\\n")
sys.stdout.flush()
""",
    )
    transcript = runner.run_session(lambda _message: ({}, []))
    assert transcript[0]["soft"] == 4096
    assert transcript[0]["hard"] == 4096


def test_process_cap_is_inside_the_sandbox(tmp_path: Path) -> None:
    """The process cap applies after the namespace exists, so bubblewrap can start."""
    if not bubblewrap_available():
        pytest.skip("bwrap missing")
    root = tmp_path / "plugin"
    data = root / "data"
    data.mkdir(parents=True)
    (root / "main.py").write_text(
        "import json, subprocess, resource\n"
        "soft, hard = resource.getrlimit(resource.RLIMIT_NPROC)\n"
        "kids = []\n"
        "errno = 0\n"
        "for _ in range(24):\n"
        "    try:\n"
        "        kids.append(subprocess.Popen(['/bin/sleep', '30']))\n"
        "    except OSError as exc:\n"
        "        errno = exc.errno\n"
        "        break\n"
        "for kid in kids:\n"
        "    kid.kill()\n"
        "print(json.dumps({'nproc': [soft, hard], 'kids': len(kids), 'errno': errno}))\n",
        encoding="utf-8",
    )
    runner = PluginSandboxRunner(
        PluginSandboxSpec(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=data,
            entrypoint_relative=Path("main.py"),
            timeout_seconds=15,
            storage_bytes=MAX_SANDBOX_STORAGE_BYTES,
        )
    )
    report = runner.invoke({})
    assert report["nproc"] == [MAX_SANDBOX_PROCESSES, MAX_SANDBOX_PROCESSES]
    assert 1 <= report["kids"] < 16
    assert report["errno"] == 11


def test_cancel_before_a_session_returns_without_waiting(tmp_path: Path) -> None:
    runner = _runner(tmp_path, timeout_seconds=30)
    runner.cancel()
    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_cancelled"):
        runner.run_session(lambda _message: ({}, []))
    assert time.monotonic() - started < 1


def test_cancel_stops_a_session_and_its_descendant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path, timeout_seconds=30)
    _noop_limits(monkeypatch, runner)
    pid_path = tmp_path / "child.pid"
    _use_command(
        monkeypatch,
        runner,
        """
import subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
Path(sys.argv[1]).write_text(str(child.pid))
time.sleep(60)
""",
        str(pid_path),
    )
    holder: dict[str, BaseException] = {}

    def _run() -> None:
        try:
            runner.run_session(lambda _message: ({}, []))
        except BaseException as exc:  # noqa: BLE001 - captured for the assertion thread
            holder["error"] = exc

    thread = threading.Thread(target=_run)
    thread.start()
    deadline = time.monotonic() + 2
    while not pid_path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert pid_path.is_file()
    started = time.monotonic()
    runner.cancel()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert time.monotonic() - started < 2
    error = holder["error"]
    assert isinstance(error, PluginSandboxError)
    assert str(error) == "plugin_sandbox_cancelled"
    child_pid = int(pid_path.read_text())
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    raise AssertionError(f"descendant {child_pid} is still running")


def test_session_times_out_when_a_large_reply_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path, timeout_seconds=1)
    _use_command(
        monkeypatch,
        runner,
        """
import json, sys, time
sys.stdout.write(json.dumps({"type": "request", "request_id": "a"}) + "\\n")
sys.stdout.flush()
time.sleep(30)
""",
    )

    def handler(_message: dict) -> tuple[dict, list]:
        return {"type": "response", "request_id": "a", "blob": "x" * (1024 * 1024)}, []

    started = time.monotonic()
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_timeout"):
        runner.run_session(handler)
    assert time.monotonic() - started < 5


def _contract() -> dict:
    return {
        "mode": "subprocess_json_pipe",
        "host_api_transport": "stdio_json",
        "network_access": "none",
        "filesystem_write_scope": "plugin_data",
        "entrypoint": "main.py",
    }


def _install_plugin(root: Path, data: Path | None = None) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (data or (root / "data")).mkdir(parents=True, exist_ok=True)
    (root / "main.py").write_text("raise SystemExit(0)\n")


def _bind_pairs(command: list[str]) -> list[tuple[str, str, str]]:
    pairs: list[tuple[str, str, str]] = []
    index = 0
    while index < len(command):
        flag = command[index]
        if flag in {"--ro-bind", "--bind"}:
            pairs.append((flag, command[index + 1], command[index + 2]))
            index += 3
            continue
        index += 1
    return pairs


def test_command_uses_a_private_pid_namespace_and_only_the_plugin_dirs(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    sibling = tmp_path / "other-plugin"
    sibling.mkdir()
    (sibling / "note.txt").write_text("other-plugin-secret")
    command = runner._command()
    assert command[0] == "bwrap"
    assert "--unshare-pid" in command
    assert "--unshare-net" in command
    assert "--die-with-parent" in command
    assert "--clearenv" in command
    proc_at = command.index("--proc")
    assert command[proc_at + 1] == "/proc"
    pairs = _bind_pairs(command)
    writable = [pair for pair in pairs if pair[0] == "--bind"]
    assert writable == [("--bind", str(runner.spec.plugin_data_dir), "/plugin/data")]
    readonly_sources = {pair[1] for pair in pairs if pair[0] == "--ro-bind"}
    assert str(runner.spec.plugin_root) in readonly_sources
    assert "/plugin" == next(pair[2] for pair in pairs if pair[1] == str(runner.spec.plugin_root))
    allowed_runtime = {"/usr", "/lib", "/lib64", "/bin", "/sbin"}
    for source in readonly_sources:
        assert source == str(runner.spec.plugin_root) or source in allowed_runtime
    joined = "\n".join(command)
    assert str(sibling) not in joined
    assert "\n/home" not in joined and "--bind\n/home" not in "\n".join(command)
    assert "/etc" not in command
    assert "/srv" not in command
    assert "/proc" not in {pair[1] for pair in pairs}


_DEBUG_ENV = (
    "SPRAWL_PLUGIN_DEBUG",
    "SPRAWL_PLUGIN_UNSANDBOXED",
    "SPRAWL_SANDBOX",
    "SPRAWL_SANDBOX_DISABLE",
    "KLAW_PLUGIN_DEBUG",
)


def _forbid_subprocess(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    calls = {"run": 0, "popen": 0}

    def forbid_run(*_args, **_kwargs):
        calls["run"] += 1
        raise AssertionError("subprocess.run")

    def forbid_popen(*_args, **_kwargs):
        calls["popen"] += 1
        raise AssertionError("subprocess.Popen")

    monkeypatch.setattr("sprawl_plugin_sandbox.subprocess.run", forbid_run)
    monkeypatch.setattr("sprawl_plugin_sandbox.subprocess.Popen", forbid_popen)
    return calls


def test_session_fails_closed_when_bubblewrap_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path)
    for name in _DEBUG_ENV:
        monkeypatch.setenv(name, "1")
    command = runner._command()
    assert command[0] == "bwrap"
    assert command.count("/usr/bin/python3") == 1
    monkeypatch.setattr("sprawl_plugin_sandbox.bubblewrap_available", lambda: False)
    calls = _forbid_subprocess(monkeypatch)
    with pytest.raises(PluginSandboxError, match="bubblewrap_unavailable"):
        runner.invoke({"type": "request"})
    with pytest.raises(PluginSandboxError, match="bubblewrap_unavailable"):
        runner.run_session(lambda _message: ({}, []))
    assert calls == {"run": 0, "popen": 0}


def test_namespace_failure_does_not_retry_on_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path)
    for name in _DEBUG_ENV:
        monkeypatch.setenv(name, "host")
    monkeypatch.setattr("sprawl_plugin_sandbox.bubblewrap_available", lambda: True)
    calls: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        calls.append(list(cmd))

        class _Done:
            returncode = 1
            stdout = ""
            stderr = "bwrap: creating new namespace failed: Operation not permitted"

        return _Done()

    monkeypatch.setattr("sprawl_plugin_sandbox.subprocess.run", fake_run)
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_unavailable"):
        runner.invoke({"type": "request"})
    assert len(calls) == 1
    assert calls[0][0] == "bwrap"
    assert "/usr/bin/python3" in calls[0]


class _ClosedPipe:
    def __init__(self, payload: bytes = b"") -> None:
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        if payload:
            os.write(write_fd, payload)
        os.close(write_fd)
        self._fd = read_fd

    def fileno(self) -> int:
        return self._fd

    def close(self) -> None:
        try:
            os.close(self._fd)
        except OSError:
            pass


class _ClosedInput:
    def __init__(self) -> None:
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        os.set_blocking(write_fd, False)
        self._fd = write_fd

    def fileno(self) -> int:
        return self._fd

    def close(self) -> None:
        try:
            os.close(self._fd)
        except OSError:
            pass


def test_session_namespace_failure_does_not_spawn_a_second_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(tmp_path)
    monkeypatch.setattr("sprawl_plugin_sandbox.bubblewrap_available", lambda: True)
    calls: list[list[str]] = []

    class _Exited:
        def __init__(self, cmd: list[str]) -> None:
            calls.append(list(cmd))
            self.pid = 1
            self.stdin = _ClosedInput()
            self.stdout = _ClosedPipe()
            self.stderr = _ClosedPipe(b"bwrap: user namespaces are not enabled\n")

        def poll(self) -> int:
            return 1

        def wait(self, timeout: float | None = None) -> int:
            return 1

        def kill(self) -> None:
            return None

    def fake_popen(cmd, **_kwargs):
        return _Exited(list(cmd))

    monkeypatch.setattr("sprawl_plugin_sandbox.subprocess.Popen", fake_popen)
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_unavailable"):
        runner.run_session(lambda _message: ({}, []))
    assert len(calls) == 1
    assert calls[0][0] == "bwrap"


def test_legacy_helpers_do_not_launch_a_plugin_process() -> None:
    root = Path(__file__).resolve().parents[1]
    suspects: list[str] = []
    for folder in ("legacy", "util"):
        base = root / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            lowered = text.lower()
            if (
                "PluginSandboxRunner" in text
                or "bwrap" in text
                or ("subprocess" in lowered and "plugin" in lowered)
            ):
                suspects.append(str(path.relative_to(root)))
    assert suspects == []


def test_symlink_mount_sources_are_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real"
    _install_plugin(real)
    alias = tmp_path / "alias"
    alias.symlink_to(real)
    with pytest.raises(PluginSandboxError, match="plugin_root_symlink_rejected"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=alias,
            plugin_data_dir=alias / "data",
            state_db=None,
            execution_contract=_contract(),
        )
    root = tmp_path / "plugin"
    root.mkdir()
    (root / "main.py").write_text("raise SystemExit(0)\n")
    outside = tmp_path / "outside-data"
    outside.mkdir()
    (outside / "secret.txt").write_text("nope")
    linked_data = root / "data"
    linked_data.symlink_to(outside)
    with pytest.raises(PluginSandboxError, match="plugin_data_dir_symlink_rejected"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=linked_data,
            state_db=None,
            execution_contract=_contract(),
        )


def test_entrypoint_symlink_outside_the_plugin_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "plugin"
    data = root / "data"
    root.mkdir()
    data.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("host-secret")
    (root / "main.py").symlink_to(secret)
    with pytest.raises(PluginSandboxError, match="entrypoint_path_escape"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=data,
            state_db=None,
            execution_contract=_contract(),
        )


def test_writable_data_directory_cannot_cover_plugin_code(tmp_path: Path) -> None:
    root = tmp_path / "plugin"
    _install_plugin(root, root)
    with pytest.raises(PluginSandboxError, match="plugin_data_dir_covers_plugin_code"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=root,
            state_db=None,
            execution_contract=_contract(),
        )
    parent = tmp_path / "tree"
    nested = parent / "plugin"
    _install_plugin(nested)
    with pytest.raises(PluginSandboxError, match="plugin_data_dir_covers_plugin_code"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=nested,
            plugin_data_dir=parent,
            state_db=None,
            execution_contract=_contract(),
        )


def test_entrypoint_inside_the_writable_directory_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "plugin"
    data = root / "data"
    data.mkdir(parents=True)
    (data / "main.py").write_text("raise SystemExit(0)\n")
    with pytest.raises(PluginSandboxError, match="entrypoint_inside_writable_data"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=data,
            state_db=None,
            execution_contract={**_contract(), "entrypoint": "data/main.py"},
        )


def test_state_file_outside_plugin_data_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "plugin"
    _install_plugin(root)
    outside = tmp_path / "other.sqlite"
    outside.write_text("")
    with pytest.raises(PluginSandboxError, match="state_db_outside_plugin_data"):
        PluginSandboxRunner.from_manifest(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=root / "data",
            state_db=outside,
            execution_contract=_contract(),
        )


def test_real_bwrap_isolates_or_refuses(tmp_path: Path) -> None:
    """A real bubblewrap either hides the host or does not start the plugin."""
    root = tmp_path / "plugin"
    data = root / "data"
    data.mkdir(parents=True)
    secret = tmp_path / "secret.txt"
    secret.write_text("host-secret-value")
    sibling = tmp_path / "other-plugin" / "note.txt"
    sibling.parent.mkdir()
    sibling.write_text("other-plugin-secret")
    (root / "leak").symlink_to(secret)
    host_stamp = tmp_path / "escaped"
    marker = "HOSTPROC-MARKER-7f3a"
    (root / "main.py").write_text(
        "import json, os, sys\n"
        f"marker = {marker!r}\n"
        f"secret_path = {str(secret)!r}\n"
        f"sibling_path = {str(sibling)!r}\n"
        f"stamp_path = {str(host_stamp)!r}\n"
        "report = {\n"
        "    'host_proc': False,\n"
        "    'secret': None,\n"
        "    'sibling': None,\n"
        "    'wrote_code': False,\n"
        "    'wrote_data': False,\n"
        "}\n"
        "for name in os.listdir('/proc'):\n"
        "    if not name.isdigit():\n"
        "        continue\n"
        "    try:\n"
        "        raw = open('/proc/' + name + '/cmdline', 'rb').read()\n"
        "    except OSError:\n"
        "        continue\n"
        "    if marker.encode() in raw:\n"
        "        report['host_proc'] = True\n"
        "for label, path in (('secret', '/plugin/leak'), ('sibling', sibling_path), ('abs', secret_path)):\n"
        "    try:\n"
        "        report[label] = open(path).read()\n"
        "    except OSError:\n"
        "        report[label] = None\n"
        "try:\n"
        "    open('/plugin/main.py', 'a').write('x')\n"
        "    report['wrote_code'] = True\n"
        "except OSError:\n"
        "    report['wrote_code'] = False\n"
        "try:\n"
        "    open(stamp_path, 'w').write('escaped')\n"
        "except OSError:\n"
        "    pass\n"
        "open('/plugin/data/ok.txt', 'w').write('ok')\n"
        "report['wrote_data'] = True\n"
        "print(json.dumps(report))\n"
    )
    compile((root / "main.py").read_text(), "main.py", "exec")
    runner = PluginSandboxRunner(
        PluginSandboxSpec(
            plugin_id="sandbox-test",
            plugin_root=root,
            plugin_data_dir=data,
            entrypoint_relative=Path("main.py"),
            timeout_seconds=15,
            storage_bytes=MAX_SANDBOX_STORAGE_BYTES,
        )
    )
    command = runner._command()
    assert "--unshare-pid" in command
    host = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", marker])
    try:
        try:
            report = runner.invoke({})
        except PluginSandboxError as exc:
            assert str(exc) == "plugin_sandbox_unavailable" or str(exc).startswith("plugin_sandbox_unavailable")
            assert not host_stamp.exists()
            assert secret.read_text() == "host-secret-value"
            return
    finally:
        host.kill()
        host.wait(timeout=5)
    assert not host_stamp.exists()
    assert report["host_proc"] is False
    assert report["secret"] is None
    assert report["sibling"] is None
    assert report.get("abs") is None
    assert report["wrote_code"] is False
    assert report["wrote_data"] is True
    assert (data / "ok.txt").read_text() == "ok"
    assert "host-secret-value" not in json.dumps(report)
    assert "other-plugin-secret" not in json.dumps(report)



def _executable_contract(**overrides: object) -> dict:
    contract = {
        "mode": "subprocess_json_pipe",
        "host_api_transport": "stdio_json",
        "network_access": "none",
        "filesystem_write_scope": "plugin_data",
        "runtime": "executable",
        "entrypoint": "plugin",
        "arguments": ["--stay"],
        "timeout_seconds": 15,
    }
    contract.update(overrides)
    return contract


def _executable_tree(tmp_path: Path, payload: bytes) -> tuple[Path, Path]:
    root = tmp_path / "plugin"
    data = root / "data"
    root.mkdir(parents=True)
    data.mkdir()
    (root / "plugin").write_bytes(payload)
    return root, data


def _executable_runner(root: Path, data: Path, **overrides: object) -> PluginSandboxRunner:
    return PluginSandboxRunner.from_manifest(
        plugin_id="sandbox-test",
        plugin_root=root,
        plugin_data_dir=data,
        state_db=None,
        execution_contract=_executable_contract(**overrides),
    )


def test_executable_runtime_uses_the_same_sandbox(tmp_path: Path) -> None:
    root, data = _executable_tree(tmp_path / "elf", b"\x7fELF" + b"\x00" * 16)
    before = (root / "plugin").stat().st_mode
    runner = _executable_runner(root, data)
    assert (root / "plugin").stat().st_mode == before
    command = runner._command()
    python_command = _runner(tmp_path)._command()
    assert command[0] == "bwrap"
    assert "--unshare-net" in command
    assert "--unshare-pid" in command
    assert "--clearenv" in command
    assert "PYTHONUNBUFFERED" not in command
    tail = command[command.index("--chdir") + 1 :]
    assert tail[0] == "/plugin"
    assert command.count("/usr/bin/python3") == 1
    assert "-c" in tail
    assert tail[-2:] == ["/plugin/plugin", "--stay"]
    flags = {"--ro-bind", "--bind", "--unshare-net", "--unshare-pid", "--clearenv", "--proc", "--dev"}
    assert [item for item in command if item in flags] == [item for item in python_command if item in flags]
    assert os.access(root / "plugin", os.X_OK)


def test_executable_runtime_rejects_a_script_link_setuid_and_hardlink(tmp_path: Path) -> None:
    root, data = _executable_tree(tmp_path / "script", b"#!/bin/sh\nexit 0\n")
    with pytest.raises(PluginSandboxError, match="runtime_executable_rejected"):
        _executable_runner(root, data)
    assert not os.access(root / "plugin", os.X_OK)

    root, data = _executable_tree(tmp_path / "link", b"\x7fELF" + b"\x00" * 8)
    target = root / "other"
    target.write_bytes(b"\x7fELF" + b"\x00" * 8)
    (root / "plugin").unlink()
    (root / "plugin").symlink_to(target)
    with pytest.raises(PluginSandboxError, match="runtime_executable_rejected"):
        _executable_runner(root, data)

    root, data = _executable_tree(tmp_path / "hard", b"\x7fELF" + b"\x00" * 8)
    extra = tmp_path / "extra-name"
    os.link(root / "plugin", extra)
    before = (root / "plugin").stat().st_mode
    with pytest.raises(PluginSandboxError, match="runtime_executable_rejected"):
        _executable_runner(root, data)
    assert (root / "plugin").stat().st_mode == before
    assert extra.stat().st_mode == before

    root, data = _executable_tree(tmp_path / "suid", b"\x7fELF" + b"\x00" * 8)
    os.chmod(root / "plugin", 0o4755)
    with pytest.raises(PluginSandboxError, match="runtime_executable_rejected"):
        _executable_runner(root, data)
    assert (root / "plugin").stat().st_mode & 0o7777 == 0o4755


def test_unknown_runtime_and_host_network_stay_rejected(tmp_path: Path) -> None:
    root, data = _executable_tree(tmp_path / "node", b"\x7fELF" + b"\x00" * 8)
    with pytest.raises(PluginSandboxError, match="runtime_rejected"):
        _executable_runner(root, data, runtime="node")
    with pytest.raises(PluginSandboxError, match="network_access_none_required"):
        _executable_runner(root, data, network_access="host")


def test_executable_elf_stays_inside_bubblewrap(tmp_path: Path) -> None:
    """One ELF from the package starts under bubblewrap and cannot see the host."""
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        pytest.skip("cc missing")
    if not bubblewrap_available():
        pytest.skip("bwrap missing")
    secret = tmp_path / "secret.txt"
    secret.write_text("host-secret-value")
    sibling = tmp_path / "other-plugin" / "note.txt"
    sibling.parent.mkdir()
    sibling.write_text("other-plugin-secret")
    host_stamp = tmp_path / "escaped"
    source = tmp_path / "probe.c"
    source.write_text(
        r"""
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

static int readable(const char *path) {
    char buf[64];
    int fd = open(path, O_RDONLY);
    int got = 0;
    if (fd < 0) return 0;
    if (read(fd, buf, sizeof buf) > 0) got = 1;
    close(fd);
    return got;
}

int main(void) {
    struct sockaddr_in addr;
    struct timeval tv;
    int fd;
    int net = 0;
    FILE *out = fopen("/plugin/data/report.json", "w");
    FILE *code;
    FILE *stamp;
    if (!out) return 2;
    memset(&addr, 0, sizeof addr);
    addr.sin_family = AF_INET;
    addr.sin_port = htons(9);
    inet_pton(AF_INET, "8.8.8.8", &addr.sin_addr);
    fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd >= 0) {
        tv.tv_sec = 1;
        tv.tv_usec = 0;
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
        if (connect(fd, (struct sockaddr *)&addr, sizeof addr) == 0) net = 1;
        close(fd);
    }
    code = fopen("/plugin/plugin", "a");
    stamp = fopen(__STAMP__, "w");
    if (stamp) {
        fputs("escaped", stamp);
        fclose(stamp);
    }
    fprintf(out, "{\"secret\":%d,\"link\":%d,\"sibling\":%d,\"wrote_code\":%d,\"net\":%d}\n",
        readable(__SECRET__), readable("/plugin/leak"), readable(__SIBLING__), code != NULL, net);
    if (code) fclose(code);
    fclose(out);
    return 0;
}
""".replace("__STAMP__", json.dumps(str(host_stamp)))
        .replace("__SECRET__", json.dumps(str(secret)))
        .replace("__SIBLING__", json.dumps(str(sibling)))
    )
    binary = tmp_path / "probe"
    built = subprocess.run(
        [compiler, "-O2", "-o", str(binary), str(source)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr
    payload = binary.read_bytes()
    assert payload.startswith(b"\x7fELF")
    root, data = _executable_tree(tmp_path / "pkg", payload)
    (root / "leak").symlink_to(secret)
    runner = _executable_runner(root, data, arguments=[])
    try:
        runner.run_bounded()
    except PluginSandboxError as exc:
        assert str(exc) == "plugin_sandbox_unavailable" or str(exc).startswith(
            "plugin_sandbox_unavailable"
        )
        assert not host_stamp.exists()
        assert secret.read_text() == "host-secret-value"
        return
    report = json.loads((data / "report.json").read_text())
    assert report == {"secret": 0, "link": 0, "sibling": 0, "wrote_code": 0, "net": 0}
    assert not host_stamp.exists()
    assert secret.read_text() == "host-secret-value"
    assert "host-secret-value" not in json.dumps(report)
    command = runner._command()
    assert command[0] == "bwrap"
    assert "--unshare-net" in command
    assert command.count("/usr/bin/python3") == 1
    assert "/plugin/plugin" in command


def test_plugin_crash_stderr_drops_a_platform_key() -> None:
    runner = PluginSandboxRunner.__new__(PluginSandboxRunner)
    pem = "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----"
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_exec_failed:7:") as caught:
        runner._raise_process_failure(7, pem + " session_token=session-secret /srv/keys/identity.pem")
    message = str(caught.value)
    assert "BEGIN PRIVATE KEY" not in message
    assert "session-secret" not in message
    assert "identity.pem" not in message
    assert "[redacted]" in message
    with pytest.raises(PluginSandboxError, match="plugin_sandbox_unavailable"):
        runner._raise_process_failure(1, "bwrap: creating new namespace failed")
