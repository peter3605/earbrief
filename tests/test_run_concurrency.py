"""The global spend cap and listener concurrency of the morning run (EAR-56).

Covers ``docs/specs/run-concurrency.md``:

- **Settings** -- ``LISTENER_CONCURRENCY`` and ``GLOBAL_DAILY_SPEND_CENTS``: unset or bad
  values mean today's run, a bad one logs a warning.
- **Order** -- unset means one run after another in build order (id order here:
  ``add_listeners`` starts guests a day apart); with concurrency the
  primary runs alone first, the stories are built before anything runs in parallel, and
  never more than the limit is in flight.
- **Rerun and isolation** -- one episode per listener and the same audio on a rerun
  (EI-6); each listener's episode and spend are the same as a sequential run's (EI-4).
- **The global cap** -- a skipped listener's run row, outcome line and exit status, one
  alert per date kept in ``global_cap_alerts``, a broken check costing no episode.
- **Migration 0024**, and the spend helpers.

The end-to-end tests commit real rows on the runs' own connections (concurrent runs
cannot share the ``conn`` fixture's transaction), and wipe them before and after.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

import anyio
import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text

from conftest import clear_other_listeners
from earbrief import run as run_command
from earbrief.guards import (
    GLOBAL_CAP_STAGE,
    SpendConfig,
    global_cap_reached,
    global_spent_cents,
)
from earbrief.listeners import create
from earbrief.llm import OfflineLLMClient
from earbrief.run import RESPONDERS, RunLimits
from earbrief.tts import FakeTTSClient, Speech, SpeechRequest
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from test_run import SOURCE, rss
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_script import DAY

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
TOPIC = "secret-topic-ear56"
WIPED = (
    "sources, normalize_cache, episodes, daily_spend, preferences, profile, bandit_arms, "
    "feed_tokens, pipeline_runs, global_cap_alerts, jobs, morning_runs"
)


# ── The settings ───────────────────────────────────────────────────────────


def test_both_settings_unset_mean_todays_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LISTENER_CONCURRENCY", raising=False)
    monkeypatch.delenv("GLOBAL_DAILY_SPEND_CENTS", raising=False)
    assert RunLimits.from_env() == RunLimits(concurrency=1, global_cap_cents=None)


@pytest.mark.parametrize(("raw", "want"), [("1", 1), ("2", 2), ("8", 8), (" 3 ", 3)])
def test_a_good_concurrency_is_used(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, raw: str, want: int
) -> None:
    monkeypatch.setenv("LISTENER_CONCURRENCY", raw)
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert RunLimits.from_env().concurrency == want
    assert caplog.records == []


@pytest.mark.parametrize("raw", ["0", "9", "x", "-1", "1.5"])
def test_a_bad_concurrency_means_one_and_warns(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, raw: str
) -> None:
    monkeypatch.setenv("LISTENER_CONCURRENCY", raw)
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert RunLimits.from_env().concurrency == 1
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


def test_an_empty_concurrency_means_one_quietly(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("LISTENER_CONCURRENCY", "")
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert RunLimits.from_env().concurrency == 1
    assert caplog.records == []


@pytest.mark.parametrize("raw", ["0", "-5", "x", "2.5"])
def test_a_bad_global_cap_means_no_cap_and_warns(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, raw: str
) -> None:
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", raw)
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert RunLimits.from_env().global_cap_cents is None
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


def test_an_empty_global_cap_means_no_cap_quietly(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "")
    with caplog.at_level(logging.WARNING, logger="earbrief.run"):
        assert RunLimits.from_env().global_cap_cents is None
    assert caplog.records == []


def test_a_good_global_cap_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "250")
    assert RunLimits.from_env().global_cap_cents == 250


# ── Spend counted across listeners, and migration 0024 ─────────────────────


def spend(conn: Connection, listener: int, day: dt.date, tokens: int, chars: int) -> None:
    conn.execute(
        text("""INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
                VALUES (:l, :d, :t, :c)"""),
        {"l": listener, "d": day, "t": tokens, "c": chars},
    )


def test_global_spend_sums_every_listener_for_the_date_only(conn: Connection) -> None:
    guest = create(conn, "guest").id
    spend(conn, 1, DAY, 1_000_000, 0)
    spend(conn, guest, DAY, 0, 1_000)
    spend(conn, 1, DAY + dt.timedelta(days=1), 5_000_000, 5_000)
    prices = SpendConfig(cents_per_million_tokens=200.0, cents_per_thousand_characters=3.0)
    assert global_spent_cents(conn, episode_date=DAY, config=prices) == pytest.approx(203.0)
    assert global_spent_cents(conn, episode_date=DAY - dt.timedelta(days=1), config=prices) == 0


def test_the_global_cap_is_reached_at_exactly_the_cap(conn: Connection) -> None:
    spend(conn, 1, DAY, 1_000_000, 0)
    prices = SpendConfig(cents_per_million_tokens=200.0)

    def reached(cap: int | None) -> bool:
        return global_cap_reached(conn, episode_date=DAY, config=prices, cap_cents=cap)

    assert reached(None) is False
    assert reached(201) is False
    assert reached(200) is True
    assert reached(199) is True


def test_migration_0024_adds_a_table_and_downgrades(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0024", ROOT / "migrations/versions/0024_global_cap_alerts.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    spend(conn, 1, DAY, 10, 10)  # a database with rows already in it
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert _has_table(conn) is False
        migration.upgrade()
    assert _has_table(conn) is True
    conn.execute(text("INSERT INTO global_cap_alerts (episode_date) VALUES (:d)"), {"d": DAY})
    assert conn.execute(text("SELECT sent_at FROM global_cap_alerts")).scalar_one() is not None
    assert conn.execute(text("SELECT count(*) FROM daily_spend")).scalar_one() == 1


def _has_table(conn: Connection) -> bool:
    return bool(
        conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE tablename = 'global_cap_alerts'")
        ).scalar_one()
    )


# ── The morning run, end to end on committed rows ──────────────────────────


@pytest.fixture
def committed(engine: Engine) -> Iterator[None]:
    def wipe() -> None:
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE {WIPED} CASCADE"))
            clear_other_listeners(conn)

    wipe()
    yield
    wipe()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LISTENER_CONCURRENCY", "GLOBAL_DAILY_SPEND_CENTS", "NTFY_TOPIC"):
        monkeypatch.delenv(name, raising=False)


class YieldingTTS(FakeTTSClient):
    """Gives up the event loop on every call, so concurrent runs really interleave."""

    async def synthesize(self, request: SpeechRequest) -> Speech:
        await anyio.sleep(0)
        return await super().synthesize(request)


@dataclass
class Morning:
    """One morning's instrumentation: when each listener's run started and ended."""

    events: list[tuple[str, int, bool]] = field(default_factory=list)  # (start|end, id, shared)
    ntfy: list[httpx.Request] = field(default_factory=list)
    in_flight: int = 0
    max_in_flight: int = 0
    saw_two: bool = False

    def starts(self) -> list[int]:
        return [i for what, i, _ in self.events if what == "start"]

    def index(self, what: str, listener: int) -> int:
        return next(n for n, e in enumerate(self.events) if e[:2] == (what, listener))


def start_morning(
    monkeypatch: pytest.MonkeyPatch,
    config: PipelineConfig,
    *,
    fail_primary_before_cluster: bool = False,
    day: dt.date = DAY,
) -> Morning:
    morning = Morning()
    real = run_command.run_pipeline

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "ntfy.sh":
            morning.ntfy.append(request)
            return httpx.Response(200)
        return httpx.Response(200, content=rss(6, day))

    async def pipeline(*args: object, **kwargs: object) -> PipelineResult:
        listener = kwargs["listener_id"]
        assert isinstance(listener, int)
        shared = bool(kwargs["shared"])
        morning.events.append(("start", listener, shared))
        morning.in_flight += 1
        morning.max_in_flight = max(morning.max_in_flight, morning.in_flight)
        morning.saw_two = morning.saw_two or morning.in_flight == 2
        try:
            if fail_primary_before_cluster and listener == 1:
                await anyio.sleep(0)
                raise PipelineError(
                    "ingest", PipelineResult(episode_date=day, listener_id=1), RuntimeError("feed")
                )
            return await real(*args, **kwargs)  # type: ignore[arg-type]
        finally:
            morning.in_flight -= 1
            morning.events.append(("end", listener, shared))

    ready = run_command.Preflight(OfflineLLMClient(RESPONDERS), YieldingTTS(), [SOURCE])
    monkeypatch.setattr(run_command, "preflight", lambda: ready)
    monkeypatch.setattr(
        run_command, "new_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle))
    )
    monkeypatch.setattr(PipelineConfig, "from_env", classmethod(lambda cls: config))
    monkeypatch.setattr(run_command, "run_pipeline", pipeline)
    monkeypatch.setattr(run_command, "sessionize_best_effort", lambda _e: None)
    monkeypatch.setattr(run_command, "profile_update_best_effort", lambda _e: None)
    return morning


def add_listeners(engine: Engine, count: int) -> list[int]:
    """Guests who started a day apart, in id order: with no episode yet, a run builds the longest
    wait first (EAR-B39), so these tests' runs are in id order whatever the date's tie-break."""
    with engine.begin() as conn:
        ids = [create(conn, f"guest{n}").id for n in range(1, count + 1)]
        for n, listener in enumerate(ids):
            conn.execute(
                text("UPDATE listeners SET started_at = :s WHERE id = :l"),
                {"s": dt.datetime(2020, 1, 1 + n, 12, tzinfo=dt.UTC), "l": listener},
            )
    return ids


def episode_rows(engine: Engine, day: dt.date = DAY) -> dict[int, tuple[str, str | None]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT listener_id, status, audio_url FROM episodes WHERE episode_date = :d"),
            {"d": day},
        ).all()
    return {row[0]: (row[1], row[2]) for row in rows}


def run_rows(engine: Engine, day: dt.date = DAY) -> list[tuple[int, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT listener_id, outcome FROM pipeline_runs WHERE episode_date = :d ORDER BY id"
            ),
            {"d": day},
        ).all()
    return [(row[0], row[1]) for row in rows]


def segments_by_listener(engine: Engine) -> dict[int, list[tuple[str, str]]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("""SELECT e.listener_id, s.kind, s.script_text FROM segments s
                    JOIN episodes e ON e.id = s.episode_id ORDER BY e.listener_id, s.position""")
        ).all()
    out: dict[int, list[tuple[str, str]]] = {}
    for listener, kind, body in rows:
        out.setdefault(listener, []).append((kind, body))
    return out


def spend_by_listener(engine: Engine) -> dict[int, tuple[int, int]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT listener_id, tokens, tts_characters FROM daily_spend")
        ).all()
    return {row[0]: (row[1], row[2]) for row in rows}


def audio_hashes(engine: Engine, config: PipelineConfig) -> dict[int, str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT listener_id, id FROM episodes WHERE status = 'published'")
        ).all()
    return {
        listener: hashlib.sha256(
            (config.publish.audio_dir / "episodes" / f"{episode}.mp3").read_bytes()
        ).hexdigest()
        for listener, episode in rows
    }


async def test_unset_settings_run_every_listener_one_after_another_in_id_order(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = [1, *add_listeners(engine, 3)]
    morning = start_morning(monkeypatch, config)

    assert await run_command._main(DAY) == 0

    assert morning.starts() == ids
    # Each run ends before the next starts.
    assert [what for what, _, _ in morning.events] == ["start", "end"] * len(ids)
    assert morning.max_in_flight == 1
    assert {status for status, _ in episode_rows(engine).values()} == {"published"}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM global_cap_alerts")).scalar_one() == 0


async def test_concurrent_runs_are_bounded_after_the_primary_and_every_episode_publishes(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = add_listeners(engine, 4)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config)

    assert await run_command._main(DAY) == 0

    # The primary ends before any other listener starts.
    assert morning.index("end", 1) < min(morning.index("start", other) for other in others)
    assert morning.max_in_flight == 2
    assert morning.saw_two
    assert {status for status, _ in episode_rows(engine).values()} == {"published"}
    assert sorted(episode_rows(engine)) == [1, *others]
    assert sorted(listener for listener, _ in run_rows(engine)) == [1, *others]
    # Everyone after the primary's run skipped the shared stages it had built.
    assert [shared for what, _, shared in morning.events if what == "start"] == [
        True,
        False,
        False,
        False,
        False,
    ]


async def test_the_stories_are_built_alone_when_the_primary_fails_before_cluster(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = add_listeners(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config, fail_primary_before_cluster=True)

    assert await run_command._main(DAY) == 1

    first, *rest = others
    starts = [(i, shared) for what, i, shared in morning.events if what == "start"]
    assert starts == [(1, True), (first, True), *[(i, False) for i in rest]]
    # The listener that builds the stories ends before the next run starts.
    assert morning.index("end", first) < min(morning.index("start", i) for i in rest)
    # No run overlaps one that runs a shared stage.
    for shared_run in (1, first):
        assert morning.index("end", shared_run) == morning.index("start", shared_run) + 1
    episodes = episode_rows(engine)
    assert 1 not in episodes
    assert {episodes[i][0] for i in others} == {"published"}


async def test_a_rerun_with_concurrency_changes_nothing(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = add_listeners(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    first_episodes = episode_rows(engine)
    first_audio = audio_hashes(engine, config)
    assert sorted(first_audio) == [1, *others]

    again = start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0

    assert episode_rows(engine) == first_episodes
    assert audio_hashes(engine, config) == first_audio
    with engine.connect() as conn:
        started_from = conn.execute(
            text("SELECT DISTINCT started_from FROM pipeline_runs ORDER BY 1")
        ).all()
        episodes = conn.execute(text("SELECT count(*) FROM episodes")).scalar_one()
    assert episodes == len(others) + 1
    assert len(again.starts()) == len(others) + 1
    assert {row[0] for row in started_from} == {None, "published"}


async def _rerun_after_a_guest_failed(
    engine: Engine, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> tuple[Morning, int]:
    """The primary is published, a guest's episode failed earlier; run the morning again."""
    [guest] = add_listeners(engine, 1)
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE episodes SET status = 'failed' WHERE listener_id = :i AND episode_date = :d"
            ),
            {"i": guest, "d": DAY},
        )
    return start_morning(monkeypatch, config), guest


