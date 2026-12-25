from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import sprawl_light_client_runtime as runtime_module
from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_plugin_standing import StandingGrantDenied, load_standing_grant


PLUGIN_ID = "gate"
NEIGHBOR_ID = "neighbor"
SECRET = "do-not-return-this"


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Standing Probe"',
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
        "permission_requirements": ["files.external", "network.external"],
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
        for permission_id in ("files.external", "network.external"):
            conn.execute(
                """
                INSERT INTO plugin_permission_grants (plugin_id, permission_id, state, updated_at)
                VALUES (?, ?, 'granted', ?)
                """,
                (plugin_id, permission_id, now),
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
    folder = tmp_path.parent / f"standing-grant-{tmp_path.name}"
    folder.mkdir()
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _budget(**overrides: object) -> dict:
    grant = {
        "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "operation_limit": 5,
        "rate_limit": 5,
        "rate_window_seconds": 60,
    }
    grant.update(overrides)
    return grant


def _files(runtime: SprawlLightClientRuntime, plugin_id: str, folder: Path, **overrides: object) -> dict:
    return runtime.set_plugin_standing_grant(
        plugin_id=plugin_id,
        permission_id="files.external",
        grant=_budget(**overrides),
    )


def _scope(runtime: SprawlLightClientRuntime, plugin_id: str, folder: Path) -> None:
    runtime.set_plugin_file_scope(
        plugin_id=plugin_id,
        scope={"roots": [{"name": "notes", "path": str(folder), "access": "write"}]},
    )


def _act(runtime: SprawlLightClientRuntime, action_id: str, **params: object) -> dict:
    return runtime._execute_plugin_host_action(
        plugin_id=PLUGIN_ID,
        action_id=action_id,
        action_params=params,
    )


def test_budget_shape_rejects_a_spending_field_and_a_long_expiry() -> None:
    now = datetime.now(UTC)
    base = _budget()
    with pytest.raises(StandingGrantDenied, match="grant_invalid"):
        load_standing_grant({**base, "spending_limit": 1}, permission_id="files.external", now=now)
    with pytest.raises(StandingGrantDenied, match="grant_invalid"):
        load_standing_grant(
            {**base, "expires_at": (now + timedelta(days=31)).isoformat()},
            permission_id="files.external",
            now=now,
        )
    with pytest.raises(StandingGrantDenied, match="grant_invalid"):
        load_standing_grant(
            {**base, "actions": ["network.fetch"]},
            permission_id="files.external",
            now=now,
        )


def test_repeated_reads_stop_at_the_operation_budget(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text(SECRET)
    _scope(runtime, PLUGIN_ID, notes)
    _files(runtime, PLUGIN_ID, notes, operation_limit=2, rate_limit=5)
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == SECRET
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == SECRET
    with pytest.raises(RuntimeError, match="standing_grant_exhausted") as caught:
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert SECRET not in str(caught.value)
    listed = runtime.list_plugin_standing_grants(plugin_id=PLUGIN_ID)
    rendered = json.dumps(listed)
    assert listed[0]["operations_used"] == 2
    assert str(notes) not in rendered


def test_rate_window_opens_again_after_it_elapses(
    runtime: SprawlLightClientRuntime, desk: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text("pong")
    _scope(runtime, PLUGIN_ID, notes)
    _files(runtime, PLUGIN_ID, notes, operation_limit=4, rate_limit=1, rate_window_seconds=60)
    base = datetime.now(UTC)
    stamps = [
        base.isoformat(),
        (base + timedelta(seconds=10)).isoformat(),
        (base + timedelta(seconds=120)).isoformat(),
    ]
    cursor = {"index": 0}

    def clock() -> str:
        value = stamps[min(cursor["index"], len(stamps) - 1)]
        cursor["index"] += 1
        return value

    monkeypatch.setattr(runtime_module, "_utcnow", clock)
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == "pong"
    with pytest.raises(RuntimeError, match="standing_grant_rate_limited"):
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == "pong"


def test_storage_budget_stops_a_later_write(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    _scope(runtime, PLUGIN_ID, notes)
    _files(runtime, PLUGIN_ID, notes, storage_bytes=4, operation_limit=5, rate_limit=5)
    assert _act(runtime, "files.write", root="notes", path="note.txt", body="abcd")["bytes"] == 4
    with pytest.raises(RuntimeError, match="standing_grant_storage") as caught:
        _act(runtime, "files.write", root="notes", path="note.txt", body="e")
    assert "abcd" not in str(caught.value)
    assert (notes / "note.txt").read_text() == "abcd"


def test_expired_grant_does_not_read(
    runtime: SprawlLightClientRuntime, desk: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text(SECRET)
    _scope(runtime, PLUGIN_ID, notes)
    _files(runtime, PLUGIN_ID, notes)
    later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    monkeypatch.setattr(runtime_module, "_utcnow", lambda: later)
    with pytest.raises(RuntimeError, match="standing_grant_expired") as caught:
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert SECRET not in str(caught.value)
    assert (notes / "note.txt").read_text() == SECRET


def test_narrow_actions_reject_a_write(runtime: SprawlLightClientRuntime, desk: Path) -> None:
    notes = desk / "notes"
    notes.mkdir()
    _scope(runtime, PLUGIN_ID, notes)
    stored = _files(runtime, PLUGIN_ID, notes, actions=["files.read", "files.list"])
    assert stored["actions"] == ["files.list", "files.read"]
    with pytest.raises(RuntimeError, match="standing_grant_scope"):
        _act(runtime, "files.write", root="notes", path="note.txt", body="x")
    assert not (notes / "note.txt").exists()


def test_plugin_cannot_raise_or_set_the_grant(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text("keep")
    _scope(runtime, PLUGIN_ID, notes)
    _files(runtime, PLUGIN_ID, notes, operation_limit=1, rate_limit=2)
    with pytest.raises(RuntimeError, match="request_rejected"):
        _act(
            runtime,
            "files.read",
            root="notes",
            path="note.txt",
            operation_limit=50,
            expires_at=(datetime.now(UTC) + timedelta(days=10)).isoformat(),
        )
    with pytest.raises(RuntimeError, match="standing_grant_denied"):
        _act(runtime, "standing.grant", permission_id="files.external", operation_limit=50)
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == "keep"
    with pytest.raises(RuntimeError, match="standing_grant_exhausted"):
        _act(runtime, "files.read", root="notes", path="note.txt")
    listed = runtime.list_plugin_standing_grants(plugin_id=PLUGIN_ID)[0]
    assert listed["operation_limit"] == 1
    assert listed["operations_used"] == 1


def test_revoked_grant_blocks_until_the_owner_sets_another(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    notes.mkdir()
    (notes / "note.txt").write_text(SECRET)
    _scope(runtime, PLUGIN_ID, notes)
    _files(runtime, PLUGIN_ID, notes, operation_limit=3)
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == SECRET
    revoked = runtime.revoke_plugin_standing_grant(
        plugin_id=PLUGIN_ID,
        permission_id="files.external",
    )
    assert revoked["state"] == "revoked"
    with pytest.raises(RuntimeError, match="standing_grant_revoked") as caught:
        _act(runtime, "files.read", root="notes", path="note.txt")
    assert SECRET not in str(caught.value)
    replaced = _files(runtime, PLUGIN_ID, notes, operation_limit=3)
    assert replaced["state"] == "active"
    assert replaced["operations_used"] == 0
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == SECRET


def test_standing_grant_does_not_grant_the_permission(
    runtime: SprawlLightClientRuntime,
) -> None:
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            UPDATE plugin_permission_grants
            SET state = 'requested'
            WHERE plugin_id = ? AND permission_id = 'files.external'
            """,
            (PLUGIN_ID,),
        )
        conn.commit()
    with pytest.raises(RuntimeError, match="permission_denied"):
        runtime.set_plugin_standing_grant(
            plugin_id=PLUGIN_ID,
            permission_id="files.external",
            grant=_budget(),
        )
    with runtime._connect(runtime.paths.state_db) as conn:
        state = conn.execute(
            """
            SELECT state FROM plugin_permission_grants
            WHERE plugin_id = ? AND permission_id = 'files.external'
            """,
            (PLUGIN_ID,),
        ).fetchone()[0]
    assert state == "requested"
    assert runtime.list_plugin_standing_grants(plugin_id=PLUGIN_ID) == []


def test_neighbor_budget_is_not_spent_by_the_other_plugin(
    runtime: SprawlLightClientRuntime, desk: Path
) -> None:
    notes = desk / "notes"
    other = desk / "other"
    notes.mkdir()
    other.mkdir()
    (notes / "note.txt").write_text("ours")
    (other / "note.txt").write_text("theirs")
    _scope(runtime, PLUGIN_ID, notes)
    _scope(runtime, NEIGHBOR_ID, other)
    _files(runtime, PLUGIN_ID, notes, operation_limit=1, rate_limit=1)
    _files(runtime, NEIGHBOR_ID, other, operation_limit=1, rate_limit=1)
    assert _act(runtime, "files.read", root="notes", path="note.txt")["body"] == "ours"
    with pytest.raises(RuntimeError, match="standing_grant_exhausted"):
        _act(runtime, "files.read", root="notes", path="note.txt")
    neighbor = runtime._execute_plugin_host_action(
        plugin_id=NEIGHBOR_ID,
        action_id="files.read",
        action_params={"root": "notes", "path": "note.txt"},
    )
    assert neighbor["body"] == "theirs"
    ours = runtime.list_plugin_standing_grants(plugin_id=PLUGIN_ID)[0]
    theirs = runtime.list_plugin_standing_grants(plugin_id=NEIGHBOR_ID)[0]
    assert ours["operations_used"] == 1
    assert theirs["operations_used"] == 1
