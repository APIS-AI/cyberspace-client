"""Arrow controls post a delta move and do not join or create a room."""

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


def test_move_participant_delta_posts_delta_move():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function moveParticipantDelta(")
    assert "runAgentCommand('move'" in body
    assert "form: 'delta'" in body
    assert "current_room_id" in body
    assert body.index("current_room_id") < body.index("moved.room_id")
    assert "transition.changed" in body
    assert "delete previous.room" in body
    assert "selectedRoomId = storedRoomId" in body
    assert "set_participant_position" not in body
    for call in JOIN_CALLS:
        assert call not in body, f"moveParticipantDelta must not call {call}"
    assert "Moves 1 meter at a time." in source


def test_send_participant_home_follows_the_transition_room():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function sendParticipantHome()")
    assert "runAgentCommand('go_home'" in body
    assert "current_room_id" in body
    assert body.index("current_room_id") < body.index("location.room_id")
    assert "transition.changed" in body
    assert "delete previous.room" in body
    assert "selectedRoomId = landedRoomId" in body
    for call in JOIN_CALLS:
        assert call not in body, f"sendParticipantHome must not call {call}"


def test_bootstrap_connected_session_still_does_not_join_or_create():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function bootstrapConnectedSession()")
    for call in JOIN_CALLS:
        assert call not in body, f"bootstrapConnectedSession must not call {call}"


def test_room_snapshot_follows_a_completed_journey():
    source = APP_JS.read_text(encoding="utf-8")
    landing = _function_body(source, "function completedTravelLanding(")
    assert "participant.travel_completed" in landing
    assert "participant.travel_failed" in landing
    assert "transition.changed !== true" in landing
    assert landing.index("current_room_id") < landing.index("source_room_id")
    assert "location.room_id" not in landing
    assert "here !== priorRoomId" in landing
    for call in JOIN_CALLS:
        assert call not in landing, f"completedTravelLanding must not call {call}"
    body = _function_body(source, "async function followCompletedTravel(")
    assert "completedTravelLanding(" in body
    assert "currentParticipantLocation?.room_id" in body
    assert body.index("completedTravelLanding(") < body.index("currentParticipantLocation?.room_id")
    assert "delete previous.room" in body
    assert "selectedRoomId = landedRoomId" in body
    assert "refreshSelectedRoom(" in body
    for call in JOIN_CALLS:
        assert call not in body, f"followCompletedTravel must not call {call}"
    refresh = source[
        source.find("async function refreshSelectedRoom("):
        source.find("async function refreshRoomObjectChannels(")
    ]
    assert "followCompletedTravel(" in refresh
    for call in JOIN_CALLS:
        assert call not in refresh, f"refreshSelectedRoom must not call {call}"


def test_room_snapshot_follows_a_location_landing():
    source = APP_JS.read_text(encoding="utf-8")
    landing = _function_body(source, "function locationLanding(")
    assert "transition.changed !== true" in landing
    assert "namedParticipant !== ownParticipant" in landing
    assert "namedIdentity !== ownIdentity" in landing
    assert landing.index("current_room_id") < landing.index("prior_room_id")
    assert "location.room_id" in landing
    assert "locationRoomId !== currentRoomId" in landing
    assert "!priorRoomId" in landing
    assert "here !== priorRoomId" in landing
    for call in JOIN_CALLS:
        assert call not in landing, f"locationLanding must not call {call}"
    body = _function_body(source, "async function followLocationLanding(")
    assert "locationLanding(" in body
    assert "delete previous.room" in body
    assert "selectedRoomId = landedRoomId" in body
    assert "refreshSelectedRoom(" in body
    for call in JOIN_CALLS:
        assert call not in body, f"followLocationLanding must not call {call}"
    refresh = source[
        source.find("async function refreshSelectedRoom("):
        source.find("async function refreshRoomObjectChannels(")
    ]
    assert refresh.index("followLocationLanding(") < refresh.index("followCompletedTravel(")
    for call in JOIN_CALLS:
        assert call not in refresh, f"refreshSelectedRoom must not call {call}"
