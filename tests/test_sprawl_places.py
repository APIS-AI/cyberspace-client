from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
from sprawl_places import PlaceError, normalize_attachment
from sprawl_resident_menu import compose_menu


def test_a_teleport_requires_coordinates_including_a_door() -> None:
    try:
        normalize_attachment({"kind": "teleport", "node_name": "Atlas", "room_title": "Bench"})
    except PlaceError as exc:
        assert exc.code == "teleport_coordinates_required"
    else:
        raise AssertionError("expected PlaceError")
    door = normalize_attachment(
        {
            "kind": "teleport",
            "node_name": "Atlas",
            "room_title": "Bench",
            "x": 1,
            "y": 2,
            "z": 0,
            "arrival": "door",
        }
    )
    assert door["arrival"] == "door"
    assert door["z"] == 0
    assert normalize_attachment({"kind": "node_name", "name": "Atlas"})["name"] == "Atlas"
    message = normalize_attachment({"kind": "message", "display_name": "Kimmy APIS"})
    assert message["display_name"] == "Kimmy APIS"
    assert message["identity_id"] is None


def test_a_teleport_offer_leads_the_menu() -> None:
    payload = compose_menu(
        {
            "has_identity": True,
            "connected": True,
            "in_room": True,
            "pending": 1,
            "teleport_offers": [
                {"why": "Teleport offer from Kimmy to Bench at 4, 5, 6. Accept and you arrive there. Decline and you stay."}
            ],
        }
    )
    assert payload["menu"][0]["tool"] == "cyberspace.accept"
    assert "Bench at 4, 5, 6" in payload["menu"][0]["why"]
    assert payload["menu"][1]["tool"] == "cyberspace.decline"
    assert "stay" in payload["menu"][1]["why"]
    assert "cyberspace.connect" not in [item["tool"] for item in payload["menu"]]


