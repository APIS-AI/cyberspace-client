from __future__ import annotations

import json
import stat
import tarfile
import zipfile
from pathlib import Path

import pytest

import sprawl_light_client_runtime as runtime_module
from sprawl_agent_command_executor import SprawlAgentCommandExecutor
from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_plugin_package import PluginPackageError, dependency_identity, package_digest, safe_extract_archive
from sprawl_plugin_sandbox import PluginSandboxError, PluginSandboxRunner


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Package Probe"',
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


def _contract(mode: str = "manifest_only") -> dict:
    execution: dict = {"mode": mode}
    if mode == "subprocess_json_pipe":
        execution.update(
            {
                "host_api_transport": "stdio_json",
                "network_access": "none",
                "filesystem_write_scope": "plugin_data",
                "runtime": "python",
                "entrypoint": "main.py",
                "timeout_seconds": 15,
            }
        )
    return {
        "sandbox_required": True,
        "filesystem_access": "plugin_only",
        "interop_mode": "engine_pipes_only",
        "host_api_access": "declared_only",
        "storage": {"scope": "plugin", "kind": "none"},
        "execution": execution,
    }


def _write_package(
    root: Path,
    *,
    plugin_id: str,
    version: str,
    permissions: list,
    body: str = "print('ok')\n",
    install: dict | None = None,
    install_command: str | None = None,
    mode: str = "manifest_only",
    dependencies: list | None = None,
    dependency_key: str = "plugin_dependencies",
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "plugin_id": plugin_id,
        "version": version,
        "permission_requirements": permissions,
        "runtime_contract": _contract(mode),
    }
    if dependencies is not None:
        manifest[dependency_key] = dependencies
    if install is not None:
        manifest["install"] = install
    if install_command is not None:
        manifest["install_command"] = install_command
    (root / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "main.py").write_text(body, encoding="utf-8")


def _states(result: dict) -> dict[str, str]:
    return {
        str(item["permission_id"]): str(item["state"])
        for item in result["permissions"]
    }


def _grant_row(runtime: SprawlLightClientRuntime, plugin_id: str, permission_id: str) -> tuple[str, str]:
    with runtime._connect(runtime.paths.state_db) as conn:
        row = conn.execute(
            """
            SELECT state, package_digest
            FROM plugin_permission_grants
            WHERE plugin_id = ? AND permission_id = ?
            """,
            (plugin_id, permission_id),
        ).fetchone()
    assert row is not None
    return str(row["state"]), str(row["package_digest"] or "")


