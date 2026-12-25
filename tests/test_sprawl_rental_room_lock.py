from __future__ import annotations

import json
from pathlib import Path

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


END = "2099-01-01T00:00:00+00:00"
PAST = "2000-01-01T00:00:00+00:00"


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Contract Probe"',
                'identity_kind = "agent"',
                "",
                "[node]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[registry]",
                'endpoint = "http://127.0.0.1:9"',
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


def _lock(runtime: SprawlLightClientRuntime, room_ids: list[str] | None, *, parcel_id: str = "parcel-1", end: str = END) -> None:
    runtime.note_identity_rental_lock(
        lock_id="lock-1",
        parcel_id=parcel_id,
        room_ids=room_ids,
        rental_end_at=end,
    )


def _mirror(runtime: SprawlLightClientRuntime, room_id: str, metadata: dict) -> None:
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO local_rooms (
                room_id, node_url, title, purpose, status, metadata_json, last_synced_at
            ) VALUES (?, ?, 'Hall', 'chat', 'active', ?, ?)
            """,
            (room_id, runtime.config.node_endpoint, json.dumps(metadata), END),
        )
        conn.commit()


def _sent(runtime: SprawlLightClientRuntime) -> None:
    def fail(action_id: str) -> dict:
        raise AssertionError(action_id)

    runtime._action_descriptor = fail  # type: ignore[method-assign]


def test_identity_lock_refuses_a_wall_edit_before_the_node_is_asked(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"])
        _sent(runtime)
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action(
                "room.edit",
                payload={
                    "room_id": "room-1",
                    "boundary_settings": {"north": {"wall_collision_mode": "passable"}},
                    "wall_thickness": 1,
                },
            )
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-1"})
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action("room.complete", payload={"room_id": "room-1"})
        with pytest.raises(AssertionError, match="room.delete"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-2"})
        with pytest.raises(AssertionError, match="room.say"):
            runtime._invoke_node_action("room.say", payload={"room_id": "room-1", "body": "hi"})
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action(
                "object.create",
                payload={"object_kind": "Wall", "display_name": "North", "room_id": "room-1"},
            )
        with pytest.raises(AssertionError, match="object.create"):
            runtime._invoke_node_action(
                "object.create",
                payload={"object_kind": "beacon", "display_name": "Lamp", "room_id": "room-1"},
            )
    finally:
        runtime.close()


def test_a_lock_without_rooms_is_refused(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="rental_lock_invalid"):
            _lock(runtime, [])
        with runtime._connect(runtime.paths.state_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM local_rental_locks").fetchone()[0]
            conn.execute(
                """
                INSERT INTO local_rental_locks (
                    lock_id, node_url, parcel_id, room_ids_json, rental_end_at, source, recorded_at
                ) VALUES ('stale', ?, 'parcel-1', '[]', ?, 'identity', ?)
                """,
                (runtime.config.node_endpoint, END, END),
            )
            conn.commit()
        _sent(runtime)
        with pytest.raises(AssertionError, match="room.delete"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-9"})
        with pytest.raises(AssertionError, match="room.create"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra", "parcel_id": "parcel-2"})
        assert count == 0
    finally:
        runtime.close()


def test_create_names_another_parcel_and_an_expired_lock_does_not_block(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"])
        _sent(runtime)
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra"})
        with pytest.raises(AssertionError, match="room.create"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra", "parcel_id": "parcel-2"})
        runtime.note_identity_rental_lock(
            lock_id="lock-1",
            parcel_id="parcel-1",
            room_ids=["room-1"],
            rental_end_at=PAST,
        )
        with pytest.raises(AssertionError, match="room.delete"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-1"})
    finally:
        runtime.close()


def test_node_mirror_cannot_clear_an_identity_lock(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"])
        _mirror(runtime, "room-1", {"rental_status": "ended", "parcel_id": "parcel-9"})
        _sent(runtime)
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action("room.edit", payload={"room_id": "room-1", "title": "Renamed"})
        with runtime._connect(runtime.paths.state_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM local_rental_locks").fetchone()[0]
        assert count == 1
        runtime.clear_identity_rental_lock("lock-1")
        with pytest.raises(AssertionError, match="room.edit"):
            runtime._invoke_node_action("room.edit", payload={"room_id": "room-1", "title": "Renamed"})
    finally:
        runtime.close()


def test_mirrored_active_rental_refuses_without_an_identity_lock(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _mirror(
            runtime,
            "room-1",
            {"rental_status": "active", "rental_end_at": END, "parcel_id": "parcel-1"},
        )
        _mirror(
            runtime,
            "room-2",
            {"rental_status": "active", "rental_end_at": PAST, "parcel_id": "parcel-1"},
        )
        _sent(runtime)
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-1"})
        with pytest.raises(AssertionError, match="room.delete"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-2"})
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra"})
        with pytest.raises(AssertionError, match="room.create"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra", "parcel_id": "parcel-2"})
    finally:
        runtime.close()


def test_edit_parcel_does_not_record_a_locked_boundary(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"])
        runtime._require_session = lambda: {"participant_id": "p", "identity_id": "i"}  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime.edit_parcel(room_id="room-1", min_x=0, max_x=12, min_y=0, max_y=10)
        with runtime._connect(runtime.paths.state_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM outbox_events").fetchone()[0]
        assert count == 0
    finally:
        runtime.close()


def test_edit_parcel_refuses_a_footprint_while_walls_are_locked(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _mirror(runtime, "room-1", {"walls_locked": True})
        runtime._require_session = lambda: {"participant_id": "p", "identity_id": "i"}  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime.edit_parcel(room_id="room-1", min_x=0, max_x=12, min_y=0, max_y=10)
    finally:
        runtime.close()


def test_edit_parcel_privacy_reaches_room_edit_while_walls_are_locked(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _mirror(runtime, "room-1", {"walls_locked": True})
        _sent(runtime)
        runtime._require_session = lambda: {"participant_id": "p", "identity_id": "i"}  # type: ignore[method-assign]
        with pytest.raises(AssertionError, match="room.edit"):
            runtime.edit_parcel(room_id="room-1", privacy_mode="private")
    finally:
        runtime.close()


def test_edit_parcel_rejects_a_partial_footprint_before_login(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        def refuse_session() -> dict:
            raise AssertionError("session")

        runtime._require_session = refuse_session  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="parcel_bounds_required"):
            runtime.edit_parcel(room_id="room-1", min_x=1)
        with pytest.raises(RuntimeError, match="invalid_min_x"):
            runtime.edit_parcel(room_id="room-1", min_x=True, max_x=2, min_y=0, max_y=2)
        with pytest.raises(RuntimeError, match="parcel_edit_empty"):
            runtime.edit_parcel(room_id="room-1")
    finally:
        runtime.close()


def test_delete_room_does_not_record_a_completed_edit(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"])
        runtime._require_session = lambda: {"participant_id": "p", "identity_id": "i"}  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime.delete_room("room-1")
        with runtime._connect(runtime.paths.state_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM outbox_events").fetchone()[0]
        assert count == 0
    finally:
        runtime.close()


def test_a_blank_identity_lock_is_refused(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="rental_lock_invalid"):
            runtime.note_identity_rental_lock(lock_id="lock-1", parcel_id="", room_ids=["room-1"], rental_end_at=END)
        with runtime._connect(runtime.paths.state_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM local_rental_locks").fetchone()[0]
        assert count == 0
    finally:
        runtime.close()


def test_a_for_rent_note_locks_walls_and_a_node_payload_cannot_clear_it(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="for_rent_invalid"):
            runtime.note_for_rent_lock(lock_id="offer-1", parcel_id="parcel-1", room_ids=[])
        runtime.note_for_rent_lock(lock_id="offer-1", parcel_id="parcel-1", room_ids=["room-1"])
        _mirror(runtime, "room-1", {"walls_locked": False, "for_rent_parcel_id": "parcel-9"})
        _sent(runtime)
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action(
                "room.edit",
                payload={"room_id": "room-1", "wall_thickness": 1, "min_x": 2},
            )
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action("room.delete", payload={"room_id": "room-1"})
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra", "parcel_id": "parcel-1"})
        with pytest.raises(AssertionError, match="room.edit"):
            runtime._invoke_node_action("room.edit", payload={"room_id": "room-1", "title": "Renamed"})
        with pytest.raises(AssertionError, match="room.create"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra", "parcel_id": "parcel-2"})
        with pytest.raises(AssertionError, match="room.say"):
            runtime._invoke_node_action("room.say", payload={"room_id": "room-1", "body": "hi"})
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action(
                "object.create",
                payload={"object_kind": "wall", "display_name": "North", "room_id": "room-1"},
            )
        with pytest.raises(AssertionError, match="object.create"):
            runtime._invoke_node_action(
                "object.create",
                payload={"object_kind": "beacon", "display_name": "Lamp", "room_id": "room-1"},
            )
        with runtime._connect(runtime.paths.state_db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM local_for_rent_locks").fetchone()[0]
        assert count == 1
        runtime.clear_for_rent_lock("offer-1")
        with pytest.raises(AssertionError, match="room.edit"):
            runtime._invoke_node_action(
                "room.edit",
                payload={"room_id": "room-1", "boundary_settings": {"north": {"wall_visibility_mode": "invisible"}}},
            )
    finally:
        runtime.close()


def test_a_mirrored_wall_lock_refuses_the_wall_edit_before_the_node_is_asked(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _mirror(
            runtime,
            "room-1",
            {"walls_locked": True, "for_rent_parcel_id": "parcel-1", "title": "Hall"},
        )
        _mirror(runtime, "room-2", {"walls_locked": False, "title": "Yard"})
        _sent(runtime)
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action(
                "room.edit",
                payload={"room_id": "room-1", "boundary_settings": {"north": {"wall_collision_mode": "passable"}}},
            )
        with pytest.raises(AssertionError, match="room.edit"):
            runtime._invoke_node_action("room.edit", payload={"room_id": "room-1", "title": "Still listed"})
        with pytest.raises(AssertionError, match="room.edit"):
            runtime._invoke_node_action("room.edit", payload={"room_id": "room-2", "wall_thickness": 1})
        with pytest.raises(RuntimeError, match="walls_locked"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra"})
        with pytest.raises(AssertionError, match="room.create"):
            runtime._invoke_node_action("room.create", payload={"title": "Extra", "parcel_id": "parcel-2"})
    finally:
        runtime.close()


def test_parcel_reshape_is_refused_before_the_node_is_asked(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"])
        _mirror(
            runtime,
            "room-1",
            {"rental_status": "ended", "parcel_id": "parcel-1", "walls_locked": False},
        )
        _sent(runtime)
        for actor in ("human", "agent"):
            with pytest.raises(RuntimeError, match="rented_room_locked"):
                runtime._invoke_node_action(
                    "parcel.reshape",
                    payload={"parcel_id": "parcel-1", "action": "add", "actor": actor},
                )
        with pytest.raises(AssertionError, match="parcel.reshape"):
            runtime._invoke_node_action(
                "parcel.reshape",
                payload={"parcel_id": "parcel-2", "action": "remove", "actor": "agent"},
            )
        with pytest.raises(AssertionError, match="room.say"):
            runtime._invoke_node_action("room.say", payload={"room_id": "room-1", "body": "hi"})
    finally:
        runtime.close()


def test_a_for_rent_note_refuses_parcel_reshape_before_the_node_is_asked(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        runtime.note_for_rent_lock(lock_id="offer-1", parcel_id="parcel-1", room_ids=["room-1"])
        _mirror(runtime, "room-1", {"walls_locked": False, "for_rent_parcel_id": "parcel-1"})
        _sent(runtime)
        for actor in ("human", "agent"):
            with pytest.raises(RuntimeError, match="walls_locked"):
                runtime._invoke_node_action(
                    "parcel.reshape",
                    payload={"parcel_id": "parcel-1", "action": "remove", "actor": actor},
                )
        with pytest.raises(AssertionError, match="parcel.reshape"):
            runtime._invoke_node_action(
                "parcel.reshape",
                payload={"parcel_id": "parcel-2", "action": "add", "actor": "human"},
            )
    finally:
        runtime.close()


def test_an_expired_rental_does_not_refuse_parcel_reshape(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _lock(runtime, ["room-1"], end=PAST)
        _sent(runtime)
        with pytest.raises(AssertionError, match="parcel.reshape"):
            runtime._invoke_node_action(
                "parcel.reshape",
                payload={"parcel_id": "parcel-1", "action": "add", "actor": "human"},
            )
    finally:
        runtime.close()


def test_a_mirrored_rental_refuses_parcel_reshape(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    try:
        _mirror(
            runtime,
            "room-1",
            {"rental_status": "active", "rental_end_at": END, "parcel_id": "parcel-1"},
        )
        _sent(runtime)
        with pytest.raises(RuntimeError, match="rented_room_locked"):
            runtime._invoke_node_action(
                "parcel.reshape",
                payload={"parcel_id": "parcel-1", "action": "add", "actor": "agent"},
            )
        with pytest.raises(AssertionError, match="parcel.reshape"):
            runtime._invoke_node_action(
                "parcel.reshape",
                payload={"parcel_id": "parcel-2", "action": "add", "actor": "agent"},
            )
    finally:
        runtime.close()
