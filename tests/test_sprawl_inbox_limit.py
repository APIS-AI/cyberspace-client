from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from pydantic import ValidationError

from sprawl_light_client_api import InboxCollectRequest
from sprawl_light_client_runtime import SprawlLightClientRuntime


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Inbox Probe"',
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


def _insert_events(runtime: SprawlLightClientRuntime) -> None:
    # Keep this batch inside the retention window so we only test collection.
    created_at = datetime.now(timezone.utc).isoformat()
    with runtime._connect(runtime.paths.state_db) as conn:
        for event_id in ("event-1", "event-2"):
            conn.execute(
                """
                INSERT INTO inbox_events (
                    event_id, room_id, event_kind, source_id, payload_json, created_at
                ) VALUES (?, NULL, 'request', ?, ?, ?)
                """,
                (event_id, event_id, json.dumps({"event_id": event_id}), created_at),
            )
        conn.commit()


def _unconsumed(runtime: SprawlLightClientRuntime) -> int:
    with runtime._connect(runtime.paths.state_db) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM inbox_events WHERE consumed_at IS NULL"
        ).fetchone()
    return int(row[0])


def test_a_non_positive_inbox_limit_leaves_rows_unconsumed(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    _insert_events(runtime)
    for limit in (0, -1):
        with pytest.raises(RuntimeError, match="inbox_limit_invalid"):
            runtime.collect_inbox(limit=limit)
    assert _unconsumed(runtime) == 2
    taken = runtime.collect_inbox(limit=1)
    assert [item["event_id"] for item in taken["items"]] == ["event-1"]
    assert _unconsumed(runtime) == 1
    drained = runtime.collect_all_inbox()
    assert [item["event_id"] for item in drained["items"]] == ["event-2"]
    assert _unconsumed(runtime) == 0


def test_the_inbox_request_rejects_a_non_positive_limit() -> None:
    assert InboxCollectRequest().limit == 20
    assert InboxCollectRequest(limit=None).limit is None
    for limit in (0, -1):
        with pytest.raises(ValidationError):
            InboxCollectRequest(limit=limit)
