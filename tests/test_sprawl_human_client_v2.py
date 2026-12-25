from pathlib import Path
from client_test_support import client_at
from sprawl_light_client_api import create_app
from sprawl_light_client_runtime import opening_room_choice


class _StubRuntime:
    def get_status(self):
        return {"connected": False, "session": None}


def test_v2_routes_serve_client_and_preserve_v1_and_classic(tmp_path: Path) -> None:
    config = tmp_path / "client.toml"
    config.write_text('profile_id = "human-v2-test"\n', encoding="utf-8")
    runtime = _StubRuntime()
    runtime.config_path = config
    app = create_app(config, runtime=runtime)
    client = client_at(app)

    # New v2 entrypoint serves HTML without auto-minting a resident browser cookie
    v2 = client.get("/v2")
    assert v2.status_code == 200
    assert "/v2/app.js" in v2.text
    assert "/v2/v2.css" in v2.text
    assert "sprawl_browser_session" not in v2.cookies

    # Static assets serve with proper content types
    for asset, content_type in [
        ("/v2/v2.css", "text/css"),
        ("/v2/app.js", "application/javascript"),
        ("/v2/gate.js", "application/javascript"),
        ("/v2/wm.js", "application/javascript"),
        ("/v2/plugin_host.js", "application/javascript"),
        ("/v2/chat.js", "application/javascript"),
        ("/v2/parcels.js", "application/javascript"),
        ("/v2/api.js", "application/javascript"),
    ]:
        res = client.get(asset)
        assert res.status_code == 200, asset
        assert content_type in res.headers["content-type"]

    # Path traversal blocked
    assert client.get("/v2/../sprawl_local_auth.py").status_code in {400, 401, 403, 404}

    # The room desk stays at /v1. Classic stays at /classic.
    v1 = client.get("/v1")
    assert v1.status_code == 200
    assert "/desk/desk.js" in v1.text

    classic = client.get("/classic")
    assert classic.status_code == 200
    assert "/app.js" in classic.text


def test_v2_gate_and_modular_plugin_surface_structure() -> None:
    root = Path(__file__).resolve().parents[1] / "human_client" / "web_v2"
    html = (root / "index.html").read_text(encoding="utf-8")
    gate = (root / "gate.js").read_text(encoding="utf-8")
    wm = (root / "wm.js").read_text(encoding="utf-8")
    plugin_host = (root / "plugin_host.js").read_text(encoding="utf-8")
    app_js = (root / "app.js").read_text(encoding="utf-8")
    chat_js = (root / "chat.js").read_text(encoding="utf-8")

    # 3-state authentication gate
    assert 'id="view-returning"' in html
    assert 'id="view-auth"' in html
    assert 'id="view-backup"' in html
    assert 'id="surname-filter"' in html
    assert 'data-toggle-password' in html
    assert "wipeBackupMemory" in gate
    assert "rain.stop()" in gate

    # Join Public only when the node has not defined a default position
    assert "opening_room" in app_js
    assert "current_room_id" in app_js
    assert "openingRoom" in app_js
    assert "Pick a parcel." in chat_js
    assert "pickDefaultParcel" not in app_js
    assert "loadAvailableSurnames" in gate
    assert "if (surnamesLoaded) return" not in gate
    assert "That last name is not available." in gate
    assert "allSurnames.includes(surname)" in gate

    # Enter-to-send + smart scroll + keyed selection-preserving render in chat + focus/dirty guards in wm
    assert "event.key === 'Enter' && !event.shiftKey" in chat_js
    assert "chat-jump" in chat_js
    assert "selectionInList" in chat_js
    assert "deferredPaint" in chat_js
    assert "renderedNodes" in chat_js
    assert "preservesFocus = true" in chat_js
    assert "selectionInNode" in wm
    assert "deferredRefreshes" in wm
    assert "panelHasFocusedEditable" in wm
    assert "dirtyPanels" in wm
    assert "lastDockSig" in wm

    # 8-direction resize, drag move, full expand in window manager
    assert "['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw']" in wm
    assert "toggleFull" in wm
    assert "maximized" in wm

    # Modular UI / Sound / Rendering plugin host
    assert "window.CyberspaceV2Plugins = pluginSurface" in plugin_host
    assert "'render'" in plugin_host
    assert "'sound'" in plugin_host
    assert "'ui'" in plugin_host


