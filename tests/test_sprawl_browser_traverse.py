"""Portal controls post a traverse and do not join or create a room."""

from pathlib import Path


APP_JS = Path(__file__).resolve().parents[1] / "app.js"
JOIN_CALLS = ("openRoom(", "joinRoom(", "createRoom(")


def _function_body(source: str, marker: str) -> str:
    start = source.find(marker)
    assert start != -1, f"{marker} not found"
    brace = source.find("{", start)
    assert brace != -1, f"{marker} body not found"
    depth = 0
    for index in range(brace, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[brace + 1 : index]
    raise AssertionError(f"{marker} body did not close")


def test_traverse_portal_posts_portal_id_and_keeps_the_landed_room():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function traversePortal(")
    assert "runAgentCommand('traverse'" in body
    assert "portal_id: portal" in body
    assert "current_room_id" in body
    assert body.index("current_room_id") < body.index("destination_room_id")
    assert "delete previous.room" in body
    assert "selectedRoomId = destinationRoomId" in body
    for call in JOIN_CALLS:
        assert call not in body, f"traversePortal must not call {call}"
    controls = _function_body(source, "function renderMovementControls(")
    assert "currentRoomPortalParts" in controls
    assert "Traverse this portal" in controls


def test_current_room_portal_parts_keep_only_this_room():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "function currentRoomPortalParts(")
    assert "part.room_id" in body
    assert "part.portal_id" in body
    assert "is_placed === false" in body
    for call in JOIN_CALLS:
        assert call not in body


def test_bootstrap_connected_session_still_does_not_join_or_create():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function bootstrapConnectedSession()")
    for call in JOIN_CALLS:
        assert call not in body, f"bootstrapConnectedSession must not call {call}"
