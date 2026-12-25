from __future__ import annotations

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


class _CycleProbe:
    def __init__(self, session, response=None, error: BaseException | None = None):
        self.session = session
        self.response = response if response is not None else {"ok": True}
        self.error = error
        self.requests: list[dict] = []
        self.outbox: list[dict] = []
        self.join_calls: list[dict] = []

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
        if self.error is not None:
            raise self.error
        return self.response

    def _record_outbox(self, action, payload, *, status):
        self.outbox.append({"action": action, "payload": dict(payload), "status": status})

    def join_room(self, *args, **kwargs):
        self.join_calls.append({"args": args, "kwargs": kwargs})


def _client(session, response=None, error=None):
    probe = _CycleProbe(session, response, error)
    client = object.__new__(SprawlLightClientRuntime)
    client._active_session = probe._active_session
    client._auth_proof = probe._auth_proof
    client._request = probe._request
    client._record_outbox = probe._record_outbox
    client.join_room = probe.join_room
    return client, probe


SESSION = {
    "participant_id": "part-1",
    "identity_id": "ident-1",
    "login_id": "login-1",
    "session_token": "token-1",
}

AUTH = {
    "participant_id": "part-1",
    "identity_id": "ident-1",
    "auth_proof": "proof-1",
}


def test_list_rezzed_drops_the_path_and_does_not_write():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "items": [
                {
                    "artifact_id": "art-1",
                    "parcel_id": "club",
                    "artifact_kind": "note",
                    "title": "Friday",
                    "copyable": True,
                    "created_by_identity_id": "ident-9",
                    "content_hash": "hash-1",
                    "updated_at": "2026-10-22T00:00:00+00:00",
                    "path": "/secret/friday.txt",
                    "metadata": {"path": "/secret/friday.txt", "label": "door"},
                },
                "not-a-dict",
            ],
        },
    )
    result = client.list_rezzed_artifacts(parcel_id=" club ")
    assert result == {
        "parcel_id": "club",
        "items": [
            {
                "artifact_id": "art-1",
                "parcel_id": "club",
                "artifact_kind": "note",
                "title": "Friday",
                "copyable": True,
                "created_by_identity_id": "ident-9",
                "content_hash": "hash-1",
                "updated_at": "2026-10-22T00:00:00+00:00",
                "location": None,
                "rotation": None,
                "metadata": {"label": "door"},
            }
        ],
    }
    assert "path" not in result["items"][0]
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/parcels/club/artifacts/rezzed",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == []
    assert probe.join_calls == []


def test_list_rezzed_blank_or_split_id_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^parcel_id_missing$"):
        client.list_rezzed_artifacts(parcel_id="   ")
    with pytest.raises(RuntimeError, match="^parcel_id_missing$"):
        client.list_rezzed_artifacts(parcel_id="club/west")
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_list_rezzed_without_session_skips_the_request():
    client, probe = _client(session=None)
    with pytest.raises(RuntimeError, match="^no_active_client_session$"):
        client.list_rezzed_artifacts(parcel_id="club")
    assert probe.requests == []
    assert probe.outbox == []


def test_list_inventory_returns_the_rows_and_does_not_write():
    held = {"object_id": "obj-1", "object_kind": "artifact", "metadata": {"path": "mine.txt"}}
    client, probe = _client(SESSION, response={"ok": True, "items": [held, "skip"]})
    result = client.list_inventory()
    assert result == {"items": [held]}
    assert result["items"][0] is not held
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/inventory/list",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == []
    assert probe.join_calls == []


def test_take_removes_the_artifact_and_records_the_outbox_after_success():
    client, probe = _client(
        SESSION,
        response={"ok": True, "object_id": "obj-1", "artifact_id": "art-1"},
    )
    result = client.take_artifact(artifact_id=" art-1 ")
    assert result == {"object_id": "obj-1", "artifact_id": "art-1"}
    assert "ok" not in result
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/take",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {"action": "artifact.taken", "payload": {"artifact_id": "art-1"}, "status": "completed"}
    ]
    assert probe.join_calls == []


