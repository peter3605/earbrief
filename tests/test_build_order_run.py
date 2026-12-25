"""The morning run and the tick build in ``build_order`` (EAR-B39, decision 0028).

Covers "Who goes first" in ``docs/specs/run-concurrency.md`` end to end, on committed rows:

- the run's order, one at a time and concurrent, and a rerun that keeps it;
- a global cap that fits only some listeners leaving nobody out two days running;
- the tick ordering by each listener's own local date;
- a failing ordering or a lost connection leaving id order, an unreachable database ending
  the run;
- a refused connection being tried once more.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
from dataclasses import replace

import psycopg
import pytest
from sqlalchemy import Connection, Engine, event, text

from earbrief import run as run_command
from earbrief.guards import SpendConfig
from earbrief.worker import PipelineConfig
from run_crash_support import last_line, published
from test_delivery_tick import add_zoned, at, tick
from test_delivery_tick import flag_env as flag_env
from test_delivery_tick import tick_db as tick_db
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import (
    WIPED,
    add_listeners,
    run_rows,
    spend_by_listener,
    start_morning,
)
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import DAY

pytestmark = pytest.mark.anyio

NEXT = DAY + dt.timedelta(days=1)


@pytest.fixture
def priced(config: PipelineConfig) -> PipelineConfig:
    """Tokens at a cent each: a guest, whose audio is cached, still costs thousands of cents."""
    return replace(
        config,
        spend=SpendConfig(
            cap_cents=10**9,
            cents_per_million_tokens=1_000_000.0,
            cents_per_thousand_characters=0.0,
        ),
    )


def past_episodes(engine: Engine, days_ago: dict[int, int]) -> None:
    with engine.begin() as conn:
        for listener, ago in days_ago.items():
            conn.execute(
                text(
                    "INSERT INTO episodes (listener_id, episode_date, status)"
                    " VALUES (:l, :d, 'published')"
                ),
                {"l": listener, "d": DAY - dt.timedelta(days=ago)},
            )


def reversed_history(engine: Engine, count: int) -> list[int]:
    """Guests whose longest wait is the highest id: the build order is the reverse of id order."""
    guests = add_listeners(engine, count)
    past_episodes(engine, {guest: n + 1 for n, guest in enumerate(guests)})
    return guests


def published_count(engine: Engine) -> int:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT count(*) FROM episodes WHERE episode_date = :d"), {"d": DAY}
        ).scalar_one()


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_the_run_builds_the_primary_then_the_longest_wait(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    concurrency: str,
) -> None:
    a, b, c = reversed_history(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)

    assert await run_command._main(DAY) == 0

    assert morning.starts() == [1, c, b, a]
    assert published(engine) == [1, a, b, c]


async def measured_costs(
    engine: Engine, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> tuple[float, float]:
    """What the primary and one guest spend on a date; leaves no episode behind."""
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    cents = {who: config.spend.cents(*used) for who, used in spend_by_listener(engine).items()}
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {WIPED} CASCADE"))
    for path in config.publish.audio_dir.rglob("*.mp3"):
        path.unlink()
    return cents.pop(1), min(cents.values())


async def test_a_cap_that_fits_only_some_gives_everyone_an_episode_within_two_days(
    engine: Engine,
    committed: None,
    priced: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guests = add_listeners(engine, 4)
    with engine.begin() as conn:  # all started together: history alone decides day two
        conn.execute(text("UPDATE listeners SET started_at = '2020-01-01Z' WHERE id <> 1"))
    primary, guest = await measured_costs(engine, priced, monkeypatch)
    # Room for the primary and two of the four guests: spent is checked before each start.
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", str(math.ceil(primary + 1.5 * guest)))

    start_morning(monkeypatch, priced)
    assert await run_command._main(DAY) == 1
    first = published(engine)
    start_morning(monkeypatch, priced, day=NEXT)
    assert await run_command._main(NEXT) == 1
    second = published(engine, NEXT)

    assert len(first) == len(second) == 3  # half the guests each day
    assert sorted(set(first) | set(second)) == [1, *guests]


async def test_a_rerun_keeps_the_order_builds_nobody_twice_and_charges_nothing_again(
    engine: Engine,
    committed: None,
    priced: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b, c = reversed_history(engine, 3)
    primary, guest = await measured_costs(engine, priced, monkeypatch)
    past_episodes(engine, {a: 1, b: 2, c: 3})  # measuring wiped them
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", str(math.ceil(primary + 1.5 * guest)))
    morning = start_morning(monkeypatch, priced)
    assert await run_command._main(DAY) == 1
    assert morning.starts() == [1, c, b]
    spent = spend_by_listener(engine)

    monkeypatch.delenv("GLOBAL_DAILY_SPEND_CENTS")
    again = start_morning(monkeypatch, priced)
    assert await run_command._main(DAY) == 0

    assert again.starts() == [1, c, b, a]
    assert published(engine) == [1, a, b, c]
    assert published_count(engine) == 4
    after = spend_by_listener(engine)
    assert {who: after[who] for who in spent} == spent
    third = start_morning(monkeypatch, priced)
    assert await run_command._main(DAY) == 0
    assert third.starts() == [1, c, b, a]
    assert spend_by_listener(engine) == after


async def test_the_tick_orders_by_each_listeners_own_local_date(
    engine: Engine,
    tick_db: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 05:30 on the 3rd in Honolulu and on the 4th in Kiritimati.
    ahead = add_zoned(engine, "ahead", "Pacific/Kiritimati")
    behind = add_zoned(engine, "behind", "Pacific/Honolulu")
    past_episodes(
        engine,
        {
            ahead: (DAY - dt.date(2026, 12, 3)).days,  # published the 3rd, ahead's yesterday
            behind: (DAY - dt.date(2026, 11, 28)).days,
        },
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO episodes (listener_id, episode_date, status)"
                " VALUES (:l, '2026-11-01', 'published')"
            ),
            {"l": ahead},
        )
    morning = start_morning(monkeypatch, config, day=dt.date(2026, 12, 2))

    assert await tick(at("2026-12-03T15:30")) == 0

    assert morning.starts() == [behind, ahead]


def break_ordering(monkeypatch: pytest.MonkeyPatch, statement: str) -> None:
    def broken(conn: Connection, _items: object) -> None:
        conn.execute(text(statement))

    monkeypatch.setattr(run_command, "build_order", broken)


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_a_failed_ordering_leaves_every_episode_built_in_id_order(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    concurrency: str,
) -> None:
    a, b, c = reversed_history(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)
    break_ordering(monkeypatch, "SELECT 'zebra-secret'::int")

    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert await run_command._main(DAY) == 0

    assert morning.starts() == [1, a, b, c]
    assert published(engine) == [1, a, b, c]
    [line] = [r.getMessage() for r in caplog.records if "build order" in r.getMessage()]
    assert line.endswith("DataError") and "zebra" not in caplog.text


TERMINATE_SELF = "SELECT pg_terminate_backend(pg_backend_pid())"


@pytest.mark.parametrize("concurrency", ["1", "2"])
async def test_a_lost_connection_while_ordering_still_builds_everyone_in_id_order(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    concurrency: str,
) -> None:
    a, b, c = reversed_history(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", concurrency)
    morning = start_morning(monkeypatch, config)
    break_ordering(monkeypatch, TERMINATE_SELF)

    assert await run_command._main(DAY) == 0

    assert morning.starts() == [1, a, b, c]
    assert published(engine) == [1, a, b, c]
    assert capsys.readouterr().out.strip().splitlines()[-1] == "status=published"


async def test_a_database_unreachable_while_ordering_ends_the_run_after_the_primary(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reversed_history(engine, 2)
    morning = start_morning(monkeypatch, config)

    def refuse(*_: object) -> None:
        raise psycopg.OperationalError("connection refused")

    def unreachable(conn: Connection, _items: object) -> None:
        event.listen(conn.engine, "do_connect", refuse)
        conn.execute(text(TERMINATE_SELF))

    monkeypatch.setattr(run_command, "build_order", unreachable)

    assert await run_command._main(DAY) == 1

    assert morning.starts() == [1]
    assert published(engine) == [1]
    assert last_line(capsys) == "status=failed stage=database"


@pytest.mark.parametrize("refusals", [1, 2])
async def test_a_refused_connection_is_tried_once_more(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    refusals: int,
) -> None:
    first, second = add_listeners(engine, 2)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config)
    asked: list[int] = []
    real = run_command._Morning.run_concurrently

    def refuse(*_: object) -> None:
        asked.append(1)
        if len(asked) <= refusals:
            raise run_command.OperationalError("connect", None, RuntimeError("refused"))

    async def concurrently(flow: object, *args: object) -> None:
        event.listen(flow.engine, "do_connect", refuse)  # type: ignore[attr-defined]
        await real(flow, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command._Morning, "run_concurrently", concurrently)

    code = await run_command._main(DAY)

    if refusals == 1:
        assert code == 0
        assert published(engine) == [1, first, second]
        assert capsys.readouterr().out.strip().splitlines()[-1] == "status=published"
    else:
        assert code == 1
        assert last_line(capsys) == "status=failed stage=database"
        assert first not in morning.starts()
        assert published(engine) == [1, second]
    assert [who for who, _ in run_rows(engine)].count(second) == 1
