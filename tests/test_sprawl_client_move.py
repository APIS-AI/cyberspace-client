from __future__ import annotations

import json

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


class _MoveProbe:
    def __init__(self, session, item):
        self.session = session
        self.item = item
        self.requests: list[dict] = []
        self.actions: list[dict] = []
        self.outbox: list[dict] = []
        self.landings: list[dict] = []

    def _note_landed_room(self, session, destination_room_id, source_room_id=""):
        self.landings.append(
            {
                "session": session,
                "destination_room_id": destination_room_id,
                "source_room_id": source_room_id,
            }
        )

    def _active_session(self):
        return self.session

    def _auth_proof(self, session):
        return "proof-1"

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

    def _invoke_node_action(self, action_id, *, payload=None, session=None):
        self.actions.append(
            {
                "action_id": action_id,
                "payload": dict(payload or {}),
                "session": session,
            }
        )
        return {"ok": True, "item": self.item}


def _client(session, item=None):
    probe = _MoveProbe(session, item)
    client = object.__new__(SprawlLightClientRuntime)
    client._active_session = probe._active_session
    client._auth_proof = probe._auth_proof
    client._request = probe._request
    client._record_outbox = probe._record_outbox
    client._invoke_node_action = probe._invoke_node_action
    client._note_landed_room = probe._note_landed_room
    return client, probe


SESSION = {
    "participant_id": "part-1",
    "identity_id": "ident-1",
    "login_id": "login-1",
    "session_token": "token-1",
}


def test_apply_move_intent_delta_posts_and_records_outbox():
    client, probe = _client(SESSION, item={"moved": True})
    result = client.apply_move_intent(
        room_id="room-1",
        form="delta",
        dx=1,
        dy=2,
        dz=0,
    )
    assert result == {"moved": True}
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/rooms/room-1/move",
            "body": {
                "participant_id": "part-1",
                "identity_id": "ident-1",
                "auth_proof": "proof-1",
                "form": "delta",
                "movement_mode": "walk",
                "dx": 1,
                "dy": 2,
                "dz": 0,
            },
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "participant.move",
            "status": "completed",
            "payload": {
                "room_id": "room-1",
                "form": "delta",
                "dx": 1,
                "dy": 2,
                "dz": 0,
            },
        }
    ]
    assert probe.landings == []


def test_apply_move_intent_absolute_posts_targets_without_delta_axes():
    client, probe = _client(SESSION, item={"moved": True})
    result = client.apply_move_intent(
        room_id="room-9",
        form="absolute",
        target_x=4,
        target_y=5,
        target_z=6,
        movement_mode="run",
    )
    assert result == {"moved": True}
    assert len(probe.requests) == 1
    request = probe.requests[0]
    assert request["method"] == "POST"
    assert request["path"] == "/rooms/room-9/move"
    assert request["headers"] == {}
    body = request["body"]
    assert body["participant_id"] == "part-1"
    assert body["identity_id"] == "ident-1"
    assert body["auth_proof"] == "proof-1"
    assert body["form"] == "absolute"
    assert body["movement_mode"] == "run"
    assert body["target_x"] == 4
    assert body["target_y"] == 5
    assert body["target_z"] == 6
    assert "dx" not in body
    assert "dy" not in body
    assert "dz" not in body
    assert probe.outbox == [
        {
            "action": "participant.move",
            "status": "completed",
            "payload": {
                "room_id": "room-9",
                "form": "absolute",
                "target_x": 4,
                "target_y": 5,
                "target_z": 6,
            },
        }
    ]


def test_apply_move_intent_missing_dz_raises_and_skips_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^intent_missing$"):
        client.apply_move_intent(room_id="room-1", form="delta", dx=1, dy=2, dz=None)
    assert probe.requests == []
    assert probe.outbox == []


def test_apply_move_intent_empty_room_id_raises_and_skips_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^room_id_missing$"):
        client.apply_move_intent(room_id="   ", form="delta", dx=1, dy=2, dz=3)
    assert probe.requests == []
    assert probe.outbox == []


def test_apply_move_intent_without_session_raises_and_skips_request():
    client, probe = _client(session=None)
    with pytest.raises(RuntimeError, match="^no_active_client_session$"):
        client.apply_move_intent(room_id="room-1", form="delta", dx=1, dy=2, dz=3)
    assert probe.requests == []
    assert probe.outbox == []