def test_take_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_locked"))
    with pytest.raises(RuntimeError, match="^artifact_locked$"):
        client.take_artifact(artifact_id="art-1")
    assert probe.requests[0]["path"] == "/artifacts/art-1/take"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_take_blank_or_split_id_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.take_artifact(artifact_id="")
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.take_artifact(artifact_id="art/1")
    assert probe.requests == []
    assert probe.outbox == []


def test_copy_leaves_the_request_on_the_copy_route():
    client, probe = _client(
        SESSION,
        response={"ok": True, "object_id": "obj-2", "copyable": True},
    )
    result = client.copy_artifact(artifact_id="art-1")
    assert result == {"object_id": "obj-2", "copyable": True}
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/copy",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {"action": "artifact.copied", "payload": {"artifact_id": "art-1"}, "status": "completed"}
    ]
    assert probe.join_calls == []


def test_copy_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_not_copyable"))
    with pytest.raises(RuntimeError, match="^artifact_not_copyable$"):
        client.copy_artifact(artifact_id="art-1")
    assert probe.outbox == []
    assert probe.join_calls == []


def test_place_consumes_inventory_and_returns_the_artifact():
    artifact = {"artifact_id": "art-9", "parcel_id": "club", "title": "Friday"}
    client, probe = _client(SESSION, response={"ok": True, "artifact": artifact})
    result = client.place_inventory_artifact(
        parcel_id=" club ",
        object_id=" obj-1 ",
        x=30,
        y=30,
        z=1,
        rotation_z=90,
    )
    assert result == artifact
    assert result is not artifact
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/parcels/club/place",
            "body": {
                **AUTH,
                "object_id": "obj-1",
                "x": 30.0,
                "y": 30.0,
                "z": 1.0,
                "rotation_x": 0.0,
                "rotation_y": 0.0,
                "rotation_z": 90.0,
            },
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "artifact.placed",
            "payload": {
                "parcel_id": "club",
                "object_id": "obj-1",
                "x": 30.0,
                "y": 30.0,
                "z": 1.0,
                "rotation_x": 0.0,
                "rotation_y": 0.0,
                "rotation_z": 90.0,
            },
            "status": "completed",
        }
    ]
    assert probe.join_calls == []


def test_place_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_not_inventory"))
    with pytest.raises(RuntimeError, match="^artifact_not_inventory$"):
        client.place_inventory_artifact(parcel_id="club", object_id="lamp-1", x=30, y=30, z=1)
    assert probe.outbox == []
    assert probe.join_calls == []


def test_place_missing_ids_skip_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^parcel_id_missing$"):
        client.place_inventory_artifact(parcel_id="", object_id="obj-1", x=30, y=30, z=1)
    with pytest.raises(RuntimeError, match="^parcel_id_missing$"):
        client.place_inventory_artifact(parcel_id="club/west", object_id="obj-1", x=30, y=30, z=1)
    with pytest.raises(RuntimeError, match="^object_id_missing$"):
        client.place_inventory_artifact(parcel_id="club", object_id="", x=30, y=30, z=1)
    with pytest.raises(RuntimeError, match="^object_id_missing$"):
        client.place_inventory_artifact(parcel_id="club", object_id="obj/1", x=30, y=30, z=1)
    assert probe.requests == []
    assert probe.outbox == []


def test_place_invalid_pose_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^invalid_artifact_location$"):
        client.place_inventory_artifact(parcel_id="club", object_id="obj-1", x=True, y=30, z=1)
    with pytest.raises(RuntimeError, match="^invalid_artifact_rotation$"):
        client.place_inventory_artifact(
            parcel_id="club",
            object_id="obj-1",
            x=30,
            y=30,
            z=1,
            rotation_z=float("nan"),
        )
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_place_without_an_artifact_object_returns_empty():
    client, probe = _client(SESSION, response={"ok": True})
    assert client.place_inventory_artifact(parcel_id="club", object_id="obj-1", x=30, y=30, z=1) == {}
    assert probe.outbox[0]["action"] == "artifact.placed"
    assert probe.outbox[0]["payload"]["x"] == 30.0
    assert probe.join_calls == []


