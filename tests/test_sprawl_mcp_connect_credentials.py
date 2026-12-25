from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_agent_mcp_server as mcp_server
from sprawl_local_auth import LocalAuthority, profile_id


def _authenticated_config(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("[client]\n")
    token = LocalAuthority(path).provision()
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", token)
    return mcp_server.McpServerConfig(config_path=path)


def _connect_tool() -> dict:
    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    return tools["cyberspace.connect"]


def test_connect_schema_omits_passphrase_and_recovery_phrase() -> None:
    connect = _connect_tool()
    properties = connect["inputSchema"]["properties"]
    assert "passphrase" not in properties
    assert "recovery_phrase" not in properties
    description = connect["description"]
    assert "passphrase" in description
    assert "recovery phrase" in description
    assert "subscription" not in description.lower()


def test_connect_with_passphrase_does_not_call_runtime(monkeypatch, tmp_path) -> None:
    class _FakeExecutor:
        def execute(self, command: str, payload: dict | None = None) -> dict:
            raise AssertionError(f"connect should not run: {command}")

    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=object(), executor=_FakeExecutor()),
    )
    try:
        mcp_server.call_tool(
            _authenticated_config(tmp_path, monkeypatch),
            "cyberspace.connect",
            {"passphrase": "secret-phrase"},
        )
    except RuntimeError as exc:
        assert str(exc) == "connect_credentials_not_on_this_tool"
    else:
        raise AssertionError("expected connect_credentials_not_on_this_tool")


def test_connect_with_recovery_phrase_does_not_call_runtime(monkeypatch, tmp_path) -> None:
    class _FakeExecutor:
        def execute(self, command: str, payload: dict | None = None) -> dict:
            raise AssertionError(f"connect should not run: {command}")

    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=object(), executor=_FakeExecutor()),
    )
    try:
        mcp_server.call_tool(
            _authenticated_config(tmp_path, monkeypatch),
            "cyberspace.connect",
            {"recovery_phrase": "one two three"},
        )
    except RuntimeError as exc:
        assert str(exc) == "connect_credentials_not_on_this_tool"
    else:
        raise AssertionError("expected connect_credentials_not_on_this_tool")


def test_empty_credentials_still_connect_and_are_not_forwarded(monkeypatch, tmp_path) -> None:
    calls = []

    class _FakeExecutor:
        def execute(self, command: str, payload: dict | None = None) -> dict:
            calls.append((command, payload))
            return {"ok": True}

    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(mcp_server, "_normalize_default_subscriptions", lambda runtime: None)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=object(), executor=_FakeExecutor()),
    )
    result = mcp_server.call_tool(
        _authenticated_config(tmp_path, monkeypatch),
        "cyberspace.connect",
        {"passphrase": "", "recovery_phrase": ""},
    )
    assert calls[0] == ("connect", {})
    assert calls[1] == ("contextgate_envelope", {})
    assert result["structuredContent"] == {"ok": True}


def test_daemon_connect_with_passphrase_does_not_post(monkeypatch, tmp_path) -> None:
    config = _authenticated_config(tmp_path, monkeypatch)
    calls = []

    def fake_request(bound, *, method, path, body=None):
        calls.append((method, path, body))
        raise AssertionError(f"daemon should not be called: {method} {path}")

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda _config: (_ for _ in ()).throw(AssertionError("must not open runtime")),
    )
    try:
        mcp_server.call_tool(config, "cyberspace.connect", {"passphrase": "secret-phrase"})
    except RuntimeError as exc:
        assert str(exc) == "connect_credentials_not_on_this_tool"
    else:
        raise AssertionError("expected connect_credentials_not_on_this_tool")
    assert calls == []


def test_daemon_connect_drops_empty_credentials(monkeypatch, tmp_path) -> None:
    config = _authenticated_config(tmp_path, monkeypatch)
    calls = []

    def fake_request(bound, *, method, path, body=None):
        calls.append((method, path, body))
        if path == "/health":
            return {
                "ok": True,
                "service": "sprawl-agent-client",
                "profile_id": profile_id(bound.config_path),
            }
        if path == "/connect":
            return {"ok": True}
        if path == "/agent/command":
            assert body == {"command": "contextgate_envelope", "payload": {}}
            return {
                "ok": True,
                "result": {
                    "format": "json",
                    "envelope": {
                        "hud": {
                            "fields": {
                                "resident_menu": {
                                    "phase": "logged_in",
                                    "menu": [
                                        {
                                            "tool": "cyberspace.join_room",
                                            "why": "Join Public, a title, or a room id.",
                                        }
                                    ],
                                }
                            }
                        }
                    },
                },
            }
        raise AssertionError(path)

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    result = mcp_server.call_tool(
        config,
        "cyberspace.connect",
        {"passphrase": "", "recovery_phrase": None},
    )
    assert ("POST", "/connect", {}) in calls
    assert all("passphrase" not in (body or {}) and "recovery_phrase" not in (body or {}) for _, _, body in calls)
    assert result["structuredContent"]["joined"] is False
    assert result["structuredContent"]["next_tool"] == "cyberspace.join_room"
    assert result["structuredContent"]["next_args"] == {"room_id": "Public"}