async def test_a_rerun_with_unset_settings_lets_the_next_listener_build_the_stories(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    again, guest = await _rerun_after_a_guest_failed(engine, config, monkeypatch)

    await run_command._main(DAY)

    starts = [(i, shared) for what, i, shared in again.events if what == "start"]
    assert [i for i, _ in starts] == [1, guest]
    assert starts[1] == (guest, True)


async def test_a_rerun_at_concurrency_two_skips_the_stories_for_the_next_listener(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    again, guest = await _rerun_after_a_guest_failed(engine, config, monkeypatch)

    await run_command._main(DAY)

    starts = [(i, shared) for what, i, shared in again.events if what == "start"]
    assert [i for i, _ in starts] == [1, guest]
    assert starts[1] == (guest, False)


async def test_concurrency_gives_each_listener_what_a_sequential_run_gives_them(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = add_listeners(engine, 3)
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    sequential_segments = segments_by_listener(engine)
    sequential_spend = spend_by_listener(engine)

    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {WIPED} CASCADE"))
        # Different cache keys would hide a shared-state leak, so start from nothing.
    for path in config.publish.audio_dir.rglob("*.mp3"):
        path.unlink()

    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0

    assert sorted(segments_by_listener(engine)) == [1, *others]
    assert segments_by_listener(engine) == sequential_segments
    assert spend_by_listener(engine) == sequential_spend
    # Each run row holds only that listener's usage: it adds up to their daily_spend row.
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT listener_id, tokens, tts_characters FROM pipeline_runs")
        ).all()
    assert {(row[0], row[1], row[2]) for row in rows} == {
        (listener, *used) for listener, used in spend_by_listener(engine).items()
    }


# ── The global cap ─────────────────────────────────────────────────────────


@pytest.fixture
def capped(config: PipelineConfig) -> PipelineConfig:
    """Prices at which one listener's episode alone costs well over a cent."""
    return replace(
        config,
        spend=SpendConfig(
            cap_cents=1000, cents_per_million_tokens=200.0, cents_per_thousand_characters=30.0
        ),
    )


async def test_the_global_cap_skips_every_other_listener_and_alerts_once(
    engine: Engine,
    committed: None,
    capped: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first, second = add_listeners(engine, 2)
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "1")
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    morning = start_morning(monkeypatch, capped)

    assert await run_command._main(DAY) == 1

    assert morning.starts() == [1]
    assert {listener: status for listener, (status, _) in episode_rows(engine).items()} == {
        1: "published"
    }
    assert run_rows(engine) == [
        (1, "published"),
        (first, GLOBAL_CAP_STAGE),
        (second, GLOBAL_CAP_STAGE),
    ]
    assert capsys.readouterr().err.strip().splitlines()[-1] == (
        f"status=failed stage={GLOBAL_CAP_STAGE} listener=guest1"
    )
    assert len(morning.ntfy) == 1
    request = morning.ntfy[0]
    assert request.headers["Title"] == "earbrief: global spend cap reached"
    body = request.content.decode()
    assert str(DAY) in body and "2 listener" in body

    # A second run of the same date: still skipped, but no second alert.
    again = start_morning(monkeypatch, capped)
    assert await run_command._main(DAY) == 1
    assert again.ntfy == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT episode_date FROM global_cap_alerts")).all() == [(DAY,)]

    # Another date alerts again.
    tomorrow = DAY + dt.timedelta(days=1)
    later = start_morning(monkeypatch, capped, day=tomorrow)
    assert await run_command._main(tomorrow) == 1
    assert len(later.ntfy) == 1
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM global_cap_alerts")).scalar_one() == 2


async def test_a_listener_already_published_is_not_skipped_by_the_cap(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    (guest,) = add_listeners(engine, 1)
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0

    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "1")
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    assert (guest, "published") in run_rows(engine)
    assert GLOBAL_CAP_STAGE not in {outcome for _, outcome in run_rows(engine)}


async def test_a_broken_cap_check_costs_no_episode(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    others = add_listeners(engine, 2)
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "1")
    morning = start_morning(monkeypatch, config)

    def boom(*_: object, **__: object) -> bool:
        raise RuntimeError("cap table unreadable")

    monkeypatch.setattr(run_command, "global_cap_reached", boom)
    with caplog.at_level(logging.ERROR, logger="earbrief.run"):
        assert await run_command._main(DAY) == 0

    assert {status for status, _ in episode_rows(engine).values()} == {"published"}
    assert sorted(episode_rows(engine)) == [1, *others]
    assert any("cap table unreadable" in r.getMessage() for r in caplog.records)
    assert morning.ntfy == []


async def test_a_broken_alert_insert_costs_no_episode(
    engine: Engine,
    committed: None,
    capped: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    add_listeners(engine, 1)
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "1")
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    morning = start_morning(monkeypatch, capped)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE global_cap_alerts RENAME TO global_cap_alerts_x"))
    try:
        assert await run_command._main(DAY) == 1
    finally:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE global_cap_alerts_x RENAME TO global_cap_alerts"))

    assert episode_rows(engine)[1][0] == "published"
    assert morning.ntfy == []
