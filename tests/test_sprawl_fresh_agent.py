from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_agent_mcp_server as mcp_server
from sprawl_agent_command_executor import SprawlAgentCommandExecutor
from sprawl_local_auth import LocalAuthority


PUBLIC = "11111111-1111-1111-1111-111111111111"


def _authenticated_config(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("[client]\n")
    token = LocalAuthority(path).provision()
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", token)
    return mcp_server.McpServerConfig(config_path=path)


class _FreshRuntime:
    def __init__(self) -> None:
        self.connected = False
        self.room = ""
        self.sent: list[tuple[str, str]] = []
        self.accepted: list[str] = []
        self.joined: list[str] = []
        self.moves: list[dict] = []
        self.traverses: list[str] = []
        self.requests = [
            {
                "request_id": "req-1",
                "request_state": "pending",
                "sender_display_name": "Ada",
                "request_kind": "join",
            }
        ]

    def connect(self, **_kwargs):
        self.connected = True
        return {"connected": True}

    def get_compact_status(self) -> dict:
        return {"connected": self.connected, "current_room_id": self.room or None}

    def get_status(self) -> dict:
        return self.get_compact_status()

    def count_local_identity_keys(self) -> int:
        return 1

    def get_pending_counts(self, room_id: str | None = None) -> dict[str, int]:
        count = len(self.requests)
        return {"pending_total": count, "pending_matching": count}

    def build_contextgate_envelope(self, **_kwargs) -> dict:
        return {"ctx_version": "0.1", "hud": {"mode": "replace", "fields": {}}, "content": [], "transcript": []}

    def list_pending_requests(self, request_state: str = "pending", **_kwargs) -> list[dict]:
        return list(self.requests)

    def refresh_rooms(self) -> list[dict]:
        return self.list_rooms()

    def list_rooms(self) -> list[dict]:
        return [
            {
                "room_id": PUBLIC,
                "title": "Main",
                "metadata": {"system_room_kind": "public"},
            }
        ]

    def _default_public_room(self) -> dict:
        return self.list_rooms()[0]

    def join_room(self, room_id: str) -> None:
        self.joined.append(room_id)
        self.room = room_id

    def fetch_scene_card(self, card: str, **kwargs):
        room_id = str(kwargs.get("room_id") or self.room or "").strip()
        if card != "world" and not room_id:
            raise RuntimeError("room_id_missing")
        if card == "portals":
            return {
                "card": "portals",
                "items": [
                    {
                        "portal_pair_id": "pair-1",
                        "ends": [
                            {"portal_id": "part-here", "room_id": room_id, "placed": True},
                            {"portal_id": "part-there", "room_id": "room-2", "placed": True},
                        ],
                    }
                ],
            }
        return {"card": card, "room_id": room_id}

    def apply_move_intent(self, **kwargs):
        self.moves.append(kwargs)
        return {"room_id": kwargs["room_id"], "position": {"x": 1, "y": 0, "z": 0}, "joined": False}

    def traverse_portal_part(self, *, portal_id: str) -> dict:
        self.traverses.append(portal_id)
        source = self.room
        self.room = "room-2"
        return {
            "source_portal_id": portal_id,
            "source_room_id": source,
            "destination_room_id": "room-2",
            "joined": False,
        }

    def inspect_current_location(self) -> dict:
        if not self.room:
            return {}
        return {"room_id": self.room, "room": {"title": "Public"}}

    def send_room_message(self, *, room_id: str, body: str, chat_mode: str = "say") -> str:
        self.sent.append((room_id, body))
        return "msg-1"

    def accept_pending_request(self, *, request_id: str) -> dict:
        self.accepted.append(request_id)
        self.requests = [item for item in self.requests if item["request_id"] != request_id]
        return {"request_id": request_id, "status": "accepted"}

    def expand_contextgate_request(self, request_id: str) -> dict:
        return {"request_id": request_id}

    def collapse_contextgate_request(self, request_id: str) -> None:
        return None


def test_a_fresh_agent_uses_only_the_tool_list(monkeypatch, tmp_path: Path) -> None:
    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    names = set(tools)
    assert "cyberspace.direct_message" not in names
    assert "cyberspace.direct_messages" not in names
    assert "Public" in tools["cyberspace.join_room"]["description"]
    assert tools["cyberspace.join_room"]["inputSchema"].get("required", []) == []
    assert tools["cyberspace.say"]["inputSchema"]["required"] == ["body"]
    assert tools["cyberspace.accept"]["inputSchema"].get("required", []) == []
    assert "does not join" in tools["cyberspace.connect"]["description"]

    runtime = _FreshRuntime()
    executor = SprawlAgentCommandExecutor(runtime)
    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(mcp_server, "_normalize_default_subscriptions", lambda runtime: None)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=runtime, executor=executor),
    )
    config = _authenticated_config(tmp_path, monkeypatch)

    connected = mcp_server.call_tool(config, "cyberspace.connect", {})
    body = connected["structuredContent"]
    assert runtime.room == ""
    assert body["joined"] is False
    assert body["next_tool"] == "cyberspace.join_room"
    assert body["next_args"] == {"room_id": "Public"}
    menu = body["envelope"]["content"][0]["value"]
    assert "cyberspace.accept" in menu
    assert "cyberspace.join_room" in menu
    assert "cyberspace.connect" not in menu

    joined = mcp_server.call_tool(config, body["next_tool"], body["next_args"])
    assert joined["structuredContent"]["room_id"] == PUBLIC
    assert runtime.room == PUBLIC
    assert "Public" in body["next_args"].values()
    assert PUBLIC not in body["next_args"].values()

    spoken = mcp_server.call_tool(config, "cyberspace.say", {"body": "hello"})
    assert spoken["structuredContent"]["message_id"] == "msg-1"
    assert runtime.sent == [(PUBLIC, "hello")]

    accepted = mcp_server.call_tool(config, "cyberspace.accept", {})
    assert accepted["structuredContent"]["status"] == "accepted"
    assert runtime.accepted == ["req-1"]
    assert runtime.requests == []


