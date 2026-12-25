"""Stream controls pull a stored channel and do not join or write the message list."""

from pathlib import Path


APP_JS = Path(__file__).resolve().parents[1] / "app.js"
JOIN_CALLS = ("openRoom(", "joinRoom(", "createRoom(")
WRITE_CALLS = ("currentRoomMessages", "syncRoom(", "sendSelectedRoomMessage(")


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


def test_stream_buttons_pull_both_channels_without_joining():
    source = APP_JS.read_text(encoding="utf-8")
    start = source.find("const streamButton = document.createElement('button')")
    end = source.find("streamButton.insertAdjacentElement('afterend', positionsButton)")
    assert start != -1 and end > start
    buttons = source[start:end]
    assert "pullResidentStream('room_messages')" in buttons
    assert "pullResidentStream('positions')" in buttons
    assert "textContent = 'Stream'" in buttons
    assert "textContent = 'Positions'" in buttons
    for call in JOIN_CALLS + WRITE_CALLS:
        assert call not in buttons, f"stream buttons must not call {call}"


def test_pull_keeps_the_cursor_on_the_page_and_does_not_write():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function pullResidentStream(")
    assert "runAgentCommand('stream'" in body
    assert "start_at_now: true" in body
    assert "cursor: kept" in body
    assert "streamCursors[channel] = next" in body
    assert "room_messages" in body
    assert "positions" in body
    assert "room_id" not in body
    for call in JOIN_CALLS + WRITE_CALLS:
        assert call not in body, f"pullResidentStream must not call {call}"
    kept = _function_body(source, "function keptStreamCursor(")
    assert "scope !== here" in kept
    assert "return null" in kept
    for call in JOIN_CALLS + WRITE_CALLS:
        assert call not in kept, f"keptStreamCursor must not call {call}"


def test_an_expired_cursor_drops_that_channel_and_shows_the_boundary():
    source = APP_JS.read_text(encoding="utf-8")
    body = _function_body(source, "async function pullResidentStream(")
    expired = body.find("detail.code === 'cursor_expired'")
    thrown = body.find("throw err")
    dropped = body.find("delete state.streamCursors[channel]")
    shown = body.find("JSON.stringify(expired, null, 2)")
    assert 0 <= expired < thrown < dropped < shown
    for call in JOIN_CALLS + WRITE_CALLS:
        assert call not in body, f"an expired pull must not call {call}"
    api = _function_body(source, "async function api(")
    assert "err.detail = detail" in api
