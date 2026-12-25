from __future__ import annotations

import sqlite3

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


class _TraverseProbe:
    def __init__(self, session, item):
        self.session = session
        self.item = item
        self.requests: list[dict] = []
        self.outbox: list[dict] = []
        self.landings: list[dict] = []

    def _active_session(self):
        return self.session

    def _auth_proof(self, session):
        return "proof-1"

    def _note_landed_room(self, session, destination_room_id, source_room_id=""):
        self.landings.append(
            {
                "session": session,
                "destination_room_id": destination_room_id,
                "source_room_id": source_room_id,
            }
        )

    def _request(self, method, path, body, headers=None):
        self.requests.append(
            {
                "method": method,
                "path": path,
                "body": body,
                "headers": dict(headers or {}),
            }
        )
        return {"ok": True, "item": self.item}

    def _record_outbox(self, action, payload, *, status):
        self.outbox.append({"action": action, "payload": dict(payload), "status": status})


def _client(session, item=None):
    probe = _TraverseProbe(session, item)
    client = object.__new__(SprawlLightClientRuntime)
    client._active_session = probe._active_session
    client._auth_proof = probe._auth_proof
    client._request = probe._request
    client._record_outbox = probe._record_outbox
    client._note_landed_room = probe._note_landed_room
    return client, probe


SESSION = {
    "participant_id": "part-1",
    "identity_id": "ident-1",
    "login_id": "login-1",
    "session_token": "token-1",
}


def test_traverse_portal_part_posts_and_records_outbox():
    item = {"traversed": True, "destination_room_id": "room-2"}
    client, probe = _client(SESSION, item=item)
    result = client.traverse_portal_part(portal_id="portal-1")
    assert result == {"traversed": True, "destination_room_id": "room-2"}
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/portal_parts/portal-1/traverse",
            "body": {
                "participant_id": "part-1",
                "identity_id": "ident-1",
                "auth_proof": "proof-1",
            },
            "headers": {},
        }
    ]
    assert "room_id" not in probe.requests[0]["body"]
    assert probe.outbox == [
        {
            "action": "participant.portal_traverse",
            "status": "completed",
            "payload": {"portal_id": "portal-1"},
        }
    ]
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "",
        }
    ]


def test_traverse_portal_part_without_destination_still_posts_and_skips_landing():
    item = {"traversed": True}
    client, probe = _client(SESSION, item=item)
    result = client.traverse_portal_part(portal_id="portal-1")
    assert result == {"traversed": True}
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/portal_parts/portal-1/traverse",
            "body": {
                "participant_id": "part-1",
                "identity_id": "ident-1",
                "auth_proof": "proof-1",
            },
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "participant.portal_traverse",
            "status": "completed",
            "payload": {"portal_id": "portal-1"},
        }
    ]
    assert probe.landings == []


def test_traverse_portal_part_empty_portal_id_raises_and_skips_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^portal_id_missing$"):
        client.traverse_portal_part(portal_id="")
    assert probe.requests == []
    assert probe.outbox == []


def test_traverse_portal_part_blank_portal_id_raises_and_skips_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^portal_id_missing$"):
        client.traverse_portal_part(portal_id="   ")
    assert probe.requests == []
    assert probe.outbox == []


def test_traverse_portal_part_without_session_raises_and_skips_request():
    client, probe = _client(session=None)
    with pytest.raises(RuntimeError, match="^no_active_client_session$"):
        client.traverse_portal_part(portal_id="portal-1")
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.landings == []


def test_traverse_portal_part_forwards_source_room():
    item = {
        "destination_room_id": "room-2",
        "source_room_id": "room-1",
        "position": {"x": 1.0, "y": 2.0, "z": 3.0},
    }
    client, probe = _client(SESSION, item=item)
    result = client.traverse_portal_part(portal_id="portal-1")
    assert result["source_room_id"] == "room-1"
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]


