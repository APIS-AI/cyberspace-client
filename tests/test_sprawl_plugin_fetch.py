from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

import sprawl_light_client_runtime as runtime_module
from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_plugin_network import PluginHttpResult


PLUGIN_ID = "gate"
NEIGHBOR_ID = "neighbor"
SECRET = "s3cret-token-value"


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Fetch Probe"',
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
        "permission_requirements": ["network.external"],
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
            VALUES (?, 'network.external', 'granted', ?)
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
            WHERE plugin_id = ? AND permission_id = 'network.external'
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


class _Script:
    def __init__(self, replies: list[PluginHttpResult]) -> None:
        self.replies = list(replies)
        self.dials: list[object] = []
        self.lookups: list[tuple[str, int]] = []

    def resolve(self, host: str, port: int) -> list[str]:
        self.lookups.append((host, port))
        if host == "api.example.com":
            return ["1.2.3.4"]
        if host == "other.example":
            return ["9.9.9.9"]
        if host == "evil.example":
            return ["127.0.0.1"]
        raise AssertionError(host)

    def transact(self, dial: object) -> PluginHttpResult:
        self.dials.append(dial)
        if not self.replies:
            raise AssertionError("unexpected dial")
        return self.replies.pop(0)


def _patch(monkeypatch: pytest.MonkeyPatch, script: _Script) -> None:
    monkeypatch.setattr(runtime_module, "plugin_resolve", script.resolve)
    monkeypatch.setattr(runtime_module, "plugin_http_transact", script.transact)


def _fetch(runtime: SprawlLightClientRuntime, plugin_id: str, **params: object) -> dict:
    return runtime._execute_plugin_host_action(
        plugin_id=plugin_id,
        action_id="network.fetch",
        action_params=params,
    )


def test_fetch_uses_the_granted_host_and_returns_the_body(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    script = _Script([PluginHttpResult(status=200, body=b"pong")])
    _patch(monkeypatch, script)
    result = _fetch(runtime, PLUGIN_ID, url="https://api.example.com/v1")
    assert result["status"] == 200
    assert result["body"] == "pong"
    assert result["addresses"] == ["1.2.3.4"]
    assert result["hops"] == 1
    assert script.lookups == [("api.example.com", 443)]
    assert len(script.dials) == 1


def test_fetch_refuses_a_name_that_resolves_inside(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["evil.example"]},
    )
    script = _Script([])
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="internal_address"):
        _fetch(runtime, PLUGIN_ID, url="https://evil.example/latest")
    assert script.dials == []


def test_redirect_off_the_grant_does_not_dial(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    script = _Script(
        [
            PluginHttpResult(
                status=302,
                headers=(("Location", "https://other.example/next"),),
                body=b"",
            )
        ]
    )
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="destination_not_granted"):
        _fetch(runtime, PLUGIN_ID, url="https://api.example.com/start")
    assert len(script.dials) == 1
    assert [host for host, _port in script.lookups] == ["api.example.com"]


def test_redirect_to_a_granted_name_checks_the_new_addresses(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com", "evil.example"]},
    )
    script = _Script(
        [
            PluginHttpResult(
                status=302,
                headers=(("Location", "https://evil.example/next"),),
                body=b"",
            )
        ]
    )
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="internal_address"):
        _fetch(runtime, PLUGIN_ID, url="https://api.example.com/start")
    assert [host for host, _port in script.lookups] == ["api.example.com", "evil.example"]
    assert len(script.dials) == 1


def test_internal_target_is_explicit(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    script = _Script([])
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="internal_not_granted"):
        _fetch(runtime, PLUGIN_ID, url="http://10.1.2.3/health")
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"internal_targets": ["10.1.2.3"]},
    )
    script.replies.append(PluginHttpResult(status=204, body=b""))
    result = _fetch(runtime, PLUGIN_ID, url="http://10.1.2.3/health")
    assert result["status"] == 204
    assert result["addresses"] == ["10.1.2.3"]
    assert script.lookups == []


def test_plugin_cannot_name_its_own_destinations(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = _Script([])
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="request_rejected"):
        _fetch(
            runtime,
            PLUGIN_ID,
            url="https://api.example.com/",
            external_hosts=["api.example.com"],
        )
    with pytest.raises(RuntimeError, match="network_scope_denied"):
        _fetch(runtime, PLUGIN_ID, url="https://api.example.com/")
    assert script.dials == []


