from __future__ import annotations

from sprawl_light_client_runtime import SprawlLightClientRuntime


class _LocationProbe:
    def __init__(self, session, item):
        self.session = session
        self.item = item
        self.actions: list[dict] = []
        self.landings: list[dict] = []
        self.room = ""

    def _active_session(self):
        return self.session

    def _invoke_node_action(self, action_id, *, payload=None, session=None):
        self.actions.append(
            {
                "action_id": action_id,
                "payload": dict(payload or {}),
                "session": session,
            }
        )
        return {"ok": True, "item": self.item}

    def _local_current_room(self, _session):
        return (self.room, "Room", None)

    def _note_landed_room(self, _session, destination_room_id, source_room_id=""):
        self.landings.append(
            {
                "destination_room_id": destination_room_id,
                "source_room_id": source_room_id,
            }
        )


def _client(item, room="room-1"):
    probe = _LocationProbe(SESSION, item)
    probe.room = room
    client = object.__new__(SprawlLightClientRuntime)
    client._active_session = probe._active_session
    client._invoke_node_action = probe._invoke_node_action
    client._local_current_room = probe._local_current_room
    client._note_landed_room = probe._note_landed_room
    client._sanitize_participant_items = lambda participants: [
        dict(item) for item in participants if isinstance(item, dict)
    ]
    client.join_room = _refuse_join
    return client, probe


def _refuse_join(*_args, **_kwargs):
    raise AssertionError("a location read does not join")


def _refuse_room(client):
    def _boom(*_args, **_kwargs):
        raise AssertionError("this read does not rewrite the local room")

    client._local_current_room = _boom
    client._note_landed_room = _boom


SESSION = {
    "participant_id": "part-1",
    "identity_id": "ident-1",
    "login_id": "login-1",
    "session_token": "token-1",
}

TRAVEL = {
    "changed": True,
    "kind": "travel",
    "prior_room_id": "room-1",
    "current_room_id": "room-2",
}


def _location(**extra):
    item = {
        "participant_id": "part-1",
        "identity_id": "ident-1",
        "room_id": "room-2",
        "position": {"x": 1.0, "y": 2.0, "z": 0.0},
    }
    item.update(extra)
    return item


def test_location_read_notes_this_profile_when_the_local_room_matches():
    item = _location(transition=dict(TRAVEL))
    client, probe = _client(item, room="room-1")
    assert client.inspect_current_location() == item
    assert probe.actions == [
        {
            "action_id": "participant.location",
            "payload": {"participant_id": "part-1"},
            "session": SESSION,
        }
    ]
    assert probe.landings == [
        {"destination_room_id": "room-2", "source_room_id": "room-1"}
    ]


def test_location_read_stay_does_not_rewrite_the_room():
    item = _location(
        room_id="room-1",
        transition={
            "changed": False,
            "kind": "none",
            "prior_room_id": None,
            "current_room_id": "room-1",
        },
    )
    client, probe = _client(item)
    _refuse_room(client)
    assert client.inspect_current_location() == item
    assert probe.actions[0]["action_id"] == "participant.location"


def test_location_read_without_a_transition_does_not_rewrite_the_room():
    item = _location()
    client, probe = _client(item)
    _refuse_room(client)
    assert client.inspect_current_location() == item


def test_location_read_without_a_prior_room_does_not_rewrite():
    item = _location(
        transition={
            "changed": True,
            "kind": "ordinary",
            "prior_room_id": None,
            "current_room_id": "room-2",
        }
    )
    client, probe = _client(item)
    _refuse_room(client)
    assert client.inspect_current_location() == item


def test_location_read_from_another_room_does_not_rewrite_the_local_room():
    item = _location(transition=dict(TRAVEL))
    client, probe = _client(item, room="room-9")
    assert client.inspect_current_location() == item
    assert probe.landings == []
