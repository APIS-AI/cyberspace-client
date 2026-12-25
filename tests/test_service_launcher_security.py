"""Regression tests for Client P0 Item 5 (Neon C5):
Multi-user RCE + systemd persistence via getent passwd scanning in service launchers.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

CLIENT_ROOT = Path(__file__).resolve().parents[1]
AGENT_SERVICE_SH = CLIENT_ROOT / "internal" / "sprawl_agent_client_service.sh"
LIGHT_SERVICE_SH = CLIENT_ROOT / "internal" / "sprawl_light_client_service.sh"

SERVICES = [
    pytest.param(
        AGENT_SERVICE_SH,
        "SPRAWL_AGENT_CLIENT_PYTHON_BIN",
        "_sprawl_agent_client_user_python_candidates",
        "_sprawl_agent_client_python_is_trusted",
        "_sprawl_agent_client_python_can_run",
        "_select_sprawl_agent_client_python",
        "ensure_sprawl_agent_client_service",
        "SPRAWL_AGENT_CLIENT_UNIT_PATH",
        id="agent_service",
    ),
    pytest.param(
        LIGHT_SERVICE_SH,
        "SPRAWL_LIGHT_CLIENT_PYTHON_BIN",
        "_sprawl_light_client_user_python_candidates",
        "_sprawl_light_client_python_is_trusted",
        "_sprawl_light_client_python_can_run",
        "_select_sprawl_light_client_python",
        "ensure_sprawl_light_client_service",
        "SPRAWL_LIGHT_CLIENT_UNIT_PATH",
        id="light_service",
    ),
]


def _make_executable(path: Path, body: str, mode: int = 0o755) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(mode)
    return path


def _make_fake_python(path: Path, *, mode: int = 0o755, marker: Path | None = None) -> Path:
    lines = ["#!/usr/bin/env bash"]
    if marker is not None:
        lines.append(f'printf "executed\\n" >> "{marker}"')
    lines.append("exit 0")
    return _make_executable(path, "\n".join(lines) + "\n", mode=mode)


def _minimal_env(tmp_path: Path, extra_bin: Path | None = None, **overrides: str) -> dict[str, str]:
    path_parts = []
    if extra_bin is not None:
        path_parts.append(str(extra_bin))
    path_parts.extend(["/usr/bin", "/bin"])
    env = {
        "PATH": ":".join(path_parts),
        "HOME": str(tmp_path / "home"),
        "LANG": "C.UTF-8",
    }
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
    env.update(overrides)
    return env


def test_launcher_scripts_pass_bash_syntax_and_contain_no_getent_passwd():
    for script in (AGENT_SERVICE_SH, LIGHT_SERVICE_SH):
        text = script.read_text(encoding="utf-8")
        assert "getent" not in text, f"getent must not appear in {script.name}"
        proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    "script,env_var,cand_fn,trust_fn,can_run_fn,select_fn,ensure_fn,unit_var",
    SERVICES,
)
def test_never_invokes_getent_passwd_or_executes_other_user_home_python(
    tmp_path: Path,
    script: Path,
    env_var: str,
    cand_fn: str,
    trust_fn: str,
    can_run_fn: str,
    select_fn: str,
    ensure_fn: str,
    unit_var: str,
):
    fake_bin = tmp_path / "fake_bin"
    other_home = tmp_path / "other_user_home"
    pwn_marker = tmp_path / "pwned.txt"
    getent_marker = tmp_path / "getent_called.txt"

    _make_fake_python(other_home / "bin" / "python", marker=pwn_marker)
    _make_executable(
        fake_bin / "getent",
        f'#!/usr/bin/env bash\nprintf "called\\n" >> "{getent_marker}"\n'
        f'printf "victim:x:9999:9999:victim:{other_home}:/bin/bash\\n"\n',
    )

    home_dir = tmp_path / "home"
    good_py = _make_fake_python(home_dir / "bin" / "python")

    env = _minimal_env(tmp_path, extra_bin=fake_bin)
    # Source with explicit valid python so top-level selection succeeds, then inspect candidate list & selection.
    cmd = (
        f'source "{script}"\n'
        f'cands="$({cand_fn})"\n'
        f'printf "CANDS=%s\\n" "$cands"\n'
        f'unset {env_var}\n'
        f'selected="$({select_fn})"\n'
        f'printf "SELECTED=%s\\n" "$selected"\n'
    )
    proc = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert not getent_marker.exists(), "getent passwd must never be called"
    assert not pwn_marker.exists(), "other user's ~/bin/python must never be executed"
    assert str(other_home) not in proc.stdout
    assert f"SELECTED={good_py}" in proc.stdout


@pytest.mark.parametrize(
    "script,env_var,cand_fn,trust_fn,can_run_fn,select_fn,ensure_fn,unit_var",
    SERVICES,
)
def test_rejects_world_writable_binary_and_world_writable_parent_dir_without_executing(
    tmp_path: Path,
    script: Path,
    env_var: str,
    cand_fn: str,
    trust_fn: str,
    can_run_fn: str,
    select_fn: str,
    ensure_fn: str,
    unit_var: str,
):
    home_dir = tmp_path / "home"
    good_py = _make_fake_python(home_dir / "bin" / "python")

    # 1. World-writable executable
    ww_marker = tmp_path / "ww_exec.txt"
    ww_bin = _make_fake_python(tmp_path / "safe_dir" / "ww_python", mode=0o777, marker=ww_marker)

    # 2. Safe executable inside a world-writable parent directory
    ww_dir = tmp_path / "ww_dir"
    ww_dir.mkdir(mode=0o777)
    ww_dir.chmod(0o777)
    ww_dir_marker = tmp_path / "ww_dir_exec.txt"
    ww_dir_bin = _make_fake_python(ww_dir / "python", mode=0o755, marker=ww_dir_marker)

    # 3. Executable placed directly inside sticky world-writable /tmp (or simulated 1777 dir)
    sticky_dir = tmp_path / "sticky_tmp"
    sticky_dir.mkdir()
    sticky_dir.chmod(0o1777)
    sticky_marker = tmp_path / "sticky_exec.txt"
    sticky_bin = _make_fake_python(sticky_dir / "python", mode=0o755, marker=sticky_marker)

    env = _minimal_env(tmp_path, **{env_var: str(good_py)})
    cmd = (
        f'source "{script}"\n'
        f'! {can_run_fn} "{ww_bin}"\n'
        f'! {can_run_fn} "{ww_dir_bin}"\n'
        f'! {can_run_fn} "{sticky_bin}"\n'
        f'{can_run_fn} "{good_py}"\n'
    )
    proc = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert not ww_marker.exists(), "world-writable python must not execute"
    assert not ww_dir_marker.exists(), "python inside world-writable dir must not execute"
    assert not sticky_marker.exists(), "python directly inside sticky world-writable dir must not execute"


@pytest.mark.parametrize(
    "script,env_var,cand_fn,trust_fn,can_run_fn,select_fn,ensure_fn,unit_var",
    SERVICES,
)
def test_rejects_other_uid_owned_binary_via_stat_check_without_executing(
    tmp_path: Path,
    script: Path,
    env_var: str,
    cand_fn: str,
    trust_fn: str,
    can_run_fn: str,
    select_fn: str,
    ensure_fn: str,
    unit_var: str,
):
    home_dir = tmp_path / "home"
    good_py = _make_fake_python(home_dir / "bin" / "python")

    evil_dir = tmp_path / "evil_owner"
    evil_marker = tmp_path / "evil_owner_executed.txt"
    evil_py = _make_fake_python(evil_dir / "python", marker=evil_marker)

    # Shim stat to report uid 9999 for any path under evil_dir, delegating everything else to /usr/bin/stat.
    shim_bin = tmp_path / "shim_bin"
    _make_executable(
        shim_bin / "stat",
        f'#!/usr/bin/env bash\n'
        f'if [[ "$*" == *"{evil_dir}"* && "$1" == "-c" && "$2" == "%u" ]]; then\n'
        f'  printf "9999\\n"\n'
        f'  exit 0\n'
        f'fi\n'
        f'exec /usr/bin/stat "$@"\n',
    )

    # Also verify symlink pointing into other-UID target is rejected without executing.
    link_to_evil = home_dir / "bin" / "evil_link"
    link_to_evil.symlink_to(evil_py)

    env = _minimal_env(tmp_path, extra_bin=shim_bin, **{env_var: str(good_py)})
    cmd = (
        f'source "{script}"\n'
        f'! {can_run_fn} "{evil_py}"\n'
        f'! {can_run_fn} "{link_to_evil}"\n'
        # Explicit env var pointing to untrusted other-UID binary must fail closed.
        f'{env_var}="{evil_py}" {select_fn} && exit 99 || true\n'
    )
    proc = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert not evil_marker.exists(), "other-UID executable must never be executed"


@pytest.mark.parametrize(
    "script,env_var,cand_fn,trust_fn,can_run_fn,select_fn,ensure_fn,unit_var",
    SERVICES,
)
def test_rejects_newline_and_quote_injection_in_execstart_and_writes_quoted_unit(
    tmp_path: Path,
    script: Path,
    env_var: str,
    cand_fn: str,
    trust_fn: str,
    can_run_fn: str,
    select_fn: str,
    ensure_fn: str,
    unit_var: str,
):
    fake_bin = tmp_path / "fake_bin"
    # Stub systemctl so ensure_* writes the unit file without touching live systemd.
    _make_executable(fake_bin / "systemctl", "#!/usr/bin/env bash\nexit 0\n")

    # Use real Python interpreter (owned by root or invoking user) via a trusted wrapper that passes uvicorn/tomllib check.
    home_dir = tmp_path / "home"
    good_py = _make_executable(
        home_dir / "bin" / "python",
        f'#!/usr/bin/env bash\nexec "{sys.executable}" "$@"\n',
    )

    # Verify newline/quote paths are rejected by trust check and ensure_* refuses to write unit.
    env = _minimal_env(tmp_path, extra_bin=fake_bin, **{env_var: str(good_py)})
    unit_file = tmp_path / "home" / ".config" / "systemd" / "user" / "test-cyberspace.service"
    cmd = (
        f'source "{script}"\n'
        f'bad_nl=$\'{good_py}\\nExecStartPost=/bin/evil\'\n'
        f'! {trust_fn} "$bad_nl"\n'
        f'bad_q=\'{good_py}" --evil\'\n'
        f'! {trust_fn} "$bad_q"\n'
        f'{unit_var}="{unit_file}"\n'
        f'{ensure_fn}\n'
    )
    proc = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert unit_file.exists()
    unit_text = unit_file.read_text(encoding="utf-8")
    assert f'ExecStart="{good_py}" ' in unit_text
    assert "ExecStartPost=" not in unit_text
    assert "getent" not in unit_text


@pytest.mark.parametrize(
    "script,env_var,cand_fn,trust_fn,can_run_fn,select_fn,ensure_fn,unit_var",
    SERVICES,
)
def test_accepts_venv_symlink_to_root_owned_system_python(
    tmp_path: Path,
    script: Path,
    env_var: str,
    cand_fn: str,
    trust_fn: str,
    can_run_fn: str,
    select_fn: str,
    ensure_fn: str,
    unit_var: str,
):
    system_py = Path("/usr/bin/python3")
    if not system_py.exists():
        pytest.skip("/usr/bin/python3 not present")
    if os.stat(system_py.resolve()).st_uid not in (0, os.getuid()):
        pytest.skip("/usr/bin/python3 not owned by root or invoking user")

    home_dir = tmp_path / "home"
    good_py = _make_fake_python(home_dir / "bin" / "python")
    venv_link = home_dir / ".venv" / "bin" / "python"
    venv_link.parent.mkdir(parents=True, exist_ok=True)
    venv_link.symlink_to(system_py)

    env = _minimal_env(tmp_path, **{env_var: str(good_py)})
    cmd = (
        f'source "{script}"\n'
        f'{trust_fn} "{venv_link}"\n'
        f'{trust_fn} "{system_py}"\n'
    )
    proc = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    "script,env_var,cand_fn,trust_fn,can_run_fn,select_fn,ensure_fn,unit_var",
    SERVICES,
)
def test_skips_untrusted_path_python_and_selects_trusted_home_python(
    tmp_path: Path,
    script: Path,
    env_var: str,
    cand_fn: str,
    trust_fn: str,
    can_run_fn: str,
    select_fn: str,
    ensure_fn: str,
    unit_var: str,
):
    ww_path_dir = tmp_path / "ww_path"
    ww_path_dir.mkdir()
    ww_path_dir.chmod(0o777)
    hijack_marker = tmp_path / "path_hijack.txt"
    _make_fake_python(ww_path_dir / "python", marker=hijack_marker)
    _make_fake_python(ww_path_dir / "python3", marker=hijack_marker)

    home_dir = tmp_path / "home"
    good_py = _make_fake_python(home_dir / "bin" / "python")

    env = _minimal_env(tmp_path, extra_bin=ww_path_dir)
    cmd = (
        f'source "{script}"\n'
        f'printf "SELECTED=%s\\n" "${env_var}"\n'
    )
    proc = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert not hijack_marker.exists(), "world-writable PATH python must never execute"
    assert f"SELECTED={good_py}" in proc.stdout
