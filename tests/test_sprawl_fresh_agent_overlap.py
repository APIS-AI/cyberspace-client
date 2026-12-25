from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_agent_mcp_server as mcp_server
from sprawl_agent_command_executor import SprawlAgentCommandExecutor
from sprawl_local_auth import LocalAuthority


PUBLIC = "11111111-1111-1111-1111-111111111111"
PORCH = "22222222-2222-2222-2222-222222222222"
LEGACY = "33333333-3333-3333-3333-333333333333"
DEST = "room-2"

# Default node box. The 2026-10-16 public room was x -12 to -2, entirely left of x 0.
NODE_BOUNDS = {
    "min_x": 0.0,
    "min_y": 0.0,
    "min_z": 0.0,
    "max_x": 256.0,
    "max_y": 256.0,
    "max_z": 512.0,
}
HISTORICAL_PUBLIC = {
    "min_x": -12.0,
    "min_y": 0.0,
    "min_z": 0.0,
    "max_x": -2.0,
    "max_y": 10.0,
    "max_z": 3.0,
}
INSIDE_PUBLIC = {
    "min_x": 200.0,
    "min_y": 0.0,
    "min_z": 0.0,
    "max_x": 210.0,
    "max_y": 10.0,
    "max_z": 3.0,
}


def _contains(box: dict[str, float], x: float, y: float, z: float) -> bool:
    return (
        box["min_x"] <= x <= box["max_x"]
        and box["min_y"] <= y <= box["max_y"]
        and box["min_z"] <= z <= box["max_z"]
    )


def _meets(box: dict[str, float], node: dict[str, float]) -> bool:
    return not (
        box["max_x"] < node["min_x"]
        or box["min_x"] > node["max_x"]
        or box["max_y"] < node["min_y"]
        or box["min_y"] > node["max_y"]
        or box["max_z"] < node["min_z"]
        or box["min_z"] > node["max_z"]
    )


def _box_inside(box: dict[str, float], node: dict[str, float]) -> bool:
    return (
        node["min_x"] <= box["min_x"]
        and box["max_x"] <= node["max_x"]
        and node["min_y"] <= box["min_y"]
        and box["max_y"] <= node["max_y"]
        and node["min_z"] <= box["min_z"]
        and box["max_z"] <= node["max_z"]
    )


def _mid(box: dict[str, float]) -> tuple[float, float, float]:
    return (
        (box["min_x"] + box["max_x"]) / 2.0,
        (box["min_y"] + box["max_y"]) / 2.0,
        (box["min_z"] + box["max_z"]) / 2.0,
    )


def _public_bounds(node: dict[str, float]) -> dict[str, float]:
    """Use the historical public box only when the whole room sits inside the node."""
    if _box_inside(HISTORICAL_PUBLIC, node):
        return dict(HISTORICAL_PUBLIC)
    if _box_inside(INSIDE_PUBLIC, node):
        return dict(INSIDE_PUBLIC)
    return {
        "min_x": node["min_x"],
        "min_y": node["min_y"],
        "min_z": node["min_z"],
        "max_x": node["min_x"] + 10.0,
        "max_y": node["min_y"] + 10.0,
        "max_z": node["min_z"] + 3.0,
    }


def _legacy_bounds(node: dict[str, float]) -> dict[str, float]:
    """A room whose center is outside the node. Starts as the 2026-10-16 public box."""
    box = dict(HISTORICAL_PUBLIC)
    if not _contains(node, *_mid(box)):
        return box
    width = box["max_x"] - box["min_x"]
    depth = box["max_y"] - box["min_y"]
    height = box["max_z"] - box["min_z"]
    box["max_x"] = node["min_x"] - 2.0
    box["min_x"] = box["max_x"] - width
    box["min_y"] = node["min_y"]
    box["max_y"] = node["min_y"] + depth
    box["min_z"] = node["min_z"]
    box["max_z"] = node["min_z"] + height
    return box


def _porch_bounds(node: dict[str, float]) -> dict[str, float]:
    """Crosses the node edge, so the room holds points the node does not."""
    return {
        "min_x": node["min_x"] - 4.0,
        "min_y": node["min_y"],
        "min_z": node["min_z"],
        "max_x": node["min_x"] + 6.0,
        "max_y": node["min_y"] + 10.0,
        "max_z": node["min_z"] + 3.0,
    }


