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



def test_view_attachment_on_demand(tmp_path, monkeypatch):
    config = _authenticated_config(tmp_path, monkeypatch)

    def execute(command, payload):
        assert command == "audible"
        return {"items": [{"message_id": "posted", "image_base64": "YWJj"}]}

    context = SimpleNamespace(executor=SimpleNamespace(execute=execute))
    monkeypatch.setattr(mcp_server, "_context_for", lambda _: context)
    monkeypatch.setattr(mcp_server, "_daemon_command", lambda _, cmd, args: execute(cmd, args))
    for daemon in (True, False):
        monkeypatch.setattr(mcp_server, "_daemon_available", lambda _: daemon)
        for size in ("thumb", "medium", "large"):
            result = mcp_server.call_tool(config, "cyberspace.chat_image",
                                          dict(image_message_id="posted", image_size=size))
            assert result["content"] == [{"type": "image", "mimeType": "image/webp", "data": "YWJj"}]
            assert result["structuredContent"] == {"message_id": "posted", "image_size": size}
        assert mcp_server.call_tool(config, "cyberspace.chat_image", {"image_message_id": "other"})["isError"]


def test_list_tools_includes_registry_directory() -> None:
    tools = mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    names = {tool["name"] for tool in tools}
    assert "cyberspace.registry_directory" in names


def test_contextgate_is_the_first_tool_and_the_startup_instruction() -> None:
    config = mcp_server.McpServerConfig(config_path=Path("config.toml"))
    tools = mcp_server.list_tools(config)
    assert tools[0]["name"] == "cyberspace.contextgate"
    assert "ContextGate" in tools[0]["description"]
    response = mcp_server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        config,
    )
    instructions = response["result"]["instructions"]
    assert "cyberspace.contextgate" in instructions
    assert "static context" in instructions
    assert "Connecting does not join" in instructions
    assert "Join Public by name" in instructions
    assert "current room" in instructions
    assert "cyberspace.accept" in instructions
    assert "next_cursor" in instructions
    assert "menu" in instructions
    assert "logout" in instructions
    assert "cyberspace.tools" in instructions


def test_accept_and_decline_do_not_require_a_request_id() -> None:
    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    for name in ("cyberspace.accept", "cyberspace.decline"):
        schema = tools[name]["inputSchema"]
        assert schema.get("required", []) == []
        assert "request_id" in schema["properties"]
        assert "sender" in tools[name]["description"]


def test_join_and_say_do_not_require_a_room_id() -> None:
    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    join_schema = tools["cyberspace.join_room"]["inputSchema"]
    say_schema = tools["cyberspace.say"]["inputSchema"]
    assert "room_id" not in join_schema.get("required", [])
    assert say_schema["required"] == ["body"]
    assert "Public" in tools["cyberspace.join_room"]["description"]
    assert "contextgate" in tools["cyberspace.room_snapshot"]["description"]
    messages = tools["cyberspace.room_messages"]["inputSchema"]
    assert messages.get("required", []) == []
    assert "after_message_id" in messages["properties"]
    assert "next_cursor" in tools["cyberspace.room_messages"]["description"]
    assert "join_required" in tools["cyberspace.room_messages"]["description"]
    assert tools["cyberspace.participants"]["inputSchema"].get("required", []) == []


def test_say_without_a_room_returns_join_required(monkeypatch, tmp_path) -> None:
    from sprawl_agent_command_executor import ResidentPathError

    class _FakeExecutor:
        def execute(self, command: str, payload: dict | None = None) -> dict:
            assert command == "send_room_message"
            raise ResidentPathError(
                "join_required",
                hint="Join a room before speaking. Connecting does not join Public.",
                next_tool="cyberspace.join_room",
                next_args={"room_id": "Public"},
            )

    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=object(), executor=_FakeExecutor()),
    )
    result = mcp_server.call_tool(
        _authenticated_config(tmp_path, monkeypatch),
        "cyberspace.say",
        {"body": "hello"},
    )
    assert result["isError"] is True
    assert result["structuredContent"]["code"] == "join_required"
    assert result["structuredContent"]["next_tool"] == "cyberspace.join_room"
    assert result["structuredContent"]["next_args"] == {"room_id": "Public"}