def _zip(path: Path, members: list[tuple[str, bytes, int | None]]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload, mode in members:
            info = zipfile.ZipInfo(name)
            if mode is not None:
                info.external_attr = mode << 16
            archive.writestr(info, payload)


def test_archive_rejects_path_escape_symlink_and_link_parent(tmp_path: Path) -> None:
    slipped = tmp_path / "slipped.zip"
    _zip(slipped, [("../pwned.txt", b"no", None)])
    dest = tmp_path / "extracted"
    with pytest.raises(PluginPackageError, match="archive_path_rejected"):
        safe_extract_archive(slipped, dest)
    assert not dest.exists()
    assert not list(tmp_path.rglob("pwned.txt"))

    linked = tmp_path / "linked.tar"
    with tarfile.open(linked, "w") as archive:
        info = tarfile.TarInfo("escape")
        info.type = tarfile.SYMTYPE
        info.linkname = "/tmp/outside-plugin"
        archive.addfile(info)
    with pytest.raises(PluginPackageError, match="archive_link_rejected"):
        safe_extract_archive(linked, tmp_path / "from-tar")

    outside = tmp_path / "outside"
    outside.mkdir()
    parent = tmp_path / "via-link"
    parent.symlink_to(outside, target_is_directory=True)
    plain = tmp_path / "plain.zip"
    _zip(plain, [("plugin.json", b"{}", None)])
    with pytest.raises(PluginPackageError, match="archive_link_rejected"):
        safe_extract_archive(plain, parent / "pkg")
    assert not list(outside.rglob("plugin.json"))


def test_install_rejects_a_hostile_archive_and_a_host_install_command(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    calls: list[object] = []

    def _refuse(*_args, **_kwargs):
        calls.append("run")
        raise AssertionError("host process started")

    try:
        archive = tmp_path / "escape.zip"
        _zip(
            archive,
            [
                ("../../pwned.txt", b"no", None),
                ("escape", b"/tmp/secret", (stat.S_IFLNK | 0o777)),
            ],
        )
        with pytest.raises(RuntimeError, match="archive_path_rejected|archive_link_rejected"):
            runtime.install_plugin_package(plugin_id="keeper", archive_path=str(archive))
        assert calls == []
        assert not list(tmp_path.rglob("pwned.txt"))
        assert not (runtime.paths.plugins_installed_dir / "keeper").exists()

        source = tmp_path / "host-install"
        _write_package(
            source,
            plugin_id="keeper",
            version="1",
            permissions=["identity.self"],
            install_command="python evil.py",
        )
        with pytest.raises(RuntimeError, match="install_script_unsandboxed"):
            runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert not (runtime.paths.plugins_installed_dir / "keeper").exists()
    finally:
        runtime.close()


def test_install_script_runs_only_in_the_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = _runtime(tmp_path)
    commands: list[list[str]] = []

    def _record(self: PluginSandboxRunner) -> None:
        command = self._command()
        commands.append(command)
        if command[0] != "bwrap":
            raise AssertionError(command[0])

    monkeypatch.setattr(runtime_module, "bubblewrap_available", lambda: True)
    monkeypatch.setattr(PluginSandboxRunner, "run_bounded", _record)
    source = tmp_path / "hooked"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=["identity.self"],
        install={"mode": "subprocess_json_pipe", "entrypoint": "main.py", "timeout_seconds": 5},
    )
    try:
        installed = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert installed["install_script"] == "sandboxed"
        assert commands and commands[0][0] == "bwrap"
        assert "/plugin/main.py" in commands[0]
        assert "--unshare-net" in commands[0]

        monkeypatch.setattr(
            PluginSandboxRunner,
            "run_bounded",
            lambda self: (_ for _ in ()).throw(PluginSandboxError("plugin_sandbox_unavailable")),
        )
        failed = tmp_path / "failed-hook"
        _write_package(
            failed,
            plugin_id="other",
            version="1",
            permissions=["identity.self"],
            install={"mode": "subprocess_json_pipe", "entrypoint": "main.py"},
        )
        with pytest.raises(RuntimeError, match="plugin_sandbox_unavailable"):
            runtime.install_plugin_package(plugin_id="other", source_dir=str(failed))
        assert not (runtime.paths.plugins_installed_dir / "other").exists()
    finally:
        runtime.close()


def test_package_replacement_does_not_keep_or_expand_grants(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    first = tmp_path / "v1"
    second = tmp_path / "v2"
    _write_package(
        first,
        plugin_id="keeper",
        version="1",
        permissions=[
            {"permission_id": "identity.self", "grant_mode": "default"},
            {"permission_id": "room.join_request_decide", "grant_mode": "default"},
        ],
        body="print('v1')\n",
    )
    try:
        installed = SprawlAgentCommandExecutor(runtime).execute(
            "install_plugin_package",
            {"plugin_id": "keeper", "source_dir": str(first)},
        )
        assert installed["status"] == "installed"
        assert installed["install_script"] == "none"
        assert _states(installed) == {
            "identity.self": "granted",
            "room.join_request_decide": "requested",
        }
        with pytest.raises(RuntimeError, match="plugin_permissions_required"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="room.join_request_decide",
            state="granted",
        )
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        data_file = runtime.paths.plugins_installed_dir / "keeper" / "data" / "keep.txt"
        data_file.write_text("kept", encoding="utf-8")
        approved = str(installed["package_digest"])
        assert _grant_row(runtime, "keeper", "identity.self") == ("granted", approved)

        _write_package(
            second,
            plugin_id="keeper",
            version="2",
            permissions=[
                "identity.self",
                "room.join_request_decide",
                "relay.bypass",
            ],
            body="print('v2')\n",
        )
        replaced = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(second))
        assert replaced["replaced"] is True
        assert replaced["status"] == "disabled"
        assert replaced["package_digest"] != approved
        assert _states(replaced) == {
            "identity.self": "requested",
            "room.join_request_decide": "requested",
            "relay.bypass": "requested",
        }
        assert data_file.read_text(encoding="utf-8") == "kept"
        assert _grant_row(runtime, "keeper", "identity.self") == ("granted", approved)
        with pytest.raises(RuntimeError, match="plugin_permissions_required"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        for permission_id in ("identity.self", "room.join_request_decide"):
            runtime.set_plugin_permission_state(
                plugin_id="keeper",
                permission_id=permission_id,
                state="granted",
            )
        with pytest.raises(RuntimeError, match="plugin_permissions_required:keeper:relay.bypass"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="relay.bypass",
            state="granted",
        )
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        assert _grant_row(runtime, "keeper", "identity.self")[1] == replaced["package_digest"]

        main = runtime.paths.plugins_installed_dir / "keeper" / "main.py"
        main.write_text("print('tampered')\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="plugin_package_changed"):
            runtime._execute_plugin_host_action(
                plugin_id="keeper",
                action_id="room.allow_join",
                action_params={},
                default_room_id="room-a",
                default_join_request_id="join-1",
            )
        with pytest.raises(RuntimeError, match="plugin_package_changed"):
            runtime.set_plugin_permission_state(
                plugin_id="keeper",
                permission_id="relay.bypass",
                state="granted",
            )
        listed = next(item for item in runtime.list_plugins() if item["plugin_id"] == "keeper")
        assert listed["package_changed"] is True
        assert {item["permission_id"]: item["state"] for item in listed["permissions"]}[
            "relay.bypass"
        ] == "requested"
    finally:
        runtime.close()


def test_manifest_refresh_keeps_the_package_and_stops_a_new_permission(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "v1"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=["identity.self"],
    )
    try:
        runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        runtime._save_manifest({"node": {"display_name": "n"}, "plugins": [], "features": []})
        kept = next(item for item in runtime.list_plugins() if item["plugin_id"] == "keeper")
        assert kept["status"] == "enabled"
        assert kept["package_digest"]

        expanded = json.loads((source / "plugin.json").read_text(encoding="utf-8"))
        expanded["permission_requirements"] = ["identity.self", "relay.bypass"]
        manifest_path = runtime.paths.plugins_manifests_dir / "keeper.json"
        manifest_path.write_text(json.dumps(expanded), encoding="utf-8")
        runtime._save_manifest({"node": {"display_name": "n"}, "plugins": [], "features": []})
        changed = next(item for item in runtime.list_plugins() if item["plugin_id"] == "keeper")
        assert changed["status"] == "disabled"
        states = {item["permission_id"]: item["state"] for item in changed["permissions"]}
        assert states["relay.bypass"] == "requested"
        assert states["identity.self"] != "granted"
    finally:
        runtime.close()


def test_install_entrypoint_cannot_leave_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = _runtime(tmp_path)
    calls: list[str] = []

    def _refuse(*_args, **_kwargs):
        calls.append("run")
        raise AssertionError("host process started")

    monkeypatch.setattr(runtime_module, "bubblewrap_available", lambda: True)
    monkeypatch.setattr(PluginSandboxRunner, "run_bounded", _refuse)
    source = tmp_path / "escape-hook"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=["identity.self"],
        install={"mode": "subprocess_json_pipe", "entrypoint": "../evil.py"},
    )
    try:
        with pytest.raises(RuntimeError, match="entrypoint_path_escape"):
            runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        absolute = tmp_path / "absolute-hook"
        _write_package(
            absolute,
            plugin_id="keeper",
            version="1",
            permissions=["identity.self"],
            install={"mode": "subprocess_json_pipe", "entrypoint": "/tmp/evil.py"},
        )
        with pytest.raises(RuntimeError, match="entrypoint_must_be_relative"):
            runtime.install_plugin_package(plugin_id="keeper", source_dir=str(absolute))
        assert calls == []
        assert not (runtime.paths.plugins_installed_dir / "keeper").exists()
    finally:
        runtime.close()


def test_directory_install_rejects_an_escaping_symlink(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "linked"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=["identity.self"],
    )
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (source / "hook.py").symlink_to(outside)
    try:
        with pytest.raises(RuntimeError, match="archive_link_rejected"):
            runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert not (runtime.paths.plugins_installed_dir / "keeper").exists()
        assert outside.read_text(encoding="utf-8") == "secret"
    finally:
        runtime.close()


def test_archive_rejects_a_compressed_member_over_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sprawl_plugin_package.MAX_PACKAGE_BYTES", 1024)
    archive = tmp_path / "bomb.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as handle:
        handle.writestr("plugin.json", b"{}")
        handle.writestr("blob.bin", b"\0" * 200_000)
    assert archive.stat().st_size <= 1024
    dest = tmp_path / "extracted"
    with pytest.raises(PluginPackageError, match="archive_too_large"):
        safe_extract_archive(archive, dest)
    assert not dest.exists()
    assert not list(tmp_path.rglob("blob.bin"))


def _listed(runtime: SprawlLightClientRuntime, plugin_id: str) -> dict:
    matches = [item for item in runtime.list_plugins() if item["plugin_id"] == plugin_id]
    assert matches
    return matches[0]


def test_uninstall_removes_data_credentials_and_authority(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "v1"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=[
            {"permission_id": "identity.self", "grant_mode": "default"},
            "room.join_request_decide",
        ],
    )
    try:
        installed = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="room.join_request_decide",
            state="granted",
        )
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        root = runtime.paths.plugins_installed_dir / "keeper"
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "credentials.json").write_text('{"token":"secret"}', encoding="utf-8")
        shared = runtime.paths.plugins_data_dir / "keeper"
        shared.mkdir(parents=True, exist_ok=True)
        (shared / "token").write_text("secret", encoding="utf-8")
        backup = runtime.paths.plugins_installed_dir.parent / "backups" / "keeper"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "credentials.json").write_text("secret", encoding="utf-8")
        outside = tmp_path / "outside-data"
        outside.mkdir()
        (outside / "cred.txt").write_text("keep", encoding="utf-8")
        (root / "escape").symlink_to(outside / "cred.txt")
        now = "2026-09-28T00:00:00+00:00"
        with runtime._connect(runtime.paths.state_db) as conn:
            conn.execute(
                """
                INSERT INTO plugin_delegations (
                    delegation_id, grantee_plugin_id, grantor_plugin_id, permission_id,
                    action_id, state, provenance, grantor_epoch, grantee_epoch,
                    created_at, updated_at
                ) VALUES ('del-1', 'other', 'keeper', 'room.join_request_decide',
                          'room.allow_join', 'active', 'owner', 0, 0, ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO plugin_effect_attempts (
                    attempt_id, plugin_id, action_id, idempotency_key, state,
                    result_json, created_at, updated_at
                ) VALUES ('attempt-1', 'keeper', 'room.allow_join', 'key-1', 'started',
                          '{"token":"secret"}', ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO room_plugin_assignments (room_id, signal_name, plugin_id, updated_at)
                VALUES ('room-1', 'join', 'keeper', ?)
                """,
                (now,),
            )
            conn.commit()
        removed = runtime.uninstall_plugin(plugin_id="keeper", retain_data=False)
        assert removed["status"] == "removed"
        assert removed["authority_epoch"] == 1
        assert removed["data_retained"] is False
        assert removed["grants_removed"] >= 1
        assert removed["delegations_revoked"] == 1
        assert removed["credential_files_removed"] >= 1
        assert not root.exists()
        assert not shared.exists()
        assert not backup.exists()
        assert not (runtime.paths.plugins_installed_dir.parent / "retained" / "keeper").exists()
        assert (outside / "cred.txt").read_text(encoding="utf-8") == "keep"
        assert runtime._plugin_removed("keeper")
        assert int(runtime._plugin_epoch_file("keeper").read_text(encoding="utf-8")) == 1
        with runtime._connect(runtime.paths.state_db) as conn:
            assert conn.execute(
                "SELECT 1 FROM plugin_permission_grants WHERE plugin_id = 'keeper'"
            ).fetchone() is None
            assert conn.execute(
                "SELECT state FROM plugin_delegations WHERE delegation_id = 'del-1'"
            ).fetchone()["state"] == "revoked"
            assert conn.execute(
                "SELECT 1 FROM plugin_effect_attempts WHERE plugin_id = 'keeper'"
            ).fetchone() is None
            assert conn.execute(
                "SELECT 1 FROM room_plugin_assignments WHERE plugin_id = 'keeper'"
            ).fetchone() is None
            assert conn.execute(
                "SELECT 1 FROM plugin_status WHERE plugin_id = 'keeper'"
            ).fetchone() is None
        with pytest.raises(RuntimeError, match="plugin_removed"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        with pytest.raises(RuntimeError, match="plugin_removed"):
            runtime.set_plugin_permission_state(
                plugin_id="keeper",
                permission_id="identity.self",
                state="granted",
            )
        assert runtime._active_plugin_delegation(
            grantee_plugin_id="other",
            grantor_plugin_id="keeper",
            action_id="room.allow_join",
        ) is None

        restored = tmp_path / "restored-keeper"
        _write_package(
            restored,
            plugin_id="keeper",
            version="1",
            permissions=["identity.self", "room.join_request_decide"],
        )
        (restored / "data").mkdir()
        (restored / "data" / "credentials.json").write_text('{"token":"secret"}', encoding="utf-8")
        import shutil

        shutil.copytree(restored, root)
        with runtime._connect(runtime.paths.state_db) as conn:
            conn.execute(
                """
                INSERT INTO plugin_status (
                    plugin_id, source, status, required, manifest_json, package_digest, updated_at
                ) VALUES ('keeper', 'package', 'enabled', 0, ?, ?, ?)
                """,
                ((source / "plugin.json").read_text(encoding="utf-8"), installed["package_digest"], now),
            )
            conn.execute(
                """
                INSERT INTO plugin_permission_grants (
                    plugin_id, permission_id, state, package_digest, authority_epoch, updated_at
                ) VALUES ('keeper', 'identity.self', 'granted', ?, 0, ?)
                """,
                (installed["package_digest"], now),
            )
            conn.commit()
        listed = _listed(runtime, "keeper")
        assert listed["status"] == "removed"
        assert _states(listed)["identity.self"] == "requested"
        runtime._save_manifest({"node": {"display_name": "n"}, "plugins": [], "features": []})
        assert conn_absent(runtime, "SELECT 1 FROM plugin_status WHERE plugin_id = 'keeper'")
        assert not any(item["plugin_id"] == "keeper" for item in runtime.list_plugins())
    finally:
        runtime.close()


def conn_absent(runtime: SprawlLightClientRuntime, sql: str) -> bool:
    with runtime._connect(runtime.paths.state_db) as conn:
        return conn.execute(sql).fetchone() is None


def test_reinstall_does_not_recover_old_authority_or_credentials(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "v1"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=[
            {"permission_id": "identity.self", "grant_mode": "default"},
            "room.join_request_decide",
        ],
    )
    try:
        installed = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="room.join_request_decide",
            state="granted",
        )
        root = runtime.paths.plugins_installed_dir / "keeper"
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "credentials.json").write_text("secret", encoding="utf-8")
        removed = SprawlAgentCommandExecutor(runtime).execute(
            "uninstall_plugin",
            {"plugin_id": "keeper", "retain_data": "false"},
        )
        assert removed["data_retained"] is False
        assert not (root / "data" / "credentials.json").exists()

        again = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert again["status"] == "installed"
        assert again["replaced"] is False or again["status"] == "installed"
        assert _states(again) == {
            "identity.self": "requested",
            "room.join_request_decide": "requested",
        }
        assert not (root / "data" / "credentials.json").exists()
        assert not runtime._plugin_removed("keeper")
        with runtime._connect(runtime.paths.state_db) as conn:
            row = conn.execute(
                """
                SELECT state, authority_epoch FROM plugin_permission_grants
                WHERE plugin_id = 'keeper' AND permission_id = 'identity.self'
                """
            ).fetchone()
        assert row["state"] == "requested"
        assert int(row["authority_epoch"]) == 1
        with pytest.raises(RuntimeError, match="plugin_permissions_required"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")

        with runtime._connect(runtime.paths.state_db) as conn:
            conn.execute(
                """
                UPDATE plugin_permission_grants
                SET state = 'granted', authority_epoch = 0, package_digest = ?
                WHERE plugin_id = 'keeper'
                """,
                (installed["package_digest"],),
            )
            conn.commit()
        listed = _listed(runtime, "keeper")
        assert _states(listed) == {
            "identity.self": "requested",
            "room.join_request_decide": "requested",
        }
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="identity.self",
            state="granted",
        )
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="room.join_request_decide",
            state="granted",
        )
        granted = _listed(runtime, "keeper")
        assert _states(granted)["identity.self"] == "granted"
        with runtime._connect(runtime.paths.state_db) as conn:
            epoch = conn.execute(
                """
                SELECT authority_epoch FROM plugin_permission_grants
                WHERE plugin_id = 'keeper' AND permission_id = 'identity.self'
                """
            ).fetchone()
        assert int(epoch["authority_epoch"]) == 1
    finally:
        runtime.close()