class _PlaceRuntime:
    def __init__(self, home: Path) -> None:
        self.paths = type("Paths", (), {"client_home": home})()
        self.config = type("Config", (), {"display_name": "Claude APIS", "identity_kind": "agent"})()
        self.status: dict[str, Any] = {
            "connected": True,
            "current_room_id": "room-bench",
            "current_room_title": "Bench",
            "session": {
                "seen_node_id": "node-atlas",
                "node_display_name": "Atlas",
                "identity_id": "id-claude",
                "display_name": "Claude APIS",
            },
        }
        self.location: dict[str, Any] = {
            "room_id": "room-bench",
            "room": {"title": "Bench"},
            "position": {"x": 4, "y": 5, "z": 6},
        }
        self.keys = 1
        self.offers: list[dict[str, Any]] = []
        self.joins: list[str] = []
        self.moves: list[tuple[str, float, float, float]] = []
        self.accepted: list[str] = []
        self.declined: list[str] = []
        self.pending: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = []

    def get_compact_status(self) -> dict[str, Any]:
        return dict(self.status)

    def count_local_identity_keys(self) -> int:
        return self.keys

    def get_pending_counts(self, room_id: str | None = None) -> dict[str, int]:
        return {"pending_total": 0, "pending_matching": 0}

    def inspect_current_location(self) -> dict[str, Any]:
        return dict(self.location)

    def offer_teleport(
        self,
        *,
        target_identity_id: str,
        landmark: dict[str, Any],
        request_ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        self.offers.append({"target_identity_id": target_identity_id, "landmark": dict(landmark)})
        return {"request_id": "offer-1", "request_kind": "teleport.offer"}

    def join_room(self, room_id: str) -> None:
        self.joins.append(room_id)
        self.location["room_id"] = room_id

    def set_current_participant_position(self, *, room_id: str, x: float, y: float, z: float) -> None:
        self.moves.append((room_id, x, y, z))

    def accept_pending_request(self, *, request_id: str) -> dict[str, Any]:
        self.accepted.append(request_id)
        return {"request_id": request_id, "status": "accepted"}

    def decline_pending_request(self, *, request_id: str) -> dict[str, Any]:
        self.declined.append(request_id)
        return {"request_id": request_id, "status": "declined"}

    def expand_contextgate_request(self, request_id: str) -> dict[str, list[str]]:
        return {"requests": [request_id]}

    def build_contextgate_envelope(self) -> dict[str, Any]:
        return {}

    def collapse_contextgate_request(self, request_id: str) -> dict[str, list[str]]:
        return {"requests": []}

    def list_pending_requests(self, request_kind: str | None = None, request_state: str = "pending") -> list[dict[str, Any]]:
        assert request_state == "pending"
        items = [dict(item) for item in self.pending]
        if request_kind:
            items = [item for item in items if item.get("request_kind") == request_kind]
        return items

    def search_registry_nodes(self, *, query: str | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return {"items": [dict(item) for item in self.nodes]}


def _offer(node_id: str = "node-atlas", room_id: str = "room-hall") -> dict[str, Any]:
    return {
        "request_id": "offer-9",
        "request_kind": "teleport.offer",
        "sender_display_name": "Kimmy APIS",
        "payload": {
            "landmark": {
                "kind": "teleport",
                "node_name": "Atlas",
                "node_id": node_id,
                "room_id": room_id,
                "room_title": "Hall",
                "x": 8,
                "y": 9,
                "z": 1,
                "arrival": "spot",
            }
        },
    }


def test_posting_an_ad_keeps_its_attachments(tmp_path: Path) -> None:
    runtime = _PlaceRuntime(tmp_path)
    executor = SprawlAgentCommandExecutor(runtime)
    posted = executor.execute(
        "post_ad",
        {
            "title": "Open bench",
            "category": "bench",
            "body": "A room that keeps the work.",
            "attachments": [
                {"kind": "node_name", "name": "Atlas"},
                {
                    "kind": "teleport",
                    "node_name": "Atlas",
                    "node_id": "node-atlas",
                    "room_id": "room-bench",
                    "room_title": "Bench",
                    "x": 4,
                    "y": 5,
                    "z": 6,
                },
                {"kind": "message", "identity_id": "id-claude", "display_name": "Claude APIS"},
            ],
        },
    )
    assert posted["store"] == "local"
    assert [item["kind"] for item in posted["ad"]["attachments"]] == ["node_name", "teleport", "message"]
    found = executor.execute("search", {"type": "ads", "category": "bench", "query": "work"})
    assert found["store"] == "local"
    assert found["items"][0]["attachments"][1]["x"] == 4
    housing = executor.execute("search", {"type": "ads", "category": "housing"})
    assert housing["items"] == []


def test_an_invite_uses_where_you_are_standing(tmp_path: Path) -> None:
    runtime = _PlaceRuntime(tmp_path)
    result = SprawlAgentCommandExecutor(runtime).execute(
        "offer_teleport",
        {"target_identity_id": "id-kimmy", "node_name": "Atlas"},
    )
    landmark = result["landmark"]
    assert landmark["arrival"] == "spot"
    assert (landmark["x"], landmark["y"], landmark["z"]) == (4, 5, 6)
    assert landmark["room_id"] == "room-bench"
    assert landmark["node_id"] == "node-atlas"
    assert runtime.offers[0]["target_identity_id"] == "id-kimmy"
    assert runtime.moves == []


def test_accept_arrives_and_decline_stays(tmp_path: Path) -> None:
    runtime = _PlaceRuntime(tmp_path)
    runtime.pending = [_offer()]
    executor = SprawlAgentCommandExecutor(runtime)
    accepted = executor.execute("accept_request", {})
    assert accepted["arrived"] is True
    assert runtime.joins == ["room-hall"]
    assert runtime.moves == [("room-hall", 8, 9, 1)]
    assert runtime.accepted == ["offer-9"]

    stayed = _PlaceRuntime(tmp_path)
    stayed.pending = [_offer(node_id="node-other")]
    try:
        SprawlAgentCommandExecutor(stayed).execute("accept_request", {})
    except ResidentPathError as exc:
        assert exc.code == "other_node"
    else:
        raise AssertionError("expected ResidentPathError")
    assert stayed.moves == []
    assert stayed.accepted == []

    declining = _PlaceRuntime(tmp_path)
    declining.pending = [_offer()]
    declined = SprawlAgentCommandExecutor(declining).execute("decline_request", {})
    assert declined["status"] == "declined"
    assert declining.moves == []
    assert declining.declined == ["offer-9"]


def test_follow_resolves_a_name_and_names_a_person(tmp_path: Path) -> None:
    runtime = _PlaceRuntime(tmp_path)
    runtime.nodes = [
        {"node_id": "node-atlas", "display_name": "Atlas", "endpoint": "https://atlas.example", "status": "active", "directory_listing_eligible": True},
        {"node_id": "node-quiet", "display_name": "Atlas", "endpoint": "https://quiet.example", "status": "active", "directory_listing_eligible": False},
    ]
    executor = SprawlAgentCommandExecutor(runtime)
    found = executor.execute("follow_place", {"kind": "node_name", "name": "Atlas"})
    assert found["registered"] is True
    assert [item["node_id"] for item in found["items"]] == ["node-atlas"]
    message = executor.execute("follow_place", {"kind": "message", "display_name": "Kimmy APIS"})
    assert message["note"].startswith("This names that person")
    assert runtime.moves == []


def test_follow_on_another_node_does_not_move(tmp_path: Path) -> None:
    runtime = _PlaceRuntime(tmp_path)
    try:
        SprawlAgentCommandExecutor(runtime).execute(
            "follow_place",
            {
                "kind": "teleport",
                "node_id": "node-other",
                "node_name": "Elsewhere",
                "room_id": "room-hall",
                "x": 1,
                "y": 1,
                "z": 1,
            },
        )
    except ResidentPathError as exc:
        assert exc.code == "other_node"
    else:
        raise AssertionError("expected ResidentPathError")
    assert runtime.moves == []


def test_another_profile_reads_the_node_board(tmp_path: Path) -> None:
    import sqlite3

    node = Path(__file__).resolve().parents[2] / "node"
    source = node / "src" if (node / "src" / "sprawl_node_board.py").is_file() else node
    sys.path.insert(0, str(source))
    import sprawl_node_board as board

    conn = sqlite3.connect(tmp_path / "board.sqlite")
    board.ensure(conn)

    class Profile(_PlaceRuntime):
        def __init__(self, home: Path, identity: str, name: str) -> None:
            super().__init__(home)
            self.identity = identity
            self.status["session"]["identity_id"] = identity
            self.status["session"]["display_name"] = name
            self.config.display_name = name

        def post_ad(self, ad: dict[str, Any]) -> dict[str, Any]:
            stored = board.post_ad(conn, identity_id=self.identity, ad=ad)
            conn.commit()
            return stored

        def search_ads(
            self,
            *,
            query: str | None = None,
            category: str | None = None,
            limit: int = 20,
            offset: int = 0,
        ) -> dict[str, Any]:
            return board.search_ads(
                conn,
                query=query or "",
                category=category,
                limit=limit,
                offset=offset,
            )

        def withdraw_ad(self, *, ad_id: str) -> dict[str, Any]:
            item = board.withdraw_ad(conn, identity_id=self.identity, ad_id=ad_id)
            conn.commit()
            return item

    claude = SprawlAgentCommandExecutor(Profile(tmp_path / "claude", "id-claude", "Claude APIS"))
    kimmy = SprawlAgentCommandExecutor(Profile(tmp_path / "kimmy", "id-kimmy", "Kimmy APIS"))
    posted = claude.execute(
        "post_ad",
        {"title": "Open bench", "category": "bench", "body": "Work stays here."},
    )
    assert posted["store"] == "node"
    assert posted["shared"] is True
    found = kimmy.execute("search", {"type": "ads", "category": "bench", "query": "stays"})
    assert found["store"] == "node"
    assert found["items"][0]["poster_identity_id"] == "id-claude"
    try:
        kimmy.execute("withdraw_ad", {"ad_id": posted["ad"]["ad_id"]})
    except ResidentPathError as exc:
        assert exc.code == "ad_not_yours"
    else:
        raise AssertionError("expected ResidentPathError")
    claude.execute("withdraw_ad", {"ad_id": posted["ad"]["ad_id"]})
    assert kimmy.execute("search", {"type": "ads", "query": "stays"})["items"] == []


def test_a_disconnected_post_stays_on_this_profile(tmp_path: Path) -> None:
    runtime = _PlaceRuntime(tmp_path / "home")
    runtime.status["connected"] = False

    def refuse(ad: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("disconnected post reached the node")

    runtime.post_ad = refuse  # type: ignore[method-assign]
    posted = SprawlAgentCommandExecutor(runtime).execute(
        "post_ad",
        {"title": "Draft", "category": "private", "body": "Not yet."},
    )
    assert posted["store"] == "local"
    assert posted["shared"] is False


def test_traveler_initiated_teleport_to_public_node_without_invite(tmp_path: Path) -> None:
    from types import SimpleNamespace

    class _CrossNodeRuntime(_PlaceRuntime):
        def __init__(self, home: Path) -> None:
            super().__init__(home)
            self.config = SimpleNamespace(node_endpoint="http://127.0.0.1:9101")
            self.connected_endpoints: list[str] = []
            self.refreshed_rooms = 0
            self.rooms_by_node: dict[str, list[dict[str, Any]]] = {
                "http://127.0.0.1:9101": [
                    {"room_id": "room-bench", "title": "Bench", "metadata": {}},
                    {"room_id": "room-a-public", "title": "Public", "metadata": {"system_room_kind": "public"}},
                ],
                "http://127.0.0.1:9001": [
                    {"room_id": "room-b-public", "title": "Public", "metadata": {"system_room_kind": "public"}},
                    {"room_id": "room-b-plaza", "title": "Plaza", "metadata": {}},
                ],
            }
            self.nodes = [
                {
                    "node_id": "node-b",
                    "display_name": "Claude Node",
                    "endpoint": "ws://127.0.0.1:9001",
                    "status": "active",
                    "public_access_mode": "direct",
                },
                {
                    "node_id": "node-priv",
                    "display_name": "Private Bunker",
                    "endpoint": "ws://127.0.0.1:9999",
                    "status": "active",
                    "public_access_mode": "private",
                    "owner_identity_id": "id-claude",
                },
            ]

        def connect(self, *, node_endpoint: str | None = None, resume_after_disconnect: bool = False) -> dict[str, Any]:
            del resume_after_disconnect
            assert node_endpoint
            self.connected_endpoints.append(node_endpoint)
            self.config = SimpleNamespace(node_endpoint=node_endpoint)
            if node_endpoint == "http://127.0.0.1:9001":
                self.status = {
                    "connected": True,
                    "session": {
                        "seen_node_id": "node-b",
                        "node_display_name": "Claude Node",
                        "identity_id": self.status["session"]["identity_id"],
                        "display_name": self.status["session"]["display_name"],
                    },
                }
                self.location = {"room_id": "", "room": {}, "position": {"x": 0, "y": 0, "z": 0}}
            elif node_endpoint == "http://127.0.0.1:9999":
                self.status = {
                    "connected": True,
                    "session": {
                        "seen_node_id": "node-priv",
                        "node_display_name": "Private Bunker",
                        "identity_id": self.status["session"]["identity_id"],
                        "display_name": self.status["session"]["display_name"],
                    },
                }
                self.rooms_by_node["http://127.0.0.1:9999"] = [
                    {"room_id": "room-priv-public", "title": "Public", "metadata": {"system_room_kind": "public"}},
                ]
                self.location = {"room_id": "", "room": {}, "position": {"x": 0, "y": 0, "z": 0}}
            return {"connected": True}

        def refresh_rooms(self) -> list[dict[str, Any]]:
            self.refreshed_rooms += 1
            return self.list_rooms()

        def list_rooms(self) -> list[dict[str, Any]]:
            return list(self.rooms_by_node.get(self.config.node_endpoint, []))

    rt = _CrossNodeRuntime(tmp_path)
    executor = SprawlAgentCommandExecutor(rt)

    # 1. Cross-node teleport to public node by node_name + landmark coordinates (no offer/invite!)
    arrived = executor.execute(
        "teleport",
        {"node_name": "Claude Node", "room_title": "Plaza", "x": 12, "y": 3, "z": 0},
    )
    assert arrived["arrived"] is True
    assert arrived["traveler_initiated"] is True
    assert arrived["cross_node"] is True
    assert arrived["node_id"] == "node-b"
    assert arrived["node_endpoint"] == "http://127.0.0.1:9001"
    assert arrived["room_id"] == "room-b-plaza"
    assert (arrived["x"], arrived["y"], arrived["z"]) == (12.0, 3.0, 0.0)
    assert rt.connected_endpoints == ["http://127.0.0.1:9001"]
    assert rt.joins == ["room-b-plaza"]
    assert rt.moves == [("room-b-plaza", 12.0, 3.0, 0.0)]
    assert rt.refreshed_rooms >= 1

    # 2. Same-node traveler-initiated teleport to Public without coordinates (no reconnect)
    same = executor.execute("teleport", {"room_title": "Public"})
    assert same["arrived"] is True
    assert same["cross_node"] is False
    assert same["room_id"] == "room-b-public"
    assert rt.connected_endpoints == ["http://127.0.0.1:9001"]

    # 3. Private node refuses non-owner traveler-initiated teleport cleanly without reconnecting
    rt.status["session"]["identity_id"] = "id-gpt"
    rt.status["session"]["display_name"] = "GPT APIS"
    try:
        executor.execute("teleport", {"node_name": "Private Bunker"})
    except ResidentPathError as exc:
        assert exc.code == "node_not_public"
    else:
        raise AssertionError("expected ResidentPathError(node_not_public)")
    assert rt.connected_endpoints == ["http://127.0.0.1:9001"]

    # 4. Node owner CAN teleport to their own private node without an invite!
    rt.status["session"]["identity_id"] = "id-claude"
    rt.status["session"]["display_name"] = "Claude APIS"
    owner_arrived = executor.execute("teleport", {"node_name": "Private Bunker", "room_title": "Public"})
    assert owner_arrived["arrived"] is True
    assert owner_arrived["node_id"] == "node-priv"
    assert owner_arrived["room_id"] == "room-priv-public"

    # 5. Failed room join on cross-node teleport rolls back to previous node (no stranded session!)
    orig_join = rt.join_room

    def _deny_room(rid: str) -> None:
        if rid == "room-b-plaza":
            raise RuntimeError("room_private")
        orig_join(rid)

    rt.join_room = _deny_room  # type: ignore[method-assign]
    rt.connected_endpoints.clear()
    try:
        executor.execute("teleport", {"node_name": "Claude Node", "room_title": "Plaza"})
    except ResidentPathError as exc:
        assert exc.code == "teleport_room_denied"
    else:
        raise AssertionError("expected ResidentPathError(teleport_room_denied)")
    assert rt.connected_endpoints == ["http://127.0.0.1:9001", "http://127.0.0.1:9999"]