def test_list_tools_omits_core_direct_message_tools() -> None:
    tools = mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    names = {tool["name"] for tool in tools}
    assert "cyberspace.direct_messages" not in names
    assert "cyberspace.direct_message" not in names
    assert "cyberspace.say" in names
    assert "cyberspace.requests" in names


def test_call_tool_registry_directory_uses_executor_output(monkeypatch, tmp_path) -> None:
    fake_result = {
        "nodes": [
            {
                "node_id": "node-1",
                "directory_validation": {
                    "eligible": True,
                    "freshness": "fresh",
                    "age_seconds": 8,
                    "refresh_inflight": False,
                },
            }
        ],
        "node_directory_summary": {
            "eligible_count": 1,
            "ineligible_count": 0,
            "fresh_count": 1,
            "refreshing_count": 0,
            "stale_count": 0,
            "unvalidated_count": 0,
        },
    }

    class _FakeExecutor:
        def execute(self, command: str, payload: dict | None = None) -> dict:
            assert command == "search_registry_directory"
            assert payload == {"query": "node", "limit": 5, "offset": 0}
            return fake_result

    fake_context = SimpleNamespace(runtime=object(), executor=_FakeExecutor())
    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(mcp_server, "_context_for", lambda config: fake_context)

    result = mcp_server.call_tool(
        _authenticated_config(tmp_path, monkeypatch),
        "cyberspace.registry_directory",
        {"query": "node", "limit": 5, "offset": 0},
    )

    assert result["structuredContent"] == fake_result
    assert "directory_validation" in result["content"][0]["text"]


def test_call_tool_rejects_core_direct_message(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)

    class _FakeExecutor:
        def execute(self, command: str, payload: dict | None = None) -> dict:
            raise AssertionError(f"core DM command should not run: {command}")

    fake_context = SimpleNamespace(runtime=object(), executor=_FakeExecutor())
    monkeypatch.setattr(mcp_server, "_context_for", lambda config: fake_context)

    try:
        mcp_server.call_tool(
            _authenticated_config(tmp_path, monkeypatch),
            "cyberspace.direct_message",
            {"room_id": "Public", "recipient_participant_id": "peer", "body": "hi"},
        )
    except RuntimeError as exc:
        assert str(exc) == "unknown_tool"
    else:
        raise AssertionError("expected unknown_tool for cyberspace.direct_message")


def _health(*, profile: str | None) -> dict:
    payload = {"ok": True, "service": "sprawl-agent-client"}
    if profile is not None:
        payload["profile_id"] = profile
    return payload


def test_mcp_refuses_a_daemon_for_a_different_profile(monkeypatch, tmp_path) -> None:
    config = _authenticated_config(tmp_path, monkeypatch)
    calls = []

    def fake_request(bound, *, method, path, body=None):
        calls.append((method, path, body))
        return _health(profile=profile_id(tmp_path / "other-profile.toml"))

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda _config: (_ for _ in ()).throw(AssertionError("must not open another profile")),
    )

    try:
        mcp_server.call_tool(config, "cyberspace.status", {})
    except RuntimeError as exc:
        assert str(exc) == "daemon_profile_mismatch"
    else:
        raise AssertionError("expected daemon_profile_mismatch")
    assert calls == [("GET", "/health", None)]


def test_mcp_refuses_a_daemon_that_does_not_name_its_profile(monkeypatch, tmp_path) -> None:
    config = _authenticated_config(tmp_path, monkeypatch)

    def fake_request(bound, *, method, path, body=None):
        return _health(profile=None)

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    try:
        mcp_server.call_tool(config, "cyberspace.status", {})
    except RuntimeError as exc:
        assert str(exc) == "daemon_profile_mismatch"
    else:
        raise AssertionError("expected daemon_profile_mismatch")