def _overlap_point(room: dict[str, float], node: dict[str, float]) -> tuple[float, float, float]:
    return (
        (max(room["min_x"], node["min_x"]) + min(room["max_x"], node["max_x"])) / 2.0,
        (max(room["min_y"], node["min_y"]) + min(room["max_y"], node["max_y"])) / 2.0,
        (max(room["min_z"], node["min_z"]) + min(room["max_z"], node["max_z"])) / 2.0,
    )


def _room_outside_node(room: dict[str, float], node: dict[str, float]) -> tuple[float, float, float]:
    y = (room["min_y"] + room["max_y"]) / 2.0
    z = (room["min_z"] + room["max_z"]) / 2.0
    return ((room["min_x"] + node["min_x"]) / 2.0, y, z)


def _node_outside_room(room: dict[str, float], node: dict[str, float]) -> tuple[float, float, float]:
    y = min(max((room["min_y"] + room["max_y"]) / 2.0, node["min_y"]), node["max_y"])
    z = min(max((room["min_z"] + room["max_z"]) / 2.0, node["min_z"]), node["max_z"])
    if room["max_x"] + 1.0 <= node["max_x"]:
        return (room["max_x"] + 1.0, y, z)
    return (room["min_x"] - 1.0, y, z)


def _authenticated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> mcp_server.McpServerConfig:
    path = tmp_path / "config.toml"
    path.write_text("[client]\n")
    token = LocalAuthority(path).provision()
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", token)
    return mcp_server.McpServerConfig(config_path=path)


class _OverlapRuntime:
    """In-process stand-in. A move lands only inside the room and the node."""

    def __init__(self) -> None:
        self.node_bounds = dict(NODE_BOUNDS)
        self.connected = False
        self.room = ""
        self.position: dict[str, float] | None = None
        self.sent: list[tuple[str, str]] = []
        self.joined: list[str] = []
        self.traverses: list[str] = []
        public = _public_bounds(self.node_bounds)
        self.rooms = {
            PUBLIC: {
                "room_id": PUBLIC,
                "title": "Public",
                "bounds": public,
                "metadata": {"system_room_kind": "public"},
            },
            PORCH: {
                "room_id": PORCH,
                "title": "Porch",
                "bounds": _porch_bounds(self.node_bounds),
                "metadata": {},
            },
            LEGACY: {
                "room_id": LEGACY,
                "title": "Legacy",
                "bounds": _legacy_bounds(self.node_bounds),
                "metadata": {},
            },
        }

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
        return {"pending_total": 0, "pending_matching": 0}

    def build_contextgate_envelope(self, **_kwargs) -> dict:
        return {
            "ctx_version": "0.1",
            "hud": {"mode": "replace", "fields": {}},
            "content": [],
            "transcript": [],
        }

    def list_pending_requests(self, request_state: str = "pending", **_kwargs) -> list:
        return []

    def refresh_rooms(self) -> list[dict]:
        return self.list_rooms()

    def list_rooms(self) -> list[dict]:
        return [
            {
                "room_id": room["room_id"],
                "title": room["title"],
                "metadata": dict(room["metadata"]),
            }
            for room in self.rooms.values()
        ]

    def _default_public_room(self) -> dict:
        return next(room for room in self.list_rooms() if room["room_id"] == PUBLIC)

    def join_room(self, room_id: str) -> None:
        if room_id not in self.rooms:
            raise RuntimeError("room_not_found")
        self.joined.append(room_id)
        self.room = room_id

    def fetch_scene_card(self, card: str, **kwargs):
        if card == "world":
            return {
                "kind": "scene_card",
                "card": "world",
                "bounds": dict(self.node_bounds),
                "node_id": "test-node",
                "count": len(self.rooms),
            }
        room_id = str(kwargs.get("room_id") or "").strip()
        if not room_id:
            raise RuntimeError("room_id_missing")
        if room_id != self.room:
            raise RuntimeError(f"room_visibility_not_confirmed:{room_id}")
        room = self.rooms[room_id]
        if card == "current_room":
            return {
                "kind": "scene_card",
                "card": "current_room",
                "room_id": room_id,
                "title": room["title"],
                "bounds": dict(room["bounds"]),
                "count": 0,
            }
        if card == "portals":
            return {
                "kind": "scene_card",
                "card": "portals",
                "items": [
                    {
                        "portal_pair_id": "pair-1",
                        "open": True,
                        "active": True,
                        "ends": [
                            {"portal_id": "part-here", "room_id": room_id, "placed": True},
                            {"portal_id": "part-there", "room_id": DEST, "placed": True},
                        ],
                    }
                ],
            }
        return {"kind": "scene_card", "card": card, "room_id": room_id}

    def apply_move_intent(self, **kwargs):
        room_id = str(kwargs["room_id"])
        bounds = self.rooms[room_id]["bounds"]
        form = kwargs["form"]
        if form == "delta":
            if self.position is None:
                raise RuntimeError("position_missing")
            x = self.position["x"] + float(kwargs["dx"])
            y = self.position["y"] + float(kwargs["dy"])
            z = self.position["z"] + float(kwargs["dz"])
        else:
            x = float(kwargs["target_x"])
            y = float(kwargs["target_y"])
            z = float(kwargs["target_z"])
        if _contains(bounds, x, y, z) and _contains(self.node_bounds, x, y, z):
            self.position = {"x": x, "y": y, "z": z}
            return {
                "room_id": room_id,
                "position": dict(self.position),
                "accepted": True,
                "joined": False,
            }
        raise RuntimeError("position_outside_rooms")

    def traverse_portal_part(self, *, portal_id: str) -> dict:
        self.traverses.append(portal_id)
        source = self.room
        self.room = DEST
        return {
            "source_portal_id": portal_id,
            "source_room_id": source,
            "destination_room_id": DEST,
            "joined": False,
        }

    def send_room_message(self, *, room_id: str, body: str, chat_mode: str = "say") -> str:
        self.sent.append((room_id, body))
        return "msg-1"

    def inspect_current_location(self) -> dict:
        if not self.room:
            return {}
        room = self.rooms.get(self.room)
        found: dict = {
            "room_id": self.room,
            "room": {"title": room["title"] if room else ""},
        }
        if self.position is not None:
            found["position"] = dict(self.position)
        return found