def test_credential_stays_on_its_host_and_out_of_the_result(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com", "other.example"]},
    )
    issued = runtime.issue_plugin_service_credential(
        plugin_id=PLUGIN_ID,
        destination="api.example.com",
        secret=SECRET,
        label="api",
    )
    assert SECRET not in json.dumps(issued)
    script = _Script(
        [
            PluginHttpResult(
                status=302,
                headers=(("Location", "https://other.example/next"),),
                body=b"",
            ),
            PluginHttpResult(status=200, body=b"token " + SECRET.encode("ascii")),
        ]
    )
    _patch(monkeypatch, script)
    result = _fetch(
        runtime,
        PLUGIN_ID,
        url="https://api.example.com/start",
        credential_id=issued["credential_id"],
        headers={"Authorization": "Bearer plugin-supplied-value", "Accept": "text/plain"},
    )
    rendered = json.dumps(result)
    assert SECRET not in rendered
    assert "plugin-supplied-value" not in rendered
    assert result["body"] == "token [redacted]"
    assert result["hops"] == 2
    first_headers = script.dials[0].headers
    second_headers = script.dials[1].headers
    assert first_headers.count(("Authorization", "Bearer " + SECRET)) == 1
    assert all("plugin-supplied-value" not in value for _name, value in first_headers)
    assert all(name.casefold() != "authorization" for name, _value in second_headers)
    assert ("Accept", "text/plain") in first_headers
    state_db = runtime.paths.state_db.read_bytes()
    assert SECRET.encode("ascii") not in state_db


def test_revoked_credential_does_not_dial(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    issued = runtime.issue_plugin_service_credential(
        plugin_id=PLUGIN_ID,
        destination="api.example.com",
        secret=SECRET,
    )
    runtime.revoke_plugin_service_credential(
        plugin_id=PLUGIN_ID,
        credential_id=issued["credential_id"],
    )
    script = _Script([])
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="credential_denied"):
        _fetch(
            runtime,
            PLUGIN_ID,
            url="https://api.example.com/",
            credential_id=issued["credential_id"],
        )
    assert script.dials == []
    credential_file = runtime.paths.state_db.parent / "plugin_credentials.sqlite"
    assert SECRET.encode("ascii") not in credential_file.read_bytes()


def test_neighbor_cannot_use_the_credential(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    runtime.set_plugin_network_scope(
        plugin_id=NEIGHBOR_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    issued = runtime.issue_plugin_service_credential(
        plugin_id=PLUGIN_ID,
        destination="api.example.com",
        secret=SECRET,
    )
    script = _Script([])
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError, match="credential_denied"):
        _fetch(
            runtime,
            NEIGHBOR_ID,
            url="https://api.example.com/",
            credential_id=issued["credential_id"],
        )
    assert script.dials == []


def test_revoked_permission_stops_the_dial(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    script = _Script([])
    _patch(monkeypatch, script)

    def resolve(host: str, port: int) -> list[str]:
        _grant(runtime, PLUGIN_ID, "revoked")
        return ["1.2.3.4"]

    monkeypatch.setattr(runtime_module, "plugin_resolve", resolve)
    with pytest.raises(RuntimeError, match="permission_denied"):
        _fetch(runtime, PLUGIN_ID, url="https://api.example.com/")
    assert script.dials == []


def test_emergency_disable_wipes_the_secret_and_the_scope(
    runtime: SprawlLightClientRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.set_plugin_network_scope(
        plugin_id=PLUGIN_ID,
        scope={"external_hosts": ["api.example.com"]},
    )
    runtime.issue_plugin_service_credential(
        plugin_id=PLUGIN_ID,
        destination="api.example.com",
        secret=SECRET,
    )
    runtime.emergency_disable_plugin(plugin_id=PLUGIN_ID, reason="stop")
    credential_file = runtime.paths.state_db.parent / "plugin_credentials.sqlite"
    assert SECRET.encode("ascii") not in credential_file.read_bytes()
    mode = stat.S_IMODE(credential_file.stat().st_mode)
    assert mode == 0o600
    script = _Script([])
    _patch(monkeypatch, script)
    with pytest.raises(RuntimeError):
        _fetch(runtime, PLUGIN_ID, url="https://api.example.com/")
    assert script.dials == []
    with runtime._connect(runtime.paths.state_db) as conn:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM plugin_network_scopes WHERE plugin_id = ?",
            (PLUGIN_ID,),
        ).fetchone()[0]
    assert remaining == 0


def test_scope_rejects_a_wide_internal_grant(runtime: SprawlLightClientRuntime) -> None:
    with pytest.raises(RuntimeError, match="grant_invalid"):
        runtime.set_plugin_network_scope(
            plugin_id=PLUGIN_ID,
            scope={"internal_targets": ["0.0.0.0/0"]},
        )
    with pytest.raises(RuntimeError, match="grant_invalid"):
        runtime.set_plugin_network_scope(
            plugin_id=PLUGIN_ID,
            scope={"internal_targets": ["169.254.169.254"]},
        )