def test_traverse_portal_part_prefers_the_transition_room():
    item = {
        "destination_room_id": "room-old",
        "source_room_id": "room-other",
        "transition": {
            "changed": True,
            "kind": "portal",
            "prior_room_id": "room-1",
            "current_room_id": "room-2",
        },
    }
    client, probe = _client(SESSION, item=item)
    result = client.traverse_portal_part(portal_id="portal-1")
    assert result["transition"]["current_room_id"] == "room-2"
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]
    assert probe.outbox == [
        {
            "action": "participant.portal_traverse",
            "status": "completed",
            "payload": {"portal_id": "portal-1"},
        }
    ]


def test_traverse_portal_part_blank_transition_room_keeps_the_named_rooms():
    item = {
        "destination_room_id": "room-2",
        "source_room_id": "room-1",
        "transition": {"kind": "portal", "current_room_id": "   "},
    }
    client, probe = _client(SESSION, item=item)
    client.traverse_portal_part(portal_id="portal-1")
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]


def test_traverse_portal_part_unchanged_transition_does_not_invent_a_source():
    item = {
        "destination_room_id": "room-2",
        "source_room_id": "room-1",
        "transition": {
            "changed": False,
            "kind": "portal",
            "prior_room_id": None,
            "current_room_id": "room-2",
        },
    }
    client, probe = _client(SESSION, item=item)
    client.traverse_portal_part(portal_id="portal-1")
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "",
        }
    ]


def _runtime(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Explorer"',
                'identity_kind = "agent"',
                "",
                "[node]",
                'endpoint = "http://127.0.0.1:9001"',
                "",
                "[registry]",
                'endpoint = "http://127.0.0.1:9002"',
                "",
                "[storage]",
                'client_home = "."',
                'state_db = "state/client.sqlite"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return SprawlLightClientRuntime.from_config(config_path)


def _memberships(runtime, identity_id):
    with sqlite3.connect(runtime.paths.state_db) as conn:
        rows = conn.execute(
            """
            SELECT room_id, membership_state
            FROM room_memberships
            WHERE identity_id = ?
            """,
            (identity_id,),
        ).fetchall()
    return {row[0]: row[1] for row in rows}


def test_note_landed_room_becomes_current_and_marks_source_left(tmp_path):
    runtime = _runtime(tmp_path)
    session = {"participant_id": "part-1", "identity_id": "id-1", "display_name": "Explorer"}
    runtime._note_joined_room(session, "room-1")
    runtime._note_landed_room(session, "room-2", "room-1")
    assert runtime._local_current_room(session)[0] == "room-2"
    assert _memberships(runtime, "id-1") == {"room-1": "left", "room-2": "joined"}


def test_note_landed_room_same_room_stays_joined(tmp_path):
    runtime = _runtime(tmp_path)
    session = {"participant_id": "part-1", "identity_id": "id-1", "display_name": "Explorer"}
    runtime._note_joined_room(session, "room-1")
    runtime._note_landed_room(session, "room-1", "room-1")
    assert runtime._local_current_room(session)[0] == "room-1"
    assert _memberships(runtime, "id-1") == {"room-1": "joined"}


def test_note_landed_room_without_source_keeps_the_previous_membership(tmp_path):
    runtime = _runtime(tmp_path)
    session = {"participant_id": "part-1", "identity_id": "id-1", "display_name": "Explorer"}
    runtime._note_joined_room(session, "room-1")
    runtime._note_landed_room(session, "room-2", "")
    assert runtime._local_current_room(session)[0] == "room-2"
    assert _memberships(runtime, "id-1")["room-1"] == "joined"
    assert _memberships(runtime, "id-1")["room-2"] == "joined"


def test_note_landed_room_blank_destination_leaves_the_current_room(tmp_path):
    runtime = _runtime(tmp_path)
    session = {"participant_id": "part-1", "identity_id": "id-1", "display_name": "Explorer"}
    runtime._note_joined_room(session, "room-1")
    runtime._note_landed_room(session, "   ", "room-1")
    assert runtime._local_current_room(session)[0] == "room-1"
    assert _memberships(runtime, "id-1") == {"room-1": "joined"}
