from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

import pytest

import sprawl_light_client_runtime as runtime_module
from sprawl_light_client_runtime import SprawlLightClientRuntime


PLUGIN_ID = "gate"
NEIGHBOR_ID = "neighbor"
SECRET = "do-not-return-this"


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "File Probe"',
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


def _grant(runtime: SprawlLightClientRuntime, plugin_id: str, state: str) -> None:
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            UPDATE plugin_permission_grants
            SET state = ?
            WHERE plugin_id = ? AND permission_id = 'files.external'
            """,
            (state, plugin_id),
        )
        conn.commit()


@pytest.fixture
def runtime(tmp_path: Path):
    client = _runtime(tmp_path)
    _install(client, PLUGIN_ID)
    _install(client, NEIGHBOR_ID)
    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def desk(tmp_path: Path):
    folder = tmp_path.parent / f"file-grant-{tmp_path.name}"
    folder.mkdir()
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _act(runtime: SprawlLightClientRuntime, action_id: str, **params: object) -> dict:
    return runtime._execute_plugin_host_action(
        plugin_id=PLUGIN_ID,
        action_id=action_id,
        action_params=params,
    )


def _private(mode: int) -> bool:
    return (stat.S_IMODE(mode) & 0o077) == 0


def test_read_and_write_stay_inside_the_grant(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    stored = runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "write"}]},
    )
    assert stored["scope"]["roots"][0]["path"] == str(notes.resolve())
    written = _act(runtime, "files.write", root="notes", path="nested/note.txt", body="pong")
    assert written == {"root": "notes", "path": "nested/note.txt", "bytes": 4}
    result = _act(runtime, "files.read", root="notes", path="nested/note.txt")
    rendered = json.dumps(result)
    assert result["body"] == "pong"
    assert result["bytes"] == 4
    assert str(notes) not in rendered
    assert _private((notes / "nested" / "note.txt").stat().st_mode)
    assert _private((notes / "nested").stat().st_mode)
    listed = _act(runtime, "files.list", root="notes", path="nested")
    assert listed["items"] == [{"name": "note.txt", "kind": "file"}]
    assert str(notes) not in json.dumps(listed)


def test_symlink_and_parent_escape_do_not_leave_the_grant(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    outside = desk / "outside"
    notes.mkdir()
    outside.mkdir()
    (outside / "secret").write_text(SECRET)
    (notes / "jump").symlink_to(outside)
    (notes / "alias").symlink_to(outside / "secret")
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "write"}]},
    )
    with pytest.raises(RuntimeError, match="path_rejected"):
        _act(runtime, "files.write", root="notes", path="../outside/pwn.txt", body="x")
    assert not (outside / "pwn.txt").exists()
    with pytest.raises(RuntimeError, match="symlink_rejected"):
        _act(runtime, "files.write", root="notes", path="jump/pwn.txt", body="x")
    assert not (outside / "pwn.txt").exists()
    with pytest.raises(RuntimeError, match="symlink_rejected") as caught:
        _act(runtime, "files.read", root="notes", path="alias")
    assert SECRET not in str(caught.value)
    assert (outside / "secret").read_text() == SECRET
    listed = _act(runtime, "files.list", root="notes")
    assert {"name": "alias", "kind": "symlink"} in listed["items"]
    assert SECRET not in json.dumps(listed)
    assert str(outside) not in json.dumps(listed)


def test_hard_link_is_not_written(runtime: SprawlLightClientRuntime, desk: Path) -> None:
    notes = desk / "notes"
    outside = desk / "outside"
    notes.mkdir()
    outside.mkdir()
    target = outside / "secret"
    target.write_text(SECRET)
    os.link(target, notes / "alias")
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "write"}]},
    )
    with pytest.raises(RuntimeError, match="link_rejected"):
        _act(runtime, "files.write", root="notes", path="alias", body="changed")
    assert target.read_text() == SECRET
    read = _act(runtime, "files.read", root="notes", path="alias")
    assert read["body"] == SECRET
    assert str(outside) not in json.dumps(read)


def test_scope_rejects_the_client_tree_and_a_wide_root(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    with pytest.raises(RuntimeError, match="path_rejected"):
        runtime.set_plugin_file_scope(
            plugin_id=PLUGIN_ID,
            scope={"roots": [{"name": "home", "path": str(runtime.paths.client_home), "access": "read"}]},
        )
    with pytest.raises(RuntimeError, match="path_rejected"):
        runtime.set_plugin_file_scope(
            plugin_id=PLUGIN_ID,
            scope={"roots": [{"name": "wide", "path": "/", "access": "read"}]},
        )
    linked = desk / "linked"
    linked.symlink_to(desk)
    with pytest.raises(RuntimeError, match="path_rejected"):
        runtime.set_plugin_file_scope(
            plugin_id=PLUGIN_ID,
            scope={"roots": [{"name": "link", "path": str(linked), "access": "read"}]},
        )


def test_plugin_cannot_name_the_host_directory(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    with pytest.raises(RuntimeError, match="request_rejected"):
        _act(
            runtime,
            "files.read",
            root="notes",
            path="note.txt",
            roots=[{"name": "notes", "path": str(notes), "access": "read"}],
        )
    with pytest.raises(RuntimeError, match="file_scope_denied"):
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert not (notes / "note.txt").exists()


def test_read_only_root_rejects_a_write(runtime: SprawlLightClientRuntime, desk: Path) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text("keep")
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "read"}]},
    )
    with pytest.raises(RuntimeError, match="access_denied"):
        _act(runtime, "files.write", root="notes", path="note.txt", body="changed")
    assert (notes / "note.txt").read_text() == "keep"
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == "keep"


def test_dependency_does_not_open_private_files(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "secret.txt").write_text(SECRET)
    runtime.set_plugin_file_scope(
        plugin_id=NEIGHBOR_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "read"}]},
    )
    manifest = _manifest(PLUGIN_ID)
    manifest["plugin_dependencies"] = [NEIGHBOR_ID]
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            "UPDATE plugin_status SET manifest_json = ? WHERE plugin_id = ?",
            (json.dumps(manifest), PLUGIN_ID),
        )
        conn.commit()
        grants = conn.execute(
            "SELECT permission_id, state FROM plugin_permission_grants WHERE plugin_id = ?",
            (PLUGIN_ID,),
        ).fetchall()
    assert [tuple(row) for row in grants] == [("files.external", "granted")]
    private = runtime._plugin_data_dir(NEIGHBOR_ID)
    private.mkdir(parents=True)
    (private / "private.txt").write_text(SECRET)
    with pytest.raises(RuntimeError, match="file_scope_denied"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="files.read",
            action_params={"root": "notes", "path": "secret.txt"},
        )
    with pytest.raises(RuntimeError, match="path_rejected"):
        runtime.set_plugin_file_scope(
            plugin_id=PLUGIN_ID,
            scope={"roots": [{"name": "dep", "path": str(private), "access": "read"}]},
        )
    with pytest.raises(RuntimeError, match="request_rejected"):
        runtime._execute_plugin_host_action(
            plugin_id=PLUGIN_ID,
            action_id="files.read",
            action_params={"root": "notes", "path": "secret.txt", "host_path": str(private / "private.txt")},
        )
    assert (notes / "secret.txt").read_text() == SECRET
    assert (private / "private.txt").read_text() == SECRET
    neighbor = runtime._execute_plugin_host_action(
        plugin_id=NEIGHBOR_ID,
        action_id="files.read",
        action_params={"root": "notes", "path": "secret.txt"},
    )
    assert neighbor["body"] == SECRET
    assert str(notes) not in json.dumps(neighbor)
    assert str(private) not in json.dumps(neighbor)


def test_neighbor_cannot_read_the_grant(runtime: SprawlLightClientRuntime, desk: Path) -> None:
    notes = desk / "notes"
    other = desk / "other"
    notes.mkdir()
    other.mkdir()
    (notes / "note.txt").write_text(SECRET)
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "read"}]},
    )
    runtime.set_plugin_file_scope(
        plugin_id=NEIGHBOR_ID,
        scope={"roots": [{"name": "other", "path": str(other), "access": "read"}]},
    )
    with pytest.raises(RuntimeError, match="root_not_granted"):
        runtime._execute_plugin_host_action(
            plugin_id=NEIGHBOR_ID,
            action_id="files.read",
            action_params={"root": "notes", "path": "note.txt"},
        )
    assert (notes / "note.txt").read_text() == SECRET


def test_revoked_permission_does_not_read(
    runtime: SprawlLightClientRuntime, desk: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes = desk / "notes"
    outside = desk / "outside"
    notes.mkdir()
    outside.mkdir()
    (outside / "secret").write_text(SECRET)
    (notes / "note.txt").write_text("local")
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "read"}]},
    )
    real = runtime_module.plugin_file_read

    def wrapped(relative: str, *, before_io: object) -> bytes:
        _grant(runtime, PLUGIN_ID, "revoked")
        (notes / "note.txt").unlink()
        (notes / "note.txt").symlink_to(outside / "secret")
        return real(relative, before_io=before_io)

    monkeypatch.setattr(runtime_module, "plugin_file_read", wrapped)
    with pytest.raises(RuntimeError, match="permission_denied") as caught:
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert SECRET not in str(caught.value)


def test_oversized_file_is_refused(runtime: SprawlLightClientRuntime, desk: Path) -> None:
    notes = desk / "notes"
    notes.mkdir()
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "write"}]},
    )
    with pytest.raises(RuntimeError, match="file_too_large"):
        _act(runtime, "files.write", root="notes", path="big.bin", body="x" * (1024 * 1024 + 1))
    assert not (notes / "big.bin").exists()
    marker = b"MARKER-FILE-BODY"
    (notes / "big.bin").write_bytes(marker + b"x" * (1024 * 1024))
    with pytest.raises(RuntimeError, match="file_too_large") as caught:
        _act(runtime, "files.read", root="notes", path="big.bin")
    assert b"MARKER-FILE-BODY".decode() not in str(caught.value)


def test_emergency_disable_and_uninstall_drop_the_scope(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text(SECRET)
    runtime.set_plugin_file_scope(
        plugin_id=PLUGIN_ID,
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "read"}]},
    )
    runtime.emergency_disable_plugin(plugin_id=PLUGIN_ID, reason="stop")
    with runtime._connect(runtime.paths.state_db) as conn:
        disabled = conn.execute(
            "SELECT COUNT(*) FROM plugin_file_scopes WHERE plugin_id = ?",
            (PLUGIN_ID,),
        ).fetchone()[0]
    assert disabled == 0
    with pytest.raises(RuntimeError) as caught:
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert SECRET not in str(caught.value)

    _install(runtime, "other-plugin")
    runtime.set_plugin_file_scope(
        plugin_id="other-plugin",
        scope={"roots": [{"name": "notes", "path": str(notes), "access": "read"}]},
    )
    runtime.uninstall_plugin(plugin_id="other-plugin")
    with runtime._connect(runtime.paths.state_db) as conn:
        removed = conn.execute(
            "SELECT COUNT(*) FROM plugin_file_scopes WHERE plugin_id = ?",
            ("other-plugin",),
        ).fetchone()[0]
    assert removed == 0
