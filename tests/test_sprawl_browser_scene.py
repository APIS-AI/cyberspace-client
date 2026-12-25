"""Scene control reads a scene card and does not join or create a room."""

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


def test_show_scene_reads_scene_card_without_joining():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function showScene(")
    assert "runAgentCommand('scene'" in body
    for call in JOIN_CALLS:
        assert call not in body, f"showScene must not call {call}"
    assert "Scene" in source


def test_bootstrap_connected_session_still_does_not_join_or_create():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function bootstrapConnectedSession()")
    for call in JOIN_CALLS:
        assert call not in body, f"bootstrapConnectedSession must not call {call}"


def test_scene_button_follows_a_movement_card_without_joining():
    source = APP_JS.read_text(encoding="utf-8")
    start = source.find("const sceneButton = document.createElement('button')")
    end = source.find("insertAdjacentElement('afterend', sceneButton)")
    assert start != -1 and end > start
    button = source[start:end]
    assert "showScene('movement_state')" in button
    body = _function_body(source, "async function showScene(")
    assert "runAgentCommand('scene'" in body
    assert "followMovementCard(" in body
    for call in JOIN_CALLS:
        assert call not in body, f"showScene must not call {call}"
    landing = _function_body(source, "function movementCardLanding(")
    assert "movement_state" in landing
    assert "transition.changed !== true" in landing
    assert "current_room_id" in landing
    assert landing.index("current_room_id") < landing.index("prior_room_id")
    assert "here !== priorRoomId" in landing
    for call in JOIN_CALLS:
        assert call not in landing, f"movementCardLanding must not call {call}"
    follow = _function_body(source, "async function followMovementCard(")
    assert "movementCardLanding(" in follow
    assert "selectedRoomId || state.currentParticipantLocation?.room_id" in follow
    assert "delete previous.room" in follow
    assert "selectedRoomId = landedRoomId" in follow
    assert "refreshSelectedRoom(" in follow
    for call in JOIN_CALLS:
        assert call not in follow, f"followMovementCard must not call {call}"
