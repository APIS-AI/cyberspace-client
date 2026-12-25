from __future__ import annotations

from sprawl_agent_daemon import (
    DEFAULT_HEARTBEAT_SECONDS,
    MAX_HEARTBEAT_SECONDS,
    MIN_HEARTBEAT_SECONDS,
    bounded_heartbeat_seconds,
)


def test_the_default_stays_below_the_ceiling() -> None:
    assert bounded_heartbeat_seconds(DEFAULT_HEARTBEAT_SECONDS) == DEFAULT_HEARTBEAT_SECONDS


def test_a_slow_cadence_is_capped_under_the_cloudflare_idle_drop() -> None:
    assert MAX_HEARTBEAT_SECONDS == 60.0
    assert bounded_heartbeat_seconds(300) == MAX_HEARTBEAT_SECONDS


def test_the_floor_stays() -> None:
    assert bounded_heartbeat_seconds(0.0) == MIN_HEARTBEAT_SECONDS
    assert bounded_heartbeat_seconds(-5) == MIN_HEARTBEAT_SECONDS