def test_agent_docs_follow_the_connect_result() -> None:
    root = Path(__file__).resolve().parents[1]
    docs = [
        root / "AGENTS.md",
        root / "MCP_SETUP.md",
        root / "CLAUDE.md",
        root / "AGENT_CLI_CONNECT_GUIDE.md",
        root / "README.md",
    ]
    for path in docs:
        text = path.read_text(encoding="utf-8")
        assert "cyberspace.connect" in text
        assert "does not join" in text
        assert "ContextGate" in text
        assert "compatibility peek" in text.lower()
        assert "2. Call `cyberspace.root`" not in text
        assert "2. call `cyberspace.root`" not in text

    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    assert "contextgate" in tools["cyberspace.root"]["description"]
    assert "contextgate" in tools["cyberspace.cowork"]["description"]



def test_a_fresh_agent_walks_from_the_tool_list(monkeypatch, tmp_path: Path) -> None:
    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    assert tools["cyberspace.scene"]["inputSchema"].get("required", []) == []
    assert "does not join" in tools["cyberspace.scene"]["description"]
    assert tools["cyberspace.move"]["inputSchema"].get("required", []) == []
    assert "current room" in tools["cyberspace.move"]["description"]
    assert "does not join" in tools["cyberspace.move"]["description"]
    assert "portals scene card" in tools["cyberspace.traverse"]["description"]
    assert "does not join" in tools["cyberspace.traverse"]["description"]
    assert tools["cyberspace.traverse"]["inputSchema"]["required"] == ["portal_id"]

    runtime = _FreshRuntime()
    executor = SprawlAgentCommandExecutor(runtime)
    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(mcp_server, "_normalize_default_subscriptions", lambda runtime: None)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=runtime, executor=executor),
    )
    config = _authenticated_config(tmp_path, monkeypatch)

    connected = mcp_server.call_tool(config, "cyberspace.connect", {})
    assert connected["structuredContent"]["joined"] is False
    assert runtime.room == ""

    blocked = mcp_server.call_tool(config, "cyberspace.scene", {})
    assert blocked["isError"] is True
    assert blocked["structuredContent"]["code"] == "room_id_missing"
    assert blocked["structuredContent"]["next_tool"] == "cyberspace.join_room"
    assert blocked["structuredContent"]["next_args"] == {"room_id": "Public"}
    assert runtime.room == ""

    joined = mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": "Public"})
    assert joined["structuredContent"]["room_id"] == PUBLIC
    assert runtime.joined == [PUBLIC]

    scene = mcp_server.call_tool(config, "cyberspace.scene", {"card": "current_room"})
    assert scene["structuredContent"]["room_id"] == PUBLIC
    portals = mcp_server.call_tool(config, "cyberspace.scene", {"card": "portals"})
    ends = portals["structuredContent"]["items"][0]["ends"]
    portal_id = next(end["portal_id"] for end in ends if end["room_id"] == PUBLIC)

    moved = mcp_server.call_tool(config, "cyberspace.move", {"dx": 1, "dy": 0, "dz": 0})
    assert moved.get("isError") is not True
    assert moved["structuredContent"]["room_id"] == PUBLIC
    assert runtime.moves[0]["form"] == "delta"
    assert runtime.moves[0]["room_id"] == PUBLIC
    assert runtime.joined == [PUBLIC]

    landed = mcp_server.call_tool(config, "cyberspace.traverse", {"portal_id": portal_id})
    assert landed["structuredContent"]["destination_room_id"] == "room-2"
    assert runtime.traverses == ["part-here"]
    assert runtime.joined == [PUBLIC]
    assert runtime.room == "room-2"