def test_list_rezzed_keeps_a_pose():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "items": [
                {
                    "artifact_id": "art-1",
                    "location": {"x": 30, "y": 30, "z": 1},
                    "rotation": {"x": 0, "y": 270, "z": 90},
                }
            ],
        },
    )
    item = client.list_rezzed_artifacts(parcel_id="club")["items"][0]
    assert item["location"] == {"x": 30.0, "y": 30.0, "z": 1.0}
    assert item["rotation"] == {"x": 0.0, "y": 270.0, "z": 90.0}
    assert "path" not in item
    assert probe.outbox == []
    assert probe.join_calls == []


def test_edit_moves_and_records_the_outbox_after_success():
    artifact = {
        "artifact_id": "art-1",
        "location": {"x": 30.0, "y": 30.0, "z": 1.0},
        "rotation": {"x": 0.0, "y": 0.0, "z": 90.0},
    }
    client, probe = _client(SESSION, response={"ok": True, "artifact": artifact})
    result = client.edit_artifact(artifact_id=" art-1 ", x=30, y=30, z=1, rotation_z=90)
    assert result == artifact
    assert result is not artifact
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/edit",
            "body": {**AUTH, "x": 30.0, "y": 30.0, "z": 1.0, "rotation_z": 90.0},
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "artifact.edited",
            "payload": {"artifact_id": "art-1", "x": 30.0, "y": 30.0, "z": 1.0, "rotation_z": 90.0},
            "status": "completed",
        }
    ]
    assert probe.join_calls == []


def test_edit_rotation_only_leaves_the_location_off_the_request():
    client, probe = _client(SESSION, response={"ok": True, "artifact": {"artifact_id": "art-1"}})
    client.edit_artifact(artifact_id="art-1", rotation_z=180)
    body = probe.requests[0]["body"]
    assert body["rotation_z"] == 180.0
    assert "x" not in body
    assert probe.outbox[0]["payload"] == {"artifact_id": "art-1", "rotation_z": 180.0}
    assert probe.join_calls == []


def test_edit_empty_or_partial_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.edit_artifact(artifact_id="")
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.edit_artifact(artifact_id="art/1", x=30, y=30, z=1)
    with pytest.raises(RuntimeError, match="^artifact_edit_empty$"):
        client.edit_artifact(artifact_id="art-1")
    with pytest.raises(RuntimeError, match="^artifact_location_incomplete$"):
        client.edit_artifact(artifact_id="art-1", x=30, y=30)
    with pytest.raises(RuntimeError, match="^invalid_artifact_location$"):
        client.edit_artifact(artifact_id="art-1", x=True, y=30, z=1)
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_edit_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_locked"))
    with pytest.raises(RuntimeError, match="^artifact_locked$"):
        client.edit_artifact(artifact_id="art-1", rotation_z=90)
    assert probe.requests[0]["path"] == "/artifacts/art-1/edit"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_edit_without_an_artifact_object_returns_empty():
    client, probe = _client(SESSION, response={"ok": True})
    assert client.edit_artifact(artifact_id="art-1", x=30, y=30, z=1) == {}
    assert probe.outbox[0]["action"] == "artifact.edited"
    assert probe.join_calls == []


def test_read_returns_the_record_and_does_not_write():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "artifact": {
                "artifact_id": "art-1",
                "title": "Friday",
                "artifact_kind": "note",
                "path": "notes/friday.txt",
                "content_hash": "abc",
                "created_by_identity_id": "ident-9",
            },
        },
    )
    result = client.read_artifact(artifact_id=" art-1 ")
    assert result["path"] == "notes/friday.txt"
    assert result["content_hash"] == "abc"
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/read",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == []
    assert probe.join_calls == []