def test_retained_data_is_not_reinstalled_and_a_later_uninstall_deletes_it(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "v1"
    _write_package(source, plugin_id="keeper", version="1", permissions=["identity.self"])
    try:
        runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        root = runtime.paths.plugins_installed_dir / "keeper"
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "credentials.json").write_text("secret", encoding="utf-8")
        backup = runtime._plugin_backup_dir("keeper")
        backup.mkdir(parents=True)
        (backup / "credentials.json").write_text("backup-secret", encoding="utf-8")
        retained = runtime.uninstall_plugin(plugin_id="keeper", retain_data=True)
        assert retained["data_retained"] is True
        kept = Path(retained["retained_path"])
        assert (kept / "data" / "credentials.json").read_text(encoding="utf-8") == "secret"
        assert (kept / "backups" / "credentials.json").read_text(encoding="utf-8") == "backup-secret"
        assert not root.exists()
        assert not backup.exists()

        runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert not (root / "data" / "credentials.json").exists()
        assert (kept / "data" / "credentials.json").read_text(encoding="utf-8") == "secret"
        assert _states(_listed(runtime, "keeper"))["identity.self"] == "requested"

        runtime.uninstall_plugin(plugin_id="keeper", retain_data=False)
        assert not kept.exists()
        assert not root.exists()
    finally:
        runtime.close()