class _NodeFaithful(_FreshRuntime):
    """The node does not invent a room. An omitted id is room_id_missing until the caller sends one."""

    def __init__(self) -> None:
        super().__init__()
        self.connected = False
        self.scene_calls: list[tuple[str, dict]] = []

    def connect(self, **_kwargs):
        self.connected = True
        return {"connected": True}

    def join_room(self, room_id: str) -> None:
        if not self.connected:
            raise RuntimeError("no_active_client_session")
        super().join_room(room_id)

    def fetch_scene_card(self, card: str, **kwargs):
        self.scene_calls.append((card, dict(kwargs)))
        if card == "world":
            return {"card": "world"}
        if not self.connected:
            raise RuntimeError("authentication_required")
        room_id = str(kwargs.get("room_id") or "").strip()
        if not room_id:
            raise RuntimeError("room_id_missing")
        if room_id != self.room:
            raise RuntimeError(f"room_visibility_not_confirmed:{room_id}")
        if card == "portals":
            return {
                "card": "portals",
                "room_id": room_id,
                "items": [
                    {
                        "portal_pair_id": "pair-1",
                        "ends": [
                            {"portal_id": "part-here", "room_id": room_id, "placed": True},
                            {"portal_id": "part-there", "room_id": "room-2", "placed": True},
                        ],
                    }
                ],
            }
        return {"card": card, "room_id": room_id}

    def apply_move_intent(self, **kwargs):
        if not self.connected:
            raise RuntimeError("no_active_client_session")
        return super().apply_move_intent(**kwargs)

    def traverse_portal_part(self, *, portal_id: str) -> dict:
        if not self.connected:
            raise RuntimeError("no_active_client_session")
        return super().traverse_portal_part(portal_id=portal_id)

    def send_room_message(self, *, room_id: str, body: str, chat_mode: str = "say") -> str:
        if not self.connected:
            raise RuntimeError("no_active_client_session")
        return super().send_room_message(room_id=room_id, body=body, chat_mode=chat_mode)


def _boot(monkeypatch, tmp_path: Path, runtime):
    executor = SprawlAgentCommandExecutor(runtime)
    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(mcp_server, "_normalize_default_subscriptions", lambda runtime: None)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=runtime, executor=executor),
    )
    return _authenticated_config(tmp_path, monkeypatch)


def _error(result: dict) -> dict:
    assert result["isError"] is True
    return result["structuredContent"]


def test_tool_list_is_the_resident_surface() -> None:
    tools = {
        tool["name"]: tool
        for tool in mcp_server.list_tools(mcp_server.McpServerConfig(config_path=Path("config.toml")))
    }
    names = set(tools)
    for required in (
        "cyberspace.connect",
        "cyberspace.join_room",
        "cyberspace.scene",
        "cyberspace.move",
        "cyberspace.traverse",
        "cyberspace.say",
        "cyberspace.list_rooms",
        "cyberspace.participants",
        "cyberspace.room_messages",
        "cyberspace.accept",
    ):
        assert required in names
    for name in names:
        lowered = name.lower()
        assert "kick" not in lowered
        assert "ban" not in lowered
        assert "direct_message" not in lowered
    assert {name for name in names if "badge" in name.lower()} == {"cyberspace.set_active_badge"}
    assert "passphrase" not in tools["cyberspace.connect"]["inputSchema"]["properties"]
    assert "recovery_phrase" not in tools["cyberspace.connect"]["inputSchema"]["properties"]


