"""More of ``test_build_order_run`` (EAR-B39), added in verification.

- the last line names the first failure in id order though the build order is the reverse;
- the primary failing before the stories exist: the longest wait builds them, alone;
- a statement timeout while ordering (an ``OperationalError``, not a lost connection) and a
  failing ordering in a tick both leave id order;
- a tick with the primary, one at a time and concurrent;
- id order, by contrast, leaves the same guests out two days running under a cap.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence

import pytest
from sqlalchemy import Connection, Engine

from earbrief import run as run_command
from earbrief.guards import GLOBAL_CAP_STAGE
from earbrief.listeners import Listener
from earbrief.worker import PipelineConfig
from run_crash_support import last_line, published
from test_build_order_run import (
    NEXT,
    break_ordering,
    measured_costs,
    past_episodes,
    reversed_history,
)
from test_build_order_run import priced as priced
from test_delivery_tick import FEED_DAY, add_zoned, at, tick
from test_delivery_tick import flag_env as flag_env
from test_delivery_tick import tick_db as tick_db
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import add_listeners, start_morning
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import DAY

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_the_last_line_names_the_first_failure_in_id_order(
    engine: Engine,
    committed: None,
    priced: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    concurrency: str,
) -> None:
    reversed_history(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "1")
    start_morning(monkeypatch, priced)

    assert await run_command._main(DAY) == 1

    # guest3 is skipped first; guest1 is first by id.
    assert last_line(capsys) == f"status=failed stage={GLOBAL_CAP_STAGE} listener=guest1"


async def test_the_longest_wait_builds_the_stories_when_the_primary_could_not(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b, c = reversed_history(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config, fail_primary_before_cluster=True)

    assert await run_command._main(DAY) == 1

    starts = [(who, shared) for what, who, shared in morning.events if what == "start"]
    assert starts == [(1, True), (c, True), (b, False), (a, False)]
    assert morning.index("end", c) < morning.index("start", b)
    assert published(engine) == [a, b, c]


async def test_a_statement_timeout_while_ordering_leaves_id_order(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = reversed_history(engine, 2)
    monkeypatch.setattr(run_command, "ORDER_STATEMENT_TIMEOUT", "50ms")
    morning = start_morning(monkeypatch, config)
    break_ordering(monkeypatch, "SELECT pg_sleep(5)")

    assert await run_command._main(DAY) == 0

    assert morning.starts() == [1, a, b]
    assert published(engine) == [1, a, b]


@pytest.mark.parametrize("concurrency", ["1", "2"])
@pytest.mark.parametrize("broken", [False, True])
async def test_a_tick_builds_the_primary_then_the_longest_wait(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    concurrency: str,
    broken: bool,
) -> None:
    today = dt.date(2026, 12, 3)
    a, b = (add_zoned(engine, name, "America/New_York") for name in ("a", "b"))
    past_episodes(
        engine,
        {
            1: (DAY - (today - dt.timedelta(days=1))).days,
            a: (DAY - (today - dt.timedelta(days=1))).days,
            b: (DAY - (today - dt.timedelta(days=2))).days,
        },
    )
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config, day=FEED_DAY)
    if broken:
        break_ordering(monkeypatch, "SELECT 'x'::int")

    assert await tick(at("2026-12-03T10:30")) == 0

    assert morning.starts() == ([1, a, b] if broken else [1, b, a])
    assert published(engine, today) == [1, a, b]


async def test_id_order_would_leave_the_same_guests_out_two_days_running(
    engine: Engine, committed: None, priced: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The contrast to the two-day cap test: its setup does lose people without build order."""
    guests = add_listeners(engine, 4)
    primary, guest = await measured_costs(engine, priced, monkeypatch)
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", str(math.ceil(primary + 1.5 * guest)))

    def by_id(_conn: Connection, items: Sequence[tuple[Listener, dt.date]]) -> list[Listener]:
        return [who for who, _ in items]

    monkeypatch.setattr(run_command, "build_order", by_id)
    for day in (DAY, NEXT):
        start_morning(monkeypatch, priced, day=day)
        assert await run_command._main(day) == 1
        assert published(engine, day) == [1, *guests[:2]]