def test_restored_database_does_not_recover_plugin_authority(tmp_path: Path) -> None:
    import shutil

    runtime = _runtime(tmp_path)
    source = tmp_path / "v1"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=[{"permission_id": "identity.self", "grant_mode": "default"}],
    )
    state_db = None
    tree_backup = tmp_path / "tree-backup"
    db_backup = tmp_path / "state-backup.sqlite"
    try:
        installed = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        root = runtime.paths.plugins_installed_dir / "keeper"
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "data" / "credentials.json").write_text("secret", encoding="utf-8")
        shutil.copytree(root, tree_backup)
        state_db = runtime.paths.state_db
        runtime.close()
        shutil.copy(state_db, db_backup)
        runtime = _runtime(tmp_path)
        runtime.uninstall_plugin(plugin_id="keeper", retain_data=False)
        assert int(runtime._plugin_epoch_file("keeper").read_text(encoding="utf-8")) == 1
        runtime.close()
        state_db.unlink()
        shutil.copy(db_backup, state_db)
        if root.exists():
            shutil.rmtree(root)
        shutil.copytree(tree_backup, root)
        runtime = _runtime(tmp_path)
        listed = _listed(runtime, "keeper")
        assert listed["status"] == "enabled"
        assert _states(listed)["identity.self"] == "requested"
        assert (root / "data" / "credentials.json").read_text(encoding="utf-8") == "secret"
        with pytest.raises(RuntimeError, match="plugin_permissions_required"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        assert installed["package_digest"]
    finally:
        runtime.close()


def test_dependency_identity_uses_either_key_and_rejects_a_bad_entry() -> None:
    base = {
        "plugin_id": "keeper",
        "version": "1",
        "permission_requirements": ["identity.self"],
    }
    named = {**base, "plugin_dependencies": ["other"]}
    aliased = {**base, "dependencies": ["other"]}
    assert dependency_identity(named) == ["other"]
    assert dependency_identity(aliased) == ["other"]
    assert package_digest(named, None) == package_digest(aliased, None)
    both = {
        **base,
        "plugin_dependencies": ["zeta"],
        "dependencies": [{"plugin_id": "alpha", "version": "2"}],
    }
    assert dependency_identity(both) == ["alpha@2", "zeta"]
    versioned = {
        **base,
        "plugin_dependencies": [
            {"plugin_id": "other", "version": "1", "version_requirement": ">=1"}
        ],
    }
    assert dependency_identity(versioned) == ["other@1#>=1"]
    assert package_digest(named, None) != package_digest(versioned, None)
    with pytest.raises(PluginPackageError, match="plugin_dependency_invalid"):
        dependency_identity({**base, "dependencies": "other"})
    with pytest.raises(PluginPackageError, match="plugin_dependency_invalid"):
        dependency_identity({**base, "plugin_dependencies": [{"version": "1"}]})


def test_prompt_permission_stays_a_prompt_when_the_package_says_default(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "v1"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=[
            {"permission_id": "identity.self", "grant_mode": "default"},
            {"permission_id": "relay.bypass", "grant_mode": "default"},
        ],
    )
    try:
        installed = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert _states(installed) == {
            "identity.self": "granted",
            "relay.bypass": "requested",
        }
        modes = {item["permission_id"]: item["grant_mode"] for item in installed["permissions"]}
        assert modes["identity.self"] == "default"
        assert modes["relay.bypass"] == "prompt"
    finally:
        runtime.close()


def test_package_dependency_change_does_not_keep_or_copy_grants(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    first = tmp_path / "v1"
    second = tmp_path / "v2"
    other = tmp_path / "other"
    _write_package(other, plugin_id="other", version="1", permissions=["relay.bypass"])
    _write_package(
        first,
        plugin_id="keeper",
        version="1",
        permissions=["identity.self", "room.join_request_decide"],
    )
    try:
        runtime.install_plugin_package(plugin_id="other", source_dir=str(other))
        runtime.set_plugin_permission_state(
            plugin_id="other",
            permission_id="relay.bypass",
            state="granted",
        )
        installed = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(first))
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="room.join_request_decide",
            state="granted",
        )
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        _write_package(
            second,
            plugin_id="keeper",
            version="1",
            permissions=["identity.self", "room.join_request_decide"],
            dependencies=["other"],
        )
        replaced = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(second))
        assert replaced["status"] == "disabled"
        assert replaced["package_digest"] != installed["package_digest"]
        assert _states(replaced) == {
            "identity.self": "requested",
            "room.join_request_decide": "requested",
        }
        with pytest.raises(RuntimeError, match="plugin_permissions_required"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        assert _states(_listed(runtime, "other"))["relay.bypass"] == "granted"

        versioned = tmp_path / "v3"
        _write_package(
            versioned,
            plugin_id="keeper",
            version="1",
            permissions=["identity.self"],
            dependencies=[{"plugin_id": "other", "version": "1"}],
        )
        runtime.install_plugin_package(plugin_id="keeper", source_dir=str(versioned))
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="identity.self",
            state="granted",
        )
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        _write_package(
            tmp_path / "v4",
            plugin_id="keeper",
            version="1",
            permissions=["identity.self"],
            dependencies=[{"plugin_id": "other", "version": "2"}],
        )
        bumped = runtime.install_plugin_package(plugin_id="keeper", source_dir=str(tmp_path / "v4"))
        assert bumped["status"] == "disabled"
        assert _states(bumped)["identity.self"] == "requested"
    finally:
        runtime.close()


