from __future__ import annotations

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


class _SceneFetchProbe:
    def __init__(self, session, card_body):
        self.session = session
        self.card_body = card_body
        self.requests: list[dict] = []
        self.subscription_features: list = []

    def _subscription_headers(self, feature=None):
        self.subscription_features.append(feature)
        return {"X-Sprawl-Subscriptions": "room_presence"}

    def _local_active_session(self):
        return self.session

    def _request(self, method, path, body, headers):
        self.requests.append(
            {
                "method": method,
                "path": path,
                "body": body,
                "headers": dict(headers or {}),
            }
        )
        return {"ok": True, "card": self.card_body}


def _client(session, card_body):
    probe = _SceneFetchProbe(session, card_body)
    client = object.__new__(SprawlLightClientRuntime)
    client._subscription_headers = probe._subscription_headers
    client._local_active_session = probe._local_active_session
    client._request = probe._request
    return client, probe


def test_fetch_scene_card_world_returns_card_dict():
    card = {"kind": "world", "revision": 4}
    client, probe = _client(session=None, card_body=card)
    assert client.fetch_scene_card("world") == card
    assert probe.requests == [
        {
            "method": "GET",
            "path": "/scene/world",
            "body": None,
            "headers": {"X-Sprawl-Subscriptions": "room_presence"},
        }
    ]
    assert probe.subscription_features == ["room_presence"]


def test_fetch_scene_card_current_room_sends_login_headers():
    card = {"kind": "current_room", "room_id": "room-1"}
    session = {"login_id": "login-1", "session_token": "token-1"}
    client, probe = _client(session=session, card_body=card)
    assert client.fetch_scene_card("current_room", room_id="room-1") == card
    assert probe.requests == [
        {
            "method": "GET",
            "path": "/scene/current_room?room_id=room-1",
            "body": None,
            "headers": {
                "X-Sprawl-Subscriptions": "room_presence",
                "X-Sprawl-Login-Id": "login-1",
                "X-Sprawl-Session-Token": "token-1",
            },
        }
    ]


def test_fetch_scene_card_empty_card_does_not_request():
    client, probe = _client(session={"login_id": "login-1", "session_token": "token-1"}, card_body={})
    with pytest.raises(RuntimeError, match="^scene_card_required$"):
        client.fetch_scene_card("")
    with pytest.raises(RuntimeError, match="^scene_card_required$"):
        client.fetch_scene_card("   ")
    assert probe.requests == []


def test_fetch_scene_card_without_session_still_requests_world():
    client, probe = _client(session=None, card_body={"kind": "world"})
    assert client.fetch_scene_card("world") == {"kind": "world"}
    assert len(probe.requests) == 1
    request = probe.requests[0]
    assert request["method"] == "GET"
    assert request["path"] == "/scene/world"
    assert "X-Sprawl-Login-Id" not in request["headers"]
    assert "X-Sprawl-Session-Token" not in request["headers"]


def test_fetch_scene_card_adds_since_and_skips_blank_query_values():
    client, probe = _client(session=None, card_body={"kind": "world"})
    client.fetch_scene_card("world", room_id="", since="cursor-9")
    assert probe.requests[0]["path"] == "/scene/world?since=cursor-9"
    client.fetch_scene_card("current_room", room_id="room-1", since="cursor-9")
    assert probe.requests[1]["path"] == "/scene/current_room?room_id=room-1&since=cursor-9"


def test_fetch_scene_card_missing_card_payload_returns_empty_dict():
    client, probe = _client(session=None, card_body=None)
    assert client.fetch_scene_card("world") == {}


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


def _movement_card(items):
    return {"kind": "scene_card", "card": "movement_state", "items": items}


def _row(participant_id, transition):
    return {
        "participant_id": participant_id,
        "position": {"x": 1.0, "y": 2.0, "z": 0.0},
        "transition": transition,
    }


def _refuse_room(client):
    def _boom(*_args, **_kwargs):
        raise AssertionError("this card does not read or rewrite the local room")

    client._local_current_room = _boom
    client._note_landed_room = _boom


def _track_room(client, probe, room):
    probe.landings = []
    probe.room = room

    def _local_current_room(_session):
        return (probe.room, "Room", None)

    def _note_landed_room(_session, destination_room_id, source_room_id=""):
        probe.landings.append(
            {
                "destination_room_id": destination_room_id,
                "source_room_id": source_room_id,
            }
        )

    client._local_current_room = _local_current_room
    client._note_landed_room = _note_landed_room


def test_movement_card_notes_this_profile_when_the_local_room_matches():
    card = _movement_card(
        [
            _row(
                "someone-else",
                {
                    "changed": True,
                    "kind": "ordinary",
                    "prior_room_id": "room-1",
                    "current_room_id": "room-9",
                },
            ),
            _row("part-1", TRAVEL),
        ]
    )
    client, probe = _client(SESSION, card)
    _track_room(client, probe, "room-1")
    assert client.fetch_scene_card("movement_state") == card
    assert probe.requests[0]["path"] == "/scene/movement_state"
    assert probe.landings == [
        {"destination_room_id": "room-2", "source_room_id": "room-1"}
    ]


def test_movement_card_stay_does_not_rewrite_the_room():
    card = _movement_card(
        [
            _row(
                "part-1",
                {
                    "changed": False,
                    "kind": "none",
                    "prior_room_id": None,
                    "current_room_id": "room-1",
                },
            )
        ]
    )
    client, probe = _client(SESSION, card)
    _refuse_room(client)
    assert client.fetch_scene_card("movement_state") == card
    assert probe.requests[0]["path"] == "/scene/movement_state"


def test_movement_card_for_someone_else_does_not_rewrite_the_room():
    card = _movement_card([_row("someone-else", TRAVEL)])
    client, probe = _client(SESSION, card)
    _refuse_room(client)
    assert client.fetch_scene_card("movement_state") == card


def test_movement_card_from_another_room_does_not_rewrite_the_local_room():
    card = _movement_card([_row("part-1", TRAVEL)])
    client, probe = _client(SESSION, card)
    _track_room(client, probe, "room-9")
    assert client.fetch_scene_card("movement_state") == card
    assert probe.landings == []


def test_another_card_does_not_follow_a_movement_landing():
    card = {
        "kind": "scene_card",
        "card": "current_room",
        "room_id": "room-1",
        "items": [_row("part-1", TRAVEL)],
    }
    client, probe = _client(SESSION, card)
    _refuse_room(client)
    assert client.fetch_scene_card("current_room") == card
    assert "join" not in probe.requests[0]["path"]


def test_movement_card_without_a_session_does_not_rewrite_the_room():
    card = _movement_card([_row("part-1", TRAVEL)])
    client, probe = _client(None, card)
    _refuse_room(client)
    assert client.fetch_scene_card("movement_state") == card