def test_read_without_an_artifact_object_returns_empty():
    client, probe = _client(SESSION, response={"ok": True})
    assert client.read_artifact(artifact_id="art-1") == {}
    assert probe.requests[0]["path"] == "/artifacts/art-1/read"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_read_missing_artifact_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.read_artifact(artifact_id="")
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.read_artifact(artifact_id="art/1")
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_read_failure_does_not_write():
    client, probe = _client(SESSION, error=RuntimeError("artifact_permission_denied:read"))
    with pytest.raises(RuntimeError, match="^artifact_permission_denied:read$"):
        client.read_artifact(artifact_id="art-1")
    assert probe.requests[0]["path"] == "/artifacts/art-1/read"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_delete_records_the_outbox_after_success():
    client, probe = _client(SESSION, response={"ok": True})
    assert client.delete_artifact(artifact_id=" art-1 ") == {}
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/delete",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "artifact.deleted",
            "payload": {"artifact_id": "art-1"},
            "status": "completed",
        }
    ]
    assert probe.join_calls == []


def test_delete_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_permission_denied:delete"))
    with pytest.raises(RuntimeError, match="^artifact_permission_denied:delete$"):
        client.delete_artifact(artifact_id="art-1")
    assert probe.requests[0]["path"] == "/artifacts/art-1/delete"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_delete_missing_artifact_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.delete_artifact(artifact_id="")
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.delete_artifact(artifact_id="art/1")
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_grant_records_the_outbox_after_success():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "grant": {
                "grant_id": "grant-1",
                "artifact_id": "art-1",
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
            },
        },
    )
    result = client.grant_artifact_permission(
        action=" Read ",
        subject_kind=" Identity ",
        subject_id=" ident-9 ",
        artifact_id=" art-1 ",
    )
    assert result["grant_id"] == "grant-1"
    assert result["action"] == "read"
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/permissions",
            "body": {
                **AUTH,
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
                "artifact_id": "art-1",
            },
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "artifact.permission_granted",
            "payload": {
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
                "artifact_id": "art-1",
                "grant_id": "grant-1",
            },
            "status": "completed",
        }
    ]
    assert probe.join_calls == []


def test_grant_create_omits_the_artifact_and_records_the_outbox():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "grant": {
                "grant_id": "grant-2",
                "artifact_id": None,
                "action": "create",
                "subject_kind": "group",
                "subject_id": "group-1",
            },
        },
    )
    result = client.grant_artifact_permission(
        action="create",
        subject_kind="group",
        subject_id="group-1",
    )
    assert result["artifact_id"] is None
    assert "artifact_id" not in probe.requests[0]["body"]
    assert probe.requests[0]["path"] == "/artifacts/permissions"
    assert probe.outbox[0]["payload"] == {
        "action": "create",
        "subject_kind": "group",
        "subject_id": "group-1",
        "grant_id": "grant-2",
    }
    assert probe.join_calls == []


def test_grant_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_permission_denied:grant"))
    with pytest.raises(RuntimeError, match="^artifact_permission_denied:grant$"):
        client.grant_artifact_permission(
            action="read",
            subject_kind="identity",
            subject_id="ident-9",
            artifact_id="art-1",
        )
    assert probe.requests[0]["path"] == "/artifacts/permissions"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_grant_bad_fields_skip_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^invalid_artifact_action$"):
        client.grant_artifact_permission(action="", subject_kind="identity", subject_id="ident-9")
    with pytest.raises(RuntimeError, match="^artifact_grant_scope$"):
        client.grant_artifact_permission(
            action="create",
            subject_kind="identity",
            subject_id="ident-9",
            artifact_id="art-1",
        )
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.grant_artifact_permission(
            action="read",
            subject_kind="identity",
            subject_id="ident-9",
            artifact_id="art/1",
        )
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_revoke_records_the_outbox_after_success():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "revoked": True,
            "artifact_id": "art-1",
            "action": "read",
            "subject_kind": "identity",
            "subject_id": "ident-9",
        },
    )
    result = client.revoke_artifact_permission(
        action="read",
        subject_kind="identity",
        subject_id="ident-9",
        artifact_id="art-1",
    )
    assert result["revoked"] is True
    assert "ok" not in result
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/permissions/revoke",
            "body": {
                **AUTH,
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
                "artifact_id": "art-1",
            },
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "artifact.permission_revoked",
            "payload": {
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
                "artifact_id": "art-1",
            },
            "status": "completed",
        }
    ]
    assert probe.join_calls == []