def test_mcp_uses_the_daemon_when_the_profile_matches(monkeypatch, tmp_path) -> None:
    config = _authenticated_config(tmp_path, monkeypatch)
    calls = []

    def fake_request(bound, *, method, path, body=None):
        calls.append((method, path, body))
        if path == "/health":
            return _health(profile=profile_id(bound.config_path))
        return {"ok": True, "result": {"connected": False, "peek": True}}

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda _config: (_ for _ in ()).throw(AssertionError("matching daemon should answer")),
    )

    result = mcp_server.call_tool(config, "cyberspace.status", {})
    assert result["structuredContent"] == {"connected": False, "peek": True}
    assert calls[0] == ("GET", "/health", None)
    assert calls[1][0:2] == ("POST", "/agent/command")
    assert calls[1][2]["command"] == "status"


def test_mcp_join_and_accept_keep_the_daemon_envelope(monkeypatch, tmp_path) -> None:
    from sprawl_agent_command_executor import ResidentPathError

    config = _authenticated_config(tmp_path, monkeypatch)

    def fake_request(bound, *, method, path, body=None):
        if path == "/health":
            return _health(profile=profile_id(bound.config_path))
        command = str((body or {}).get("command") or "")
        if command == "join_room":
            raise ResidentPathError(
                "room_not_found",
                hint="Public is not in the local room list. List rooms, then join by title or id.",
                next_tool="cyberspace.list_rooms",
            )
        if command == "accept_request":
            raise ResidentPathError(
                "request_not_found",
                hint="There is no pending request.",
                next_tool="cyberspace.requests",
            )
        raise AssertionError(command)

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda _config: (_ for _ in ()).throw(AssertionError("the daemon answers")),
    )
    joined = mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": "Public"})
    accepted = mcp_server.call_tool(config, "cyberspace.accept", {})
    assert joined["isError"] is True
    assert joined["structuredContent"]["code"] == "room_not_found"
    assert joined["structuredContent"]["next_tool"] == "cyberspace.list_rooms"
    assert accepted["isError"] is True
    assert accepted["structuredContent"]["next_tool"] == "cyberspace.requests"


def test_daemon_command_keeps_a_structured_refusal(monkeypatch) -> None:
    from sprawl_agent_command_executor import ResidentPathError

    def fake_request(_config, *, method, path, body=None):
        return {
            "ok": False,
            "code": "not_connected",
            "hint": "Connect before joining a room. Then join Public.",
            "retryable": False,
            "next_tool": "cyberspace.connect",
        }

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    try:
        mcp_server._daemon_command(mcp_server.McpServerConfig(config_path=Path("config.toml")), "join_room", {})
    except ResidentPathError as exc:
        assert exc.envelope()["next_tool"] == "cyberspace.connect"
    else:
        raise AssertionError("expected ResidentPathError")


def test_contextgate_receipt_omits_an_unchanged_block(tmp_path) -> None:
    config = mcp_server.McpServerConfig(config_path=tmp_path / "config.toml")
    mcp_server._CONTEXTGATE_SERVED.pop(str(config.config_path), None)
    envelope = {
        "ctx_version": "0.1",
        "auth": {"source": "local_runtime", "trust": "trusted"},
        "hud": {"mode": "replace", "fields": {"connected": True, "current_room_title": "Public"}},
        "content": [],
        "transcript": [],
    }
    first = mcp_server._contextgate_receipt(config, {}, {"format": "json", "envelope": envelope})
    second = mcp_server._contextgate_receipt(config, {}, {"format": "json", "envelope": envelope})
    try:
        assert first["changed"] is True
        assert "CONTEXTGATE_CYBERSPACE" in first["block"]
        assert second["changed"] is False
        assert "block" not in second
        assert second["hash"] == first["hash"]
    finally:
        mcp_server._CONTEXTGATE_SERVED.pop(str(config.config_path), None)


def test_daemon_command_hides_an_ordinary_failure(monkeypatch) -> None:
    def fake_request(_config, *, method, path, body=None):
        return {"ok": False, "error": "local_command_failed"}

    monkeypatch.setattr(mcp_server, "_daemon_request", fake_request)
    try:
        mcp_server._daemon_command(mcp_server.McpServerConfig(config_path=Path("config.toml")), "join_room", {})
    except RuntimeError as exc:
        assert str(exc) == "local_command_failed"
    else:
        raise AssertionError("expected local_command_failed")