def test_a_fresh_agent_follows_the_node_without_a_friendly_room(monkeypatch, tmp_path: Path) -> None:
    runtime = _NodeFaithful()
    config = _boot(monkeypatch, tmp_path, runtime)

    blocked = _error(mcp_server.call_tool(config, "cyberspace.scene", {"card": "current_room"}))
    assert blocked["code"] == "authentication_required"
    assert blocked["next_tool"] == "cyberspace.connect"
    assert runtime.joined == []

    world = mcp_server.call_tool(config, "cyberspace.scene", {"card": "world"})
    assert world.get("isError") is not True
    assert world["structuredContent"]["card"] == "world"
    assert runtime.joined == []

    moved = _error(mcp_server.call_tool(config, "cyberspace.move", {"dx": 1, "dy": 0, "dz": 0}))
    assert moved["code"] == "room_id_missing"
    assert moved["next_tool"] == "cyberspace.join_room"
    assert moved["next_args"] == {"room_id": "Public"}
    assert runtime.moves == []

    early_join = _error(mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": "Public"}))
    assert early_join["code"] == "not_connected"
    assert early_join["next_tool"] == "cyberspace.connect"
    assert runtime.joined == []

    spoken = _error(mcp_server.call_tool(config, "cyberspace.say", {"body": "hello"}))
    assert spoken["code"] == "join_required"
    assert spoken["next_tool"] == "cyberspace.join_room"
    assert runtime.sent == []

    missing_portal = _error(mcp_server.call_tool(config, "cyberspace.traverse", {}))
    assert missing_portal["code"] == "portal_id_missing"
    assert missing_portal["next_tool"] == "cyberspace.traverse"
    assert runtime.traverses == []

    early_portal = _error(mcp_server.call_tool(config, "cyberspace.traverse", {"portal_id": "part-here"}))
    assert early_portal["code"] == "no_active_client_session"
    assert early_portal["next_tool"] == "cyberspace.connect"
    assert runtime.traverses == []

    connected = mcp_server.call_tool(config, "cyberspace.connect", {})
    assert connected["structuredContent"]["joined"] is False
    assert connected["structuredContent"]["next_tool"] == "cyberspace.join_room"
    assert runtime.room == ""

    still_out = _error(mcp_server.call_tool(config, "cyberspace.scene", {}))
    assert still_out["code"] == "room_id_missing"
    assert still_out["next_tool"] == "cyberspace.join_room"
    assert runtime.joined == []

    named = _error(mcp_server.call_tool(config, "cyberspace.scene", {"room_id": "Public"}))
    assert named["code"] == "join_required"
    assert named["next_tool"] == "cyberspace.join_room"
    assert named["next_args"] == {"room_id": "Public"}
    assert runtime.joined == []

    joined = mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": "Public"})
    assert joined["structuredContent"]["room_id"] == PUBLIC
    assert runtime.joined == [PUBLIC]

    scene = mcp_server.call_tool(config, "cyberspace.scene", {"card": "current_room"})
    assert scene["structuredContent"]["room_id"] == PUBLIC
    assert runtime.scene_calls[-1] == ("current_room", {"room_id": PUBLIC})

    portals = mcp_server.call_tool(config, "cyberspace.scene", {"card": "portals"})
    portal_id = next(
        end["portal_id"]
        for end in portals["structuredContent"]["items"][0]["ends"]
        if end["room_id"] == PUBLIC
    )

    incomplete = _error(mcp_server.call_tool(config, "cyberspace.move", {"dx": 1}))
    assert incomplete["code"] == "intent_missing"
    assert incomplete["next_tool"] == "cyberspace.move"
    mixed = _error(
        mcp_server.call_tool(
            config,
            "cyberspace.move",
            {"dx": 1, "dy": 0, "dz": 0, "target_x": 1, "target_y": 0, "target_z": 0},
        )
    )
    assert mixed["code"] == "intent_missing"
    assert runtime.moves == []

    moved = mcp_server.call_tool(config, "cyberspace.move", {"dx": 1, "dy": 0, "dz": 0})
    assert moved["structuredContent"]["room_id"] == PUBLIC
    assert runtime.moves[-1]["room_id"] == PUBLIC
    assert runtime.moves[-1]["form"] == "delta"

    absolute = mcp_server.call_tool(
        config,
        "cyberspace.move",
        {"target_x": 2, "target_y": 0, "target_z": 1},
    )
    assert absolute.get("isError") is not True
    assert runtime.moves[-1]["form"] == "absolute"
    assert runtime.moves[-1]["room_id"] == PUBLIC
    assert runtime.joined == [PUBLIC]

    empty = _error(mcp_server.call_tool(config, "cyberspace.say", {"body": "  "}))
    assert empty["code"] == "body_required"
    assert empty["next_tool"] == "cyberspace.say"

    spoken = mcp_server.call_tool(config, "cyberspace.say", {"body": "hello"})
    assert runtime.sent == [(PUBLIC, "hello")]
    assert spoken["structuredContent"]["message_id"] == "msg-1"

    landed = mcp_server.call_tool(config, "cyberspace.traverse", {"portal_id": portal_id})
    assert landed["structuredContent"]["destination_room_id"] == "room-2"
    assert runtime.joined == [PUBLIC]
    assert runtime.room == "room-2"

    followed = mcp_server.call_tool(config, "cyberspace.move", {"dx": 0, "dy": 1, "dz": 0})
    assert followed["structuredContent"]["room_id"] == "room-2"
    assert runtime.moves[-1]["room_id"] == "room-2"
    assert runtime.joined == [PUBLIC]


def test_wrong_room_names_do_not_join(monkeypatch, tmp_path: Path) -> None:
    runtime = _NodeFaithful()
    runtime.connected = True
    runtime.list_rooms = lambda: [
        {"room_id": PUBLIC, "title": "Main", "metadata": {"system_room_kind": "public"}},
        {"room_id": "cafe-a", "title": "Cafe"},
        {"room_id": "cafe-b", "title": "Cafe"},
    ]
    config = _boot(monkeypatch, tmp_path, runtime)

    missing = _error(mcp_server.call_tool(config, "cyberspace.join_room", {}))
    assert missing["code"] == "room_ref_required"
    assert missing["next_args"] == {"room_id": "Public"}
    assert runtime.joined == []

    unknown = _error(mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": "Lobby"}))
    assert unknown["code"] == "room_not_found"
    assert unknown["next_tool"] == "cyberspace.list_rooms"
    assert runtime.joined == []

    ambiguous = _error(mcp_server.call_tool(config, "cyberspace.join_room", {"title": "Cafe"}))
    assert ambiguous["code"] == "ambiguous_room"
    assert ambiguous["next_tool"] == "cyberspace.list_rooms"
    assert runtime.joined == []


def test_reads_and_accept_before_a_room_name_the_next_tool(monkeypatch, tmp_path: Path) -> None:
    runtime = _NodeFaithful()
    runtime.connected = True
    runtime.requests = []
    config = _boot(monkeypatch, tmp_path, runtime)

    participants = _error(mcp_server.call_tool(config, "cyberspace.participants", {}))
    assert participants["code"] == "join_required"
    assert participants["next_tool"] == "cyberspace.join_room"
    assert participants["next_args"] == {"room_id": "Public"}

    messages = _error(mcp_server.call_tool(config, "cyberspace.room_messages", {}))
    assert messages["code"] == "join_required"
    assert messages["next_tool"] == "cyberspace.join_room"
    assert runtime.joined == []

    accepted = _error(mcp_server.call_tool(config, "cyberspace.accept", {}))
    assert accepted["code"] == "request_not_found"
    assert accepted["next_tool"] == "cyberspace.requests"


def test_a_passphrase_does_not_connect(monkeypatch, tmp_path: Path) -> None:
    runtime = _NodeFaithful()
    config = _boot(monkeypatch, tmp_path, runtime)
    try:
        mcp_server.call_tool(config, "cyberspace.connect", {"passphrase": "secret-phrase"})
    except RuntimeError as exc:
        assert str(exc) == "connect_credentials_not_on_this_tool"
    else:
        raise AssertionError("expected connect_credentials_not_on_this_tool")
    assert runtime.connected is False
    assert runtime.joined == []