def test_revoke_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("artifact_grant_not_found"))
    with pytest.raises(RuntimeError, match="^artifact_grant_not_found$"):
        client.revoke_artifact_permission(
            action="read",
            subject_kind="identity",
            subject_id="ident-9",
            artifact_id="art-1",
        )
    assert probe.outbox == []
    assert probe.join_calls == []


def test_grants_return_the_list_and_do_not_write():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "grants": [
                {
                    "grant_id": "grant-1",
                    "artifact_id": "art-1",
                    "action": "read",
                    "subject_kind": "identity",
                    "subject_id": "ident-9",
                }
            ],
        },
    )
    assert client.list_artifact_permissions() == {
        "grants": [
            {
                "grant_id": "grant-1",
                "artifact_id": "art-1",
                "action": "read",
                "subject_kind": "identity",
                "subject_id": "ident-9",
            }
        ]
    }
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/permissions/list",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == []
    assert probe.join_calls == []


def test_grants_for_one_artifact_name_it_and_do_not_write():
    client, probe = _client(SESSION, response={"ok": True, "grants": []})
    assert client.list_artifact_permissions(artifact_id=" art-1 ") == {"grants": []}
    assert probe.requests[0]["body"]["artifact_id"] == "art-1"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_grants_bad_artifact_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.list_artifact_permissions(artifact_id="art/1")
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_lock_records_the_outbox_after_success():
    client, probe = _client(
        SESSION,
        response={
            "ok": True,
            "artifact_id": "art-1",
            "locked_by_identity_id": "ident-1",
            "expires_at": "2026-10-24T22:11:46+00:00",
        },
    )
    result = client.lock_artifact(artifact_id=" art-1 ")
    assert result["artifact_id"] == "art-1"
    assert result["locked_by_identity_id"] == "ident-1"
    assert "ok" not in result
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/lock",
            "body": AUTH,
            "headers": {},
        }
    ]
    assert probe.outbox == [
        {
            "action": "artifact.locked",
            "payload": {"artifact_id": "art-1"},
            "status": "completed",
        }
    ]
    assert "ttl_seconds" not in probe.requests[0]["body"]
    assert probe.join_calls == []


def test_lock_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("LOCKED_BY:part-9:ident-9"))
    with pytest.raises(RuntimeError, match="^LOCKED_BY:part-9:ident-9$"):
        client.lock_artifact(artifact_id="art-1")
    assert probe.requests[0]["path"] == "/artifacts/art-1/lock"
    assert probe.outbox == []
    assert probe.join_calls == []


def test_lock_missing_artifact_skips_the_request():
    client, probe = _client(SESSION)
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.lock_artifact(artifact_id="")
    with pytest.raises(RuntimeError, match="^artifact_id_missing$"):
        client.lock_artifact(artifact_id="art/1")
    assert probe.requests == []
    assert probe.outbox == []
    assert probe.join_calls == []


def test_unlock_sends_the_identity_and_records_the_outbox():
    client, probe = _client(SESSION, response={"ok": True})
    assert client.unlock_artifact(artifact_id=" art-1 ") == {}
    assert probe.requests == [
        {
            "method": "POST",
            "path": "/artifacts/art-1/unlock",
            "body": {"identity_id": "ident-1", "auth_proof": "proof-1"},
            "headers": {},
        }
    ]
    assert "participant_id" not in probe.requests[0]["body"]
    assert probe.outbox == [
        {
            "action": "artifact.unlocked",
            "payload": {"artifact_id": "art-1"},
            "status": "completed",
        }
    ]
    assert probe.join_calls == []


def test_unlock_failure_does_not_record_the_outbox():
    client, probe = _client(SESSION, error=RuntimeError("LOCK_NOT_OWNED"))
    with pytest.raises(RuntimeError, match="^LOCK_NOT_OWNED$"):
        client.unlock_artifact(artifact_id="art-1")
    assert probe.outbox == []
    assert probe.join_calls == []