def test_apply_move_intent_records_a_changed_room():
    item = {
        "room_id": "room-2",
        "transition": {
            "changed": True,
            "kind": "ordinary",
            "prior_room_id": "room-1",
            "current_room_id": "room-2",
        },
    }
    client, probe = _client(SESSION, item=item)
    result = client.apply_move_intent(room_id="room-1", form="delta", dx=1, dy=0, dz=0)
    assert result["transition"]["kind"] == "ordinary"
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]
    assert probe.outbox[0]["payload"]["room_id"] == "room-1"


def test_apply_move_intent_records_a_home_landing():
    item = {
        "room_id": "home",
        "transition": {
            "changed": True,
            "kind": "home",
            "prior_room_id": "room-1",
            "current_room_id": "home",
        },
    }
    client, probe = _client(SESSION, item=item)
    client.apply_move_intent(room_id="room-1", form="absolute", target_x=1, target_y=1, target_z=1)
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "home",
            "source_room_id": "room-1",
        }
    ]


def test_apply_move_intent_stay_does_not_rewrite_the_room():
    item = {
        "room_id": "room-1",
        "transition": {
            "changed": False,
            "kind": "none",
            "prior_room_id": None,
            "current_room_id": "room-1",
        },
    }
    client, probe = _client(SESSION, item=item)
    client.apply_move_intent(room_id="room-1", form="delta", dx=0, dy=0, dz=0)
    assert probe.landings == []


def test_apply_move_intent_blank_prior_uses_the_named_room():
    item = {
        "transition": {
            "changed": True,
            "kind": "ordinary",
            "prior_room_id": None,
            "current_room_id": "room-2",
        },
    }
    client, probe = _client(SESSION, item=item)
    client.apply_move_intent(room_id="room-1", form="delta", dx=1, dy=0, dz=0)
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]


def test_set_position_notes_a_changed_room():
    item = {
        "changed": True,
        "kind": "ordinary",
        "prior_room_id": "room-1",
        "current_room_id": "room-2",
    }
    client, probe = _client(SESSION, item=item)
    result = client.set_current_participant_position(room_id="room-1", x=11, y=5, z=1)
    assert result["item"] == item
    assert probe.requests[0]["path"] == "/rooms/room-1/positions/participants"
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]


def test_set_position_stay_does_not_rewrite_the_room():
    item = {
        "changed": False,
        "kind": "none",
        "prior_room_id": None,
        "current_room_id": "room-1",
    }
    client, probe = _client(SESSION, item=item)
    client.set_current_participant_position(room_id="room-1", x=2, y=2, z=1)
    assert probe.landings == []


def test_go_home_notes_a_changed_room():
    item = {
        "transition": {
            "changed": True,
            "kind": "home",
            "prior_room_id": "room-1",
            "current_room_id": "home",
        },
    }
    client, probe = _client(SESSION, item=item)
    result = client.go_home(reason="manual")
    assert result["transition"]["kind"] == "home"
    assert probe.actions == [
        {
            "action_id": "participant.go_home",
            "payload": {"participant_id": "part-1", "reason": "manual"},
            "session": SESSION,
        }
    ]
    assert probe.outbox == [
        {"action": "participant.go_home", "payload": {"reason": "manual"}, "status": "completed"}
    ]
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "home",
            "source_room_id": "room-1",
        }
    ]


def test_go_home_stay_does_not_rewrite_the_room():
    item = {
        "transition": {
            "changed": False,
            "kind": "home",
            "prior_room_id": None,
            "current_room_id": "home",
        },
    }
    client, probe = _client(SESSION, item=item)
    client.go_home()
    assert probe.landings == []
    assert probe.outbox[0]["payload"] == {"reason": "manual"}


def test_go_home_without_transition_does_not_rewrite_the_room():
    client, probe = _client(SESSION, item={"location": {"room_id": "home"}})
    result = client.go_home()
    assert result["location"]["room_id"] == "home"
    assert probe.landings == []


def _travel_client(current_room="room-1"):
    client, probe = _client(SESSION)
    client._local_current_room = lambda session: (current_room, "Room", None)
    return client, probe