def _boot(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, runtime: _OverlapRuntime):
    executor = SprawlAgentCommandExecutor(runtime)
    monkeypatch.setattr(mcp_server, "_daemon_available", lambda config: False)
    monkeypatch.setattr(mcp_server, "_normalize_default_subscriptions", lambda runtime: None)
    monkeypatch.setattr(
        mcp_server,
        "_context_for",
        lambda config: SimpleNamespace(runtime=runtime, executor=executor),
    )
    return _authenticated_config(tmp_path, monkeypatch)


def _refused(config, **kwargs) -> None:
    with pytest.raises(RuntimeError, match="^position_outside_rooms$"):
        mcp_server.call_tool(config, "cyberspace.move", kwargs)


def test_fresh_agent_accepts_only_the_overlap(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runtime = _OverlapRuntime()
    public = runtime.rooms[PUBLIC]["bounds"]
    assert not _meets(HISTORICAL_PUBLIC, runtime.node_bounds)
    assert not _contains(runtime.node_bounds, *_mid(HISTORICAL_PUBLIC))
    assert public == INSIDE_PUBLIC
    assert _box_inside(public, runtime.node_bounds)

    config = _boot(monkeypatch, tmp_path, runtime)

    connected = mcp_server.call_tool(config, "cyberspace.connect", {})
    assert connected["structuredContent"]["joined"] is False
    assert connected["structuredContent"]["next_tool"] == "cyberspace.join_room"
    assert runtime.room == ""
    assert runtime.joined == []

    world = mcp_server.call_tool(config, "cyberspace.scene", {"card": "world"})
    assert world.get("isError") is not True
    node = world["structuredContent"]["bounds"]
    assert node == runtime.node_bounds
    assert runtime.joined == []

    joined = mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": "Public"})
    assert joined["structuredContent"]["room_id"] == PUBLIC
    assert runtime.joined == [PUBLIC]
    assert runtime.room == PUBLIC

    scene = mcp_server.call_tool(config, "cyberspace.scene", {"card": "current_room"})
    assert scene.get("isError") is not True
    card = scene["structuredContent"]
    assert card["room_id"] == PUBLIC
    assert card["bounds"] == public

    spoken = mcp_server.call_tool(config, "cyberspace.say", {"body": "hello"})
    assert spoken["structuredContent"]["message_id"] == "msg-1"
    assert runtime.sent == [(PUBLIC, "hello")]
    assert runtime.position is None

    with pytest.raises(RuntimeError, match="^position_missing$"):
        mcp_server.call_tool(config, "cyberspace.move", {"dx": 1, "dy": 0, "dz": 0})
    assert runtime.position is None
    assert runtime.joined == [PUBLIC]

    outside_room = _node_outside_room(card["bounds"], node)
    assert _contains(node, *outside_room)
    assert not _contains(public, *outside_room)
    _refused(config, target_x=outside_room[0], target_y=outside_room[1], target_z=outside_room[2])
    assert runtime.position is None

    middle = _mid(card["bounds"])
    assert _contains(public, *middle)
    assert _contains(node, *middle)
    moved = mcp_server.call_tool(
        config,
        "cyberspace.move",
        {"target_x": middle[0], "target_y": middle[1], "target_z": middle[2]},
    )
    assert moved.get("isError") is not True
    assert moved["structuredContent"]["accepted"] is True
    assert moved["structuredContent"]["joined"] is False
    assert runtime.position == {"x": middle[0], "y": middle[1], "z": middle[2]}
    assert runtime.joined == [PUBLIC]

    porch_join = mcp_server.call_tool(config, "cyberspace.join_room", {"room_id": PORCH})
    assert porch_join["structuredContent"]["room_id"] == PORCH
    porch_card = mcp_server.call_tool(config, "cyberspace.scene", {})["structuredContent"]
    porch = porch_card["bounds"]
    assert _meets(porch, node)
    held = dict(runtime.position)

    room_only = _room_outside_node(porch, node)
    assert _contains(porch, *room_only)
    assert not _contains(node, *room_only)
    _refused(config, target_x=room_only[0], target_y=room_only[1], target_z=room_only[2])
    assert runtime.position == held

    both = _overlap_point(porch, node)
    assert _contains(porch, *both)
    assert _contains(node, *both)
    accepted = mcp_server.call_tool(
        config,
        "cyberspace.move",
        {"target_x": both[0], "target_y": both[1], "target_z": both[2]},
    )
    assert accepted["structuredContent"]["position"] == {"x": both[0], "y": both[1], "z": both[2]}
    assert runtime.joined == [PUBLIC, PORCH]

    node_only = _node_outside_room(porch, node)
    assert _contains(node, *node_only)
    assert not _contains(porch, *node_only)
    _refused(config, target_x=node_only[0], target_y=node_only[1], target_z=node_only[2])
    assert runtime.position == {"x": both[0], "y": both[1], "z": both[2]}

    legacy_join = mcp_server.call_tool(config, "cyberspace.join_room", {"title": "Legacy"})
    assert legacy_join["structuredContent"]["room_id"] == LEGACY
    legacy = mcp_server.call_tool(config, "cyberspace.scene", {"card": "current_room"})["structuredContent"]
    legacy_bounds = legacy["bounds"]
    assert legacy_bounds == HISTORICAL_PUBLIC
    assert not _meets(legacy_bounds, node)
    center = _mid(legacy_bounds)
    assert _contains(legacy_bounds, *center)
    assert not _contains(node, *center)
    before = dict(runtime.position)
    _refused(config, target_x=center[0], target_y=center[1], target_z=center[2])
    assert runtime.position == before
    assert runtime.position != {"x": center[0], "y": center[1], "z": center[2]}
    assert runtime.joined == [PUBLIC, PORCH, LEGACY]

    portals = mcp_server.call_tool(config, "cyberspace.scene", {"card": "portals"})
    pair = portals["structuredContent"]["items"][0]
    portal_id = next(end["portal_id"] for end in pair["ends"] if end["room_id"] == LEGACY)
    assert portal_id != pair["portal_pair_id"]
    joined_before = list(runtime.joined)
    landed = mcp_server.call_tool(config, "cyberspace.traverse", {"portal_id": portal_id})
    assert landed["structuredContent"]["source_portal_id"] == portal_id
    assert landed["structuredContent"]["destination_room_id"] == DEST
    assert landed["structuredContent"]["joined"] is False
    assert runtime.traverses == ["part-here"]
    assert runtime.joined == joined_before
    assert runtime.room == DEST
