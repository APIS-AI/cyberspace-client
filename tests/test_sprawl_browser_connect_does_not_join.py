"""Connect bootstrap must not join or create a room."""

from pathlib import Path


APP_JS = Path(__file__).resolve().parents[1] / "app.js"
JOIN_CALLS = ("openRoom(", "joinRoom(", "createRoom(")


def _bootstrap_body(source: str) -> str:
    marker = "async function bootstrapConnectedSession()"
    start = source.find(marker)
    assert start != -1, "bootstrapConnectedSession not found"
    brace = source.find("{", start)
    assert brace != -1, "bootstrapConnectedSession body not found"
    depth = 0
    for index in range(brace, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[brace + 1 : index]
    raise AssertionError("bootstrapConnectedSession body did not close")


def test_bootstrap_connected_session_does_not_join_or_create():
    source = APP_JS.read_text(encoding="utf-8")
    body = _bootstrap_body(source)
    for call in JOIN_CALLS:
        assert call not in body, f"bootstrapConnectedSession must not call {call}"
    remainder = source.replace(body, "", 1)
    for call in JOIN_CALLS:
        assert call in remainder, f"{call} must remain available outside connect bootstrap"
    assert "openRoom(room.room_id)" in remainder
    assert "joinRoom(room.room_id)" in remainder
    assert "createRoom(" in remainder