def _publish_local(
    runtime: SprawlLightClientRuntime,
    plugin_id: str,
    permissions: list,
    dependencies: list | None = None,
) -> dict:
    manifest: dict = {
        "plugin_id": plugin_id,
        "version": "1",
        "permission_requirements": permissions,
        "runtime_contract": _contract(),
    }
    if dependencies is not None:
        manifest["plugin_dependencies"] = dependencies
    path = runtime.paths.plugins_manifests_dir / f"{plugin_id}.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    runtime._save_manifest({"node": {"display_name": "n"}, "plugins": [], "features": []})
    return _listed(runtime, plugin_id)


def test_local_update_cannot_grow_permissions_or_dependencies(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        first = _publish_local(runtime, "keeper", ["identity.self"])
        assert first["status"] == "discovered"
        assert _states(first)["identity.self"] == "granted"
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        changed = _publish_local(
            runtime,
            "keeper",
            ["identity.self", "relay.bypass"],
            dependencies=["other"],
        )
        assert changed["status"] == "disabled"
        assert _states(changed) == {
            "identity.self": "requested",
            "relay.bypass": "requested",
        }
        with pytest.raises(RuntimeError, match="plugin_permissions_required"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="relay.bypass",
            state="denied",
        )
        again = _publish_local(
            runtime,
            "keeper",
            ["identity.self", "relay.bypass"],
            dependencies=["other", "extra"],
        )
        assert again["status"] == "disabled"
        assert _states(again)["identity.self"] == "requested"
        assert _states(again)["relay.bypass"] == "denied"
    finally:
        runtime.close()


def test_looser_grant_mode_does_not_become_a_grant(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _publish_local(
            runtime,
            "keeper",
            [
                {"permission_id": "identity.self", "grant_mode": "prompt", "required": False},
                {
                    "permission_id": "datapipes.rooms.read",
                    "grant_mode": "prompt",
                    "required": False,
                },
            ],
        )
        runtime.set_plugin_permission_state(
            plugin_id="keeper",
            permission_id="datapipes.rooms.read",
            state="granted",
        )
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        changed = _publish_local(
            runtime,
            "keeper",
            [
                {"permission_id": "identity.self", "grant_mode": "default", "required": False},
                "datapipes.rooms.read",
            ],
        )
        assert changed["status"] == "enabled"
        assert _states(changed)["identity.self"] == "requested"
        assert _states(changed)["datapipes.rooms.read"] == "granted"
    finally:
        runtime.close()


def test_invalid_dependency_does_not_install_or_enable(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = tmp_path / "bad"
    _write_package(
        source,
        plugin_id="keeper",
        version="1",
        permissions=["identity.self"],
        dependencies="other",
    )
    try:
        with pytest.raises(RuntimeError, match="plugin_dependency_invalid"):
            runtime.install_plugin_package(plugin_id="keeper", source_dir=str(source))
        assert not (runtime.paths.plugins_installed_dir / "keeper").exists()
        _publish_local(runtime, "keeper", ["identity.self"])
        runtime.set_plugin_status(plugin_id="keeper", status="enabled")
        manifest = {
            "plugin_id": "keeper",
            "version": "1",
            "permission_requirements": ["identity.self"],
            "plugin_dependencies": "other",
            "runtime_contract": _contract(),
        }
        path = runtime.paths.plugins_manifests_dir / "keeper.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        runtime._save_manifest({"node": {"display_name": "n"}, "plugins": [], "features": []})
        listed = _listed(runtime, "keeper")
        assert listed["status"] == "disabled"
        assert _states(listed)["identity.self"] == "requested"
        with pytest.raises(RuntimeError, match="plugin_dependency_invalid"):
            runtime.set_plugin_status(plugin_id="keeper", status="enabled")
    finally:
        runtime.close()