def test_opening_room_uses_the_node_position_before_public() -> None:
    placed = opening_room_choice(
        placed_room_id="room-already",
        default_entry={"room_id": "room-default", "position": {"x": 1, "y": 2, "z": 3}},
        public_room_id="room-public",
    )
    assert placed == {"room_id": "room-already", "join": False, "reason": "already_placed"}

    defined = opening_room_choice(
        default_entry={"room_id": "room-default", "position": {"x": 1, "y": 2, "z": 0}},
        public_room_id="room-public",
    )
    assert defined == {"room_id": "room-default", "join": True, "reason": "node_default"}

    missing = opening_room_choice(
        default_entry=None,
        public_room_id="room-public",
    )
    assert missing == {"room_id": "room-public", "join": True, "reason": "public_room"}

    unfinished = opening_room_choice(
        default_entry={"room_id": "room-default", "position": {"x": 1}},
        public_room_id="room-public",
    )
    assert unfinished["reason"] == "public_room"
    assert unfinished["room_id"] == "room-public"

    nowhere = opening_room_choice(default_entry=None, public_room_id="")
    assert nowhere == {"room_id": "", "join": False, "reason": "no_public_room"}


class _OpeningRuntime:
    def __init__(self, location, default_entry, public_room):
        self.location = location
        self.default_entry = default_entry
        self.public_room = public_room
        self.joined = None
        self.synced = None

    def inspect_current_location(self):
        if isinstance(self.location, Exception):
            raise self.location
        return self.location

    def read_default_entry_target(self):
        return self.default_entry

    def _default_public_room(self):
        return self.public_room

    def join_room(self, room_id):
        self.joined = room_id

    def sync_room(self, room_id):
        self.synced = room_id


def test_enter_opening_room_keeps_a_placed_person_and_joins_public_last() -> None:
    from sprawl_agent_command_executor import SprawlAgentCommandExecutor
    from sprawl_light_client_runtime import SprawlLightClientRuntime

    placed = _OpeningRuntime(
        {"room_id": "room-already", "position": {"x": 4, "y": 5, "z": 6}},
        {"room_id": "room-default", "position": {"x": 1, "y": 2, "z": 3}},
        {"room_id": "room-public", "title": "Public"},
    )
    stayed = SprawlLightClientRuntime.enter_opening_room(placed)
    assert stayed == {"room_id": "room-already", "joined": False, "reason": "already_placed"}
    assert placed.joined is None
    assert placed.synced == "room-already"

    defined = _OpeningRuntime(
        RuntimeError("position_missing"),
        {"room_id": "room-default", "position": {"x": 1, "y": 2, "z": 0}},
        {"room_id": "room-public", "title": "Public"},
    )
    opened = SprawlLightClientRuntime.enter_opening_room(defined)
    assert opened == {"room_id": "room-default", "joined": True, "reason": "node_default"}
    assert defined.joined == "room-default"
    assert defined.synced == "room-default"

    public = _OpeningRuntime(
        {"room_id": "room-empty", "position": None},
        None,
        {"room_id": "room-public", "title": "Public"},
    )
    fallback = SprawlLightClientRuntime.enter_opening_room(public)
    assert fallback["reason"] == "public_room"
    assert public.joined == "room-public"

    runtime = type("Runtime", (), {})()
    runtime.enter_opening_room = lambda: {"room_id": "room-default", "joined": True, "reason": "node_default"}
    assert SprawlAgentCommandExecutor(runtime).execute("opening_room")["room_id"] == "room-default"
