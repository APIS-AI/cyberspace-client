from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from sprawl_light_client_runtime import SprawlLightClientRuntime


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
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


def test_a_dead_worker_does_not_keep_its_database_open(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    held: dict[str, object] = {}

    def open_on_worker() -> None:
        conn = runtime._connect(runtime.paths.state_db)
        held["conn"] = conn
        held["ident"] = threading.get_ident()

    worker = threading.Thread(target=open_on_worker)
    worker.start()
    worker.join()
    assert not worker.is_alive()
    stale = held["conn"]
    assert isinstance(stale, sqlite3.Connection)
    assert stale.execute("SELECT 1").fetchone()[0] == 1

    current = runtime._connect(runtime.paths.state_db)
    again = runtime._connect(runtime.paths.state_db)
    assert again is current
    assert current.execute("SELECT 1").fetchone()[0] == 1
    try:
        stale.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        closed = True
    else:
        closed = False
    assert closed
    assert held["ident"] not in runtime._db_registry
    runtime.close()