def _travel_message(kind, payload, *, timestamp="", message_id="m1", participant_id="part-1"):
    body = {
        "event_kind": kind,
        "payload": {"participant_id": participant_id, "identity_id": "ident-1", **payload},
    }
    return {
        "message_kind": "topology",
        "timestamp": timestamp,
        "message_id": message_id,
        "body": json.dumps(body),
    }


def test_completed_travel_notes_a_changed_room():
    client, probe = _travel_client()
    client._note_completed_travel(
        SESSION,
        [
            _travel_message(
                "participant.travel_completed",
                {
                    "source_room_id": "room-1",
                    "transition": {
                        "changed": True,
                        "kind": "travel",
                        "prior_room_id": "room-1",
                        "current_room_id": "room-2",
                    },
                },
            )
        ],
    )
    assert probe.landings == [
        {
            "session": SESSION,
            "destination_room_id": "room-2",
            "source_room_id": "room-1",
        }
    ]


def test_completed_travel_stay_does_not_rewrite_the_room():
    client, probe = _travel_client()
    client._note_completed_travel(
        SESSION,
        [
            _travel_message(
                "participant.travel_completed",
                {
                    "source_room_id": "room-1",
                    "transition": {
                        "changed": False,
                        "kind": "none",
                        "prior_room_id": None,
                        "current_room_id": "room-1",
                    },
                },
            )
        ],
    )
    assert probe.landings == []


def test_failed_or_foreign_travel_does_not_rewrite_the_room():
    client, probe = _travel_client()
    client._note_completed_travel(
        SESSION,
        [
            _travel_message(
                "participant.travel_failed",
                {"source_room_id": "room-1", "failure_reason": "position_outside_rooms"},
                message_id="fail",
            ),
            _travel_message(
                "participant.travel_completed",
                {
                    "source_room_id": "room-1",
                    "transition": {
                        "changed": True,
                        "kind": "travel",
                        "prior_room_id": "room-1",
                        "current_room_id": "room-2",
                    },
                },
                participant_id="someone-else",
                message_id="other",
            ),
        ],
    )
    assert probe.landings == []


def test_a_newer_crossing_hides_an_older_journey():
    client, probe = _travel_client()
    client._note_completed_travel(
        SESSION,
        [
            _travel_message(
                "participant.travel_completed",
                {
                    "source_room_id": "room-1",
                    "transition": {
                        "changed": True,
                        "kind": "travel",
                        "prior_room_id": "room-1",
                        "current_room_id": "room-2",
                    },
                },
                timestamp="2026-10-14T00:00:00+00:00",
                message_id="travel",
            ),
            _travel_message(
                "participant.room_changed",
                {
                    "source_room_id": "room-2",
                    "transition": {
                        "changed": True,
                        "kind": "ordinary",
                        "prior_room_id": "room-2",
                        "current_room_id": "room-1",
                    },
                },
                timestamp="2026-10-14T00:00:01+00:00",
                message_id="walk",
            ),
        ],
    )
    assert probe.landings == []


def test_a_journey_from_another_room_does_not_rewrite_the_local_room():
    client, probe = _travel_client(current_room="room-9")
    client._note_completed_travel(
        SESSION,
        [
            _travel_message(
                "participant.travel_completed",
                {
                    "source_room_id": "room-1",
                    "transition": {
                        "changed": True,
                        "kind": "travel",
                        "prior_room_id": "room-1",
                        "current_room_id": "room-2",
                    },
                },
            )
        ],
    )
    assert probe.landings == []


class _MembershipConn:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, *args, **kwargs):
        return self

    def fetchone(self):
        return {"updated_at": "2026-10-14T12:00:00+00:00"}


def test_a_journey_older_than_the_local_join_is_left_alone():
    client, probe = _travel_client()
    client.paths = type("Paths", (), {"state_db": "state.db"})()
    client._connect = lambda path: _MembershipConn()
    client._note_completed_travel(
        SESSION,
        [
            _travel_message(
                "participant.travel_completed",
                {
                    "source_room_id": "room-1",
                    "transition": {
                        "changed": True,
                        "kind": "travel",
                        "prior_room_id": "room-1",
                        "current_room_id": "room-2",
                    },
                },
                timestamp="2026-10-14T11:00:00+00:00",
            )
        ],
    )
    assert probe.landings == []
