"""EAR-59: first-episode jobs, the build lock, the morning-run marker and the progress route.

Covers ``docs/specs/first-episode-jobs.md``: migration 0026; queueing from onboarding (one job, a
double submit, ``feed-link``, the setting off); the runner end to end on committed rows (the
episode is built from the day's stories with no shared stage, the date, the quiet window, the
lock, every outcome); the morning run's lock and marker; the 06:00 check's late joiners; and
``GET /onboarding/first-episode``.

A job dated yesterday finds yesterday's stories: ``script.window(episode_date)`` is the 48 hours
ending at the end of ``episode_date`` (UTC), whatever the clock says now.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import logging
import shutil
from collections.abc import Callable
from html import escape
from pathlib import Path

import anyio
import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from earbrief import accounts, feed_tokens, jobs, onboarding
from earbrief import run as run_command
from earbrief.guards import AlertConfig, check_published
from earbrief.listeners import create
from earbrief.llm import OfflineLLMClient
from earbrief.run import RESPONDERS, RunLimits
from earbrief.tts import FakeTTSClient, Speech, SpeechRequest
from earbrief.web import create_app
from earbrief.web.app import WebConfig
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from test_accounts import T0, count
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_onboarding import feed_token_of, finish_flow, invite, listener_of, make
from test_run import SOURCE
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import add_listeners, episode_rows, run_rows, start_morning
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import DAY
from test_web_layout import test_page_structure as check_structure

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
#: Midday of the day after the stories' date: outside the quiet window (04:45 to 08:00 ET).
NOW = dt.datetime.combine(DAY + dt.timedelta(days=1), dt.time(18), dt.UTC)
TOPIC = "secret-topic-ear59"
ALERTS = AlertConfig(topic="t", server="https://ntfy.invalid")


def at_et(hour: int, minute: int, *, day: dt.date | None = None) -> dt.datetime:
    from earbrief.local import TIMEZONE

    day = day or DAY + dt.timedelta(days=1)
    return dt.datetime.combine(day, dt.time(hour, minute), TIMEZONE).astimezone(dt.UTC)


# ── Helpers ────────────────────────────────────────────────────────────────


def start_listener(engine: Engine, name: str = "late") -> tuple[int, str]:
    """A started listener with a feed token, created after the morning run (no episode yet)."""
    with engine.begin() as conn:
        listener = create(conn, name).id
        conn.execute(
            text("UPDATE listeners SET started_at = :n WHERE id = :l"), {"n": NOW, "l": listener}
        )
        token = feed_tokens.rotate(conn, None, NOW, listener_id=listener).token
        jobs.enqueue_first_episode(conn, listener, now=NOW)
    return listener, token


def publish_row(engine: Engine, listener: int, day: dt.date) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, :s)"),
            {"l": listener, "d": day, "s": "published"},
        )


def job_row(engine: Engine, listener: int) -> tuple[str, str | None, dt.date | None]:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, outcome, episode_date FROM jobs WHERE listener_id = :l"),
            {"l": listener},
        ).one()
    return (row[0], row[1], row[2])


def marker(engine: Engine, day: dt.date = DAY) -> tuple[object, object, object] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT started_at, stories_built_at, finished_at FROM morning_runs "
                "WHERE episode_date = :d"
            ),
            {"d": day},
        ).first()
    return None if row is None else (row[0], row[1], row[2])


def set_marker(engine: Engine, day: dt.date, *, built: bool = True, finished: bool = True) -> None:
    stamp = dt.datetime.combine(day, dt.time(9), dt.UTC)
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO morning_runs
                        (episode_date, started_at, stories_built_at, finished_at)
                    VALUES (:d, :s, :b, :f)
                    ON CONFLICT (episode_date) DO UPDATE
                    SET stories_built_at = EXCLUDED.stories_built_at,
                        finished_at = EXCLUDED.finished_at"""),
            {"d": day, "s": stamp, "b": stamp if built else None, "f": stamp if finished else None},
        )


class Hosts:
    """The mocked HTTP of a job run: only ntfy is ever called."""

    def __init__(self) -> None:
        self.ntfy: list[httpx.Request] = []

    def client(self) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            self.ntfy.append(request)
            return httpx.Response(200)

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


async def run_next(
    engine: Engine,
    config: PipelineConfig,
    *,
    now: dt.datetime = NOW,
    limits: RunLimits | None = None,
    tts: FakeTTSClient | None = None,
    hosts: Hosts | None = None,
    **kwargs: object,
) -> int:
    ready = run_command.Preflight(OfflineLLMClient(RESPONDERS), tts or FakeTTSClient(), [SOURCE])
    hosts = hosts or Hosts()
    async with hosts.client() as http:
        return await jobs.run_next(
            engine,
            now=now,
            preflight=lambda: ready,
            config=config,
            limits=limits or RunLimits(),
            http=http,
            **kwargs,  # type: ignore[arg-type]
        )


async def morning_with_stories(
    engine: Engine, config: PipelineConfig, mp: pytest.MonkeyPatch
) -> None:
    start_morning(mp, config)
    assert await run_command._main(DAY) == 0


def web(engine: Engine, tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            WebConfig(
                feed_token="f" * 30,
                public_base_url="https://earbrief.example.test",
                audio_dir=tmp_path,
                listen_salt="s" * 30,
                admin_token="a" * 30,
            )
        )
    )


# ── Migration 0026 ─────────────────────────────────────────────────────────


def test_migration_0026_adds_two_tables_and_downgrades_over_existing_rows(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0026", ROOT / "migrations/versions/0026_jobs.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    listener = create(conn, "m").id
    conn.execute(
        text("INSERT INTO jobs (listener_id, kind) VALUES (:l, 'first_episode')"), {"l": listener}
    )
    conn.execute(
        text("INSERT INTO morning_runs (episode_date, started_at) VALUES (:d, now())"), {"d": DAY}
    )

    def tables() -> int:
        return conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE tablename IN ('jobs', 'morning_runs')")
        ).scalar_one()

    listeners = count(conn, "listeners")
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert tables() == 0
        migration.upgrade()
    assert tables() == 2
    assert count(conn, "listeners") == listeners
    conn.execute(
        text("INSERT INTO jobs (listener_id, kind) VALUES (:l, 'first_episode')"), {"l": listener}
    )
    with pytest.raises(Exception, match="jobs"):  # one first episode per account
        conn.execute(
            text("INSERT INTO jobs (listener_id, kind) VALUES (:l, 'first_episode')"),
            {"l": listener},
        )


# ── Queueing ───────────────────────────────────────────────────────────────


def jobs_of(conn: Connection) -> list[tuple[int, str]]:
    return [tuple(r) for r in conn.execute(text("SELECT listener_id, status FROM jobs"))]  # type: ignore[misc]


def test_finishing_onboarding_with_the_setting_on_queues_exactly_one_job(
    conn, tmp_path, mail, clock
) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    html = finish_flow(site)
    assert jobs_of(conn) == [(listener_of(conn), "queued")]
    assert "Your first episode is queued." in html
    assert 'role="status"' in html and 'aria-live="polite"' in html
    assert "/onboarding/first-episode" in html and "Check again" in html
    assert "arrives tomorrow morning" not in html


def test_a_double_submit_stores_one_setup_row_and_one_job_and_a_working_token(
    conn, tmp_path, mail, clock
) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    first = feed_token_of(finish_flow(site))
    listener = listener_of(conn)
    rules = text("SELECT count(*) FROM preferences WHERE listener_id = :l AND kind = 'setup'")
    assert conn.execute(rules, {"l": listener}).scalar_one() == 1

    # The browser's second POST of the same form: a started user goes to the account page.
    again = site.client.post("/onboarding/about", data={"want": "x"}, follow_redirects=False)
    assert again.status_code == 303 and again.headers["location"] == "/account"
    # The race itself: two requests past the redirect check. The second finds the listener started.
    second = onboarding.complete(conn, listener, "x", None, now=T0)
    jobs.enqueue_first_episode(conn, listener, now=T0)

    assert conn.execute(rules, {"l": listener}).scalar_one() == 1
    assert jobs_of(conn) == [(listener, "queued")]
    assert second != first
    assert site.client.get("/feed.xml", params={"t": second}).status_code == 200


def test_complete_locks_the_listener_row_so_a_second_request_waits(
    conn, engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(onboarding, "finish", lambda *a, **k: "token")
    onboarding.complete(conn, 1, "x", None, now=T0)  # holds the listener's row lock until commit
    other = engine.connect()
    try:
        other.execute(text("SET lock_timeout = '200ms'"))
        with pytest.raises(Exception, match=r"lock timeout|canceling statement"):
            other.execute(text("SELECT 1 FROM listeners WHERE id = 1 FOR UPDATE"))
    finally:
        other.close()


def test_feed_link_queues_nothing(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    finish_flow(site)
    conn.execute(text("DELETE FROM jobs"))
    r = site.client.post("/onboarding/feed-link", follow_redirects=False)
    assert r.status_code < 400
    assert jobs_of(conn) == []


def test_with_the_setting_off_no_job_is_queued_and_the_page_keeps_the_tomorrow_line(
    conn, tmp_path, mail, clock
) -> None:
    site = make(conn, tmp_path, mail, clock)
    invite(site)
    html = finish_flow(site)
    assert jobs_of(conn) == []
    assert "You\u2019re set up. Your first episode arrives tomorrow morning." in html
    assert "/onboarding/first-episode" not in html  # no polling script


def test_the_setting_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRST_EPISODE_JOBS", raising=False)
    assert WebConfig.from_env().first_episode_jobs is False
    monkeypatch.setenv("FIRST_EPISODE_JOBS", "yes")
    assert WebConfig.from_env().first_episode_jobs is False
    monkeypatch.setenv("FIRST_EPISODE_JOBS", "1")
    assert WebConfig.from_env().first_episode_jobs is True


# ── Progress ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "state"),
    [
        ("queued", "queued"),
        ("running", "running"),
        ("published", "published"),
        ("failed", "later"),
        ("skipped", "later"),
    ],
)
def test_the_progress_route_answers_each_state_with_its_message(
    conn, tmp_path, mail, clock, status: str, state: str
) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    finish_flow(site)
    conn.execute(text("UPDATE jobs SET status = :s"), {"s": status})
    r = site.client.get("/onboarding/first-episode")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert r.json() == {"state": state, "message": jobs.MESSAGES[state]}
    page = site.client.get("/onboarding/subscribe")
    assert escape(jobs.MESSAGES[state]).replace("&#x27;", "'") in page.text.replace(
        "&#x27;", "'"
    ).replace("&#39;", "'")
    assert ("Check again" in page.text) is (state in ("queued", "running"))


def test_the_progress_route_says_none_when_no_job_was_queued(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock)
    invite(site)
    finish_flow(site)
    r = site.client.get("/onboarding/first-episode")
    assert r.json() == {"state": "none", "message": "Your first episode arrives tomorrow morning."}
    assert "first-episode" not in site.client.get("/onboarding/subscribe").text


def test_the_progress_route_is_a_404_without_a_session(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    assert site.client.get("/onboarding/first-episode").status_code == 404
    accounts.add_user(conn, "admin@x.test", status="active", is_admin=True, now=T0)
    assert site.sign_in("admin@x.test")  # signed in, but no listener
    assert site.client.get("/onboarding/first-episode").status_code == 404


def test_one_user_never_sees_anothers_job(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site, "a@x.test")
    token = feed_token_of(finish_flow(site))
    conn.execute(text("UPDATE jobs SET status = 'published'"))
    assert site.client.get("/onboarding/first-episode").json()["state"] == "published"

    site.client.cookies.clear()
    invite(site, "b@x.test")
    r = site.client.get("/onboarding/first-episode")
    assert r.json() == {"state": "none", "message": jobs.MESSAGES["none"]}
    assert token not in r.text and "a@x.test" not in r.text
    # Nothing in the answer carries a token, a URL or an email, for the owner either.
    site.client.cookies.clear()
    assert site.sign_in("a@x.test")
    assert set(site.client.get("/onboarding/first-episode").json()) == {"state", "message"}


def test_a_later_visit_shows_the_notice_without_a_url(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    finish_flow(site)
    page = site.client.get("/onboarding/subscribe")
    assert "/feed.xml" not in page.text
    assert "Your first episode is queued." in page.text


# ── The runner, end to end ─────────────────────────────────────────────────


async def test_a_job_builds_the_first_episode_from_the_days_stories(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    primary = (episode_rows(engine), run_rows(engine))
    with engine.connect() as conn:
        primary_stages = (
            conn.execute(text("SELECT stage_ms FROM pipeline_runs WHERE listener_id = 1"))
            .scalars()
            .all()
        )
    listener, token = start_listener(engine)

    assert await run_next(engine, config) == 0

    assert job_row(engine, listener) == ("published", None, DAY)
    assert episode_rows(engine)[listener][0] == "published"
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT outcome, stage_ms FROM pipeline_runs WHERE listener_id = :l"),
            {"l": listener},
        ).all()
        after_primary = (
            conn.execute(text("SELECT stage_ms FROM pipeline_runs WHERE listener_id = 1"))
            .scalars()
            .all()
        )
    assert len(rows) == 1 and rows[0][0] == "published"
    assert not {"ingest", "normalize", "cluster"} & set(rows[0][1])  # no shared stage ran
    assert after_primary == primary_stages
    assert {k: v for k, v in episode_rows(engine).items() if k == 1} == {1: primary[0][1]}
    assert [r for r in run_rows(engine) if r[0] == 1] == [r for r in primary[1] if r[0] == 1]

    feed = web(engine, tmp_path).get("/feed.xml", params={"t": token})
    assert feed.status_code == 200
    with engine.connect() as conn:
        episode = conn.execute(
            text("SELECT id FROM episodes WHERE listener_id = :l"), {"l": listener}
        ).scalar_one()
    assert f"earbrief-episode-{episode}" in feed.text

    # Run again: nothing is queued, nothing changes.
    assert await run_next(engine, config) == 0
    assert job_row(engine, listener)[0] == "published"


async def test_a_job_uses_the_latest_built_date_not_todays(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    # Today's morning run has not built anything yet: its marker has no stories_built_at.
    set_marker(engine, DAY + dt.timedelta(days=1), built=False, finished=True)
    listener, _ = start_listener(engine)

    assert await run_next(engine, config) == 0

    assert job_row(engine, listener)[2] == DAY
    assert episode_rows(engine, DAY)[listener][0] == "published"


async def test_the_date_falls_back_to_the_latest_run_that_clustered_with_no_marker(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM morning_runs"))
    listener, _ = start_listener(engine)

    assert await run_next(engine, config) == 0

    assert job_row(engine, listener) == ("published", None, DAY)


async def test_with_no_built_date_at_all_the_job_stays_queued(
    engine: Engine, committed: None, config: PipelineConfig
) -> None:
    listener, _ = start_listener(engine)
    assert await run_next(engine, config) == 0
    assert job_row(engine, listener) == ("queued", None, None)


async def test_a_job_is_not_run_while_the_morning_run_is_in_its_window(
    engine: Engine, committed: None, config: PipelineConfig
) -> None:
    day = DAY + dt.timedelta(days=1)
    set_marker(engine, DAY, finished=True)
    listener, _ = start_listener(engine)
    publish_row(engine, listener, DAY)
    set_marker(engine, day, built=False, finished=False)

    # 04:50 ET, today's run not finished: nothing is done.
    assert await run_next(engine, config, now=at_et(4, 50)) == 0
    assert job_row(engine, listener)[0] == "queued"
    # 04:44 is before the window, and the job goes through.
    assert await run_next(engine, config, now=at_et(4, 44)) == 0
    assert job_row(engine, listener)[0] == "published"


async def test_a_finished_marker_lets_the_job_run_inside_the_window(
    engine: Engine, committed: None, config: PipelineConfig
) -> None:
    set_marker(engine, DAY, finished=True)
    listener, _ = start_listener(engine)
    publish_row(engine, listener, DAY)
    set_marker(engine, DAY + dt.timedelta(days=1), built=False, finished=True)
    assert await run_next(engine, config, now=at_et(6, 30)) == 0
    assert job_row(engine, listener)[0] == "published"


async def test_at_0805_the_window_has_ended_even_with_no_marker(
    engine: Engine, committed: None, config: PipelineConfig
) -> None:
    set_marker(engine, DAY, finished=True)
    listener, _ = start_listener(engine)
    publish_row(engine, listener, DAY)
    assert marker(engine, DAY + dt.timedelta(days=1)) is None
    assert await run_next(engine, config, now=at_et(8, 5)) == 0
    assert job_row(engine, listener)[0] == "published"
    assert await run_next(engine, config, now=at_et(8, 0)) == 0


async def test_with_the_lock_held_elsewhere_the_job_stays_queued(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    holder = jobs.try_acquire(engine)
    assert holder is not None
    try:
        assert await run_next(engine, config) == 0
        assert job_row(engine, listener) == ("queued", None, None)
        assert listener not in episode_rows(engine)
    finally:
        jobs.release(holder)
    assert await run_next(engine, config) == 0
    assert job_row(engine, listener)[0] == "published"


async def test_the_lock_is_released_after_a_job(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    start_listener(engine)
    await run_next(engine, config)
    again = jobs.try_acquire(engine)
    assert again is not None
    jobs.release(again)


async def test_a_listener_who_already_has_the_episode_is_published_with_no_run(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    publish_row(engine, listener, DAY)
    runs = len(run_rows(engine))

    assert await run_next(engine, config) == 0

    assert job_row(engine, listener) == ("published", "already_published", DAY)
    assert len(run_rows(engine)) == runs


async def test_the_global_cap_skips_the_job_with_one_alert(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE daily_spend SET tokens = 5000000 "
                "WHERE listener_id = 1 AND episode_date = :d"
            ),
            {"d": DAY},
        )
    from dataclasses import replace

    from earbrief.guards import SpendConfig

    priced = replace(config, spend=SpendConfig(cap_cents=1000, cents_per_million_tokens=200.0))
    hosts = Hosts()
    runs = len(run_rows(engine))

    assert await run_next(engine, priced, limits=RunLimits(global_cap_cents=1), hosts=hosts) == 0

    assert job_row(engine, listener) == ("skipped", "global_spend_cap", DAY)
    assert len(run_rows(engine)) == runs  # no pipeline_runs row for a skipped job
    with engine.connect() as conn:
        assert conn.execute(text("SELECT episode_date FROM global_cap_alerts")).all() == [(DAY,)]
    assert len(hosts.ntfy) == 1
    assert listener not in episode_rows(engine)


async def test_a_failed_stage_fails_the_job_with_the_stage_and_it_is_never_retried(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)

    async def broken(*args: object, **kwargs: object) -> PipelineResult:
        raise PipelineError(
            "script", PipelineResult(episode_date=DAY, listener_id=listener), RuntimeError("secret")
        )

    monkeypatch.setattr(run_command, "run_pipeline", broken)
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    hosts = Hosts()

    assert await run_next(engine, config, hosts=hosts) == 0

    assert job_row(engine, listener) == ("failed", "script", DAY)
    # The alert names the listener, so it is not read as a failed morning episode.
    assert len(hosts.ntfy) == 1
    assert b"(late)" in hosts.ntfy[0].content
    assert episode_rows(engine).get(listener, ("none",))[0] != "published"
    runs = len(run_rows(engine))
    # The next tick does nothing: a failed job is not retried.
    assert await run_next(engine, config) == 0
    assert job_row(engine, listener)[:2] == ("failed", "script")
    assert len(run_rows(engine)) == runs


async def test_a_checkpoint_past_the_deadline_fails_the_job_with_timeout_and_publishes_nothing(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)
    ticks = iter([0.0] + [10_000.0] * 1000)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters) "
                "VALUES (:l, :d, 7, 3)"
            ),
            {"l": listener, "d": DAY},
        )
    runs = len(run_rows(engine))

    assert await run_next(engine, config, deadline_s=900.0, monotonic=lambda: next(ticks)) == 0

    assert job_row(engine, listener) == ("failed", "timeout", DAY)
    assert episode_rows(engine).get(listener, ("none",))[0] != "published"
    # The stage in flight was rolled back, yet its usage is in daily_spend (once) and in a
    # pipeline_runs row with outcome 'timeout'.
    with engine.connect() as conn:
        run = conn.execute(
            text(
                "SELECT outcome, tokens, tts_characters FROM pipeline_runs "
                "WHERE listener_id = :l AND outcome = 'timeout'"
            ),
            {"l": listener},
        ).one()
        spend = conn.execute(
            text("SELECT tokens, tts_characters FROM daily_spend WHERE listener_id = :l"),
            {"l": listener},
        ).one()
    assert len(run_rows(engine)) == runs + 1
    assert run[1] > 0
    assert tuple(spend) == (7 + run[1], 3 + run[2])


class HangingTTS(FakeTTSClient):
    async def synthesize(self, request: SpeechRequest) -> Speech:
        await anyio.sleep(60)
        return await super().synthesize(request)


async def test_a_call_that_hangs_is_stopped_at_the_deadline(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine)

    assert await run_next(engine, config, tts=HangingTTS(), deadline_s=0.5) == 0

    assert job_row(engine, listener)[:2] == ("failed", "timeout")
    assert episode_rows(engine).get(listener, ("none",))[0] != "published"


async def test_a_stale_running_job_becomes_failed_stale(
    engine: Engine, committed: None, config: PipelineConfig
) -> None:
    listener, _ = start_listener(engine)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET status = 'running', started_at = :s"),
            {"s": NOW - dt.timedelta(minutes=21)},
        )
    fresh, _ = start_listener(engine, "fresh")
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET status = 'running', started_at = :s WHERE listener_id = :l"),
            {"s": NOW - dt.timedelta(minutes=5), "l": fresh},
        )

    assert await run_next(engine, config) == 0

    assert job_row(engine, listener)[:2] == ("failed", "stale")
    assert job_row(engine, fresh)[0] == "running"


async def test_the_oldest_queued_job_goes_first_and_one_runs_per_tick(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    first, _ = start_listener(engine, "first")
    second, _ = start_listener(engine, "second")

    await run_next(engine, config)
    assert (job_row(engine, first)[0], job_row(engine, second)[0]) == ("published", "queued")
    await run_next(engine, config)
    assert job_row(engine, second)[0] == "published"


async def test_a_job_builds_only_its_own_listener(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    (other,) = add_listeners(engine, 1)  # an existing listener with no job and no episode yet
    listener, _ = start_listener(engine)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM episodes WHERE listener_id = :l"), {"l": other})

    await run_next(engine, config)

    assert listener in episode_rows(engine) and other not in episode_rows(engine)


async def test_the_runner_prints_no_secret(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    _, token = start_listener(engine)
    capsys.readouterr()
    with caplog.at_level(logging.DEBUG):
        await run_next(engine, config)
    seen = capsys.readouterr()
    assert token not in seen.out + seen.err + caplog.text
    # The listener's name is now the run line's label, as in a morning run of several listeners;
    # what must never appear is an email address or a feed URL.
    assert "@" not in seen.out + seen.err
    assert "/feed.xml" not in seen.out + seen.err


# ── The morning run: marker and lock ───────────────────────────────────────


async def test_the_marker_records_start_stories_and_finish(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    started, built, finished = marker(engine)  # type: ignore[misc]
    assert started and built and finished
    assert started <= built <= finished  # type: ignore[operator]


async def test_a_rerun_keeps_the_stories_built_time_and_resets_the_finish(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    _, built, finished = marker(engine)  # type: ignore[misc]
    seen: list[object] = []
    real = run_command._run_morning

    async def watch(*args: object, **kwargs: object) -> int:
        seen.append(marker(engine))
        return await real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "_run_morning", watch)
    start_morning(monkeypatch, config)
    monkeypatch.setattr(run_command, "_run_morning", watch)
    assert await run_command._main(DAY) == 0

    (during,) = seen
    assert during[1] == built and during[2] is None  # type: ignore[index]
    assert marker(engine)[2] > finished  # type: ignore[index,operator]


async def test_the_finish_is_written_even_when_the_run_raises(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_morning(monkeypatch, config)

    async def boom(*args: object, **kwargs: object) -> int:
        raise RuntimeError("boom")

    monkeypatch.setattr(run_command, "_run_morning", boom)
    with pytest.raises(RuntimeError):
        await run_command._main(DAY)
    started, built, finished = marker(engine)  # type: ignore[misc]
    assert started and finished and built is None


async def test_a_marker_write_failure_does_not_stop_the_run(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    start_morning(monkeypatch, config)
    for name in ("_MARK_START", "_MARK_BUILT", "_MARK_FINISHED"):
        monkeypatch.setattr(jobs, name, text("INSERT INTO no_such_table VALUES (1)"))
    with caplog.at_level(logging.WARNING, logger="earbrief.jobs"):
        assert await run_command._main(DAY) == 0
    assert episode_rows(engine)[1][0] == "published"
    assert marker(engine) is None
    assert any("marker not written" in r.getMessage() for r in caplog.records)


async def test_the_morning_run_waits_for_the_lock_then_runs_with_an_alert(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "LOCK_WAIT", "300ms")
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    morning = start_morning(monkeypatch, config)
    holder = jobs.try_acquire(engine)
    assert holder is not None
    try:
        assert await run_command._main(DAY) == 0
    finally:
        jobs.release(holder)

    assert episode_rows(engine)[1][0] == "published"
    assert [r.headers["Title"] for r in morning.ntfy] == [jobs.LOCK_ALERT_TITLE]
    assert marker(engine)[2] is not None  # type: ignore[index]
    got = jobs.try_acquire(engine)  # and the run left the lock free
    assert got is not None
    jobs.release(got)


async def test_the_morning_run_takes_the_lock_while_it_runs_and_frees_it_after(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    morning = start_morning(monkeypatch, config)
    held: list[bool] = []
    real = run_command._run_morning

    async def probe(*args: object, **kwargs: object) -> int:
        other = jobs.try_acquire(engine)
        held.append(other is None)
        jobs.release(other)
        return await real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "_run_morning", probe)
    assert await run_command._main(DAY) == 0
    assert held == [True] and morning.ntfy == []
    free = jobs.try_acquire(engine)
    assert free is not None
    jobs.release(free)


# ── The 06:00 check ────────────────────────────────────────────────────────


async def test_the_check_leaves_out_a_listener_who_started_after_the_morning_run_began(
    conn: Connection,
) -> None:
    ran = dt.datetime.combine(DAY, dt.time(9), dt.UTC)
    late = create(conn, "late").id
    conn.execute(
        text("UPDATE listeners SET started_at = :s WHERE id = :l"),
        {"s": ran + dt.timedelta(hours=1), "l": late},
    )
    conn.execute(
        text(
            "INSERT INTO episodes (listener_id, episode_date, status) VALUES (1, :d, 'published')"
        ),
        {"d": DAY},
    )
    conn.execute(
        text("INSERT INTO morning_runs (episode_date, started_at) VALUES (:d, :s)"),
        {"d": DAY, "s": ran},
    )
    posts: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        posts.append(request)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        assert await check_published(conn, http, episode_date=DAY, alerts=ALERTS) is False
        # Started before the run began: still counted as missed.
        conn.execute(
            text("UPDATE listeners SET started_at = :s WHERE id = :l"),
            {"s": ran - dt.timedelta(hours=1), "l": late},
        )
        assert await check_published(conn, http, episode_date=DAY, alerts=ALERTS) is True
        # No marker for the date: as before, the late listener counts.
        conn.execute(text("DELETE FROM morning_runs"))
        conn.execute(
            text("UPDATE listeners SET started_at = :s WHERE id = :l"),
            {"s": ran + dt.timedelta(hours=1), "l": late},
        )
        assert await check_published(conn, http, episode_date=DAY, alerts=ALERTS) is True
    assert len(posts) == 2


# ── Tester additions ───────────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["queued", "running"])
def test_the_live_subscribe_page_has_the_notice_and_poller_and_passes_the_layout_checks(
    conn, tmp_path, mail, clock, status: str
) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    html = finish_flow(site)
    assert 'id="first-episode"' in html and "setTimeout(poll, 10000)" in html
    check_structure({"onboarding_subscribe": html}, "onboarding_subscribe")

    conn.execute(text("UPDATE jobs SET status = :s"), {"s": status})
    later = site.client.get("/onboarding/subscribe").text
    assert 'id="first-episode"' in later and 'aria-live="polite"' in later
    assert "/onboarding/first-episode" in later and "Check again" in later
    check_structure({"onboarding_subscribe": later}, "onboarding_subscribe")

    # A settled state: the notice stays, the poller does not.
    conn.execute(text("UPDATE jobs SET status = 'published'"))
    done = site.client.get("/onboarding/subscribe").text
    assert "Your first episode is in your feed." in done
    assert "/onboarding/first-episode" not in done
    check_structure({"onboarding_subscribe": done}, "onboarding_subscribe")


def test_the_about_page_disables_continue_on_submit(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site)
    r = site.client.post("/onboarding/topics", data={"topics": ["world"]}, follow_redirects=False)
    assert r.status_code == 303
    page = site.client.get("/onboarding/about").text
    assert 'form[action="/onboarding/about"]' in page
    assert "button.disabled = true" in page


def test_each_user_sees_only_their_own_job_when_both_have_one(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock, first_episode_jobs=True)
    invite(site, "a@x.test")
    finish_flow(site)
    a = listener_of(conn, "a@x.test")
    conn.execute(text("UPDATE jobs SET status = 'published' WHERE listener_id = :l"), {"l": a})

    site.client.cookies.clear()
    invite(site, "b@x.test")
    finish_flow(site)
    b = listener_of(conn, "b@x.test")
    assert sorted(jobs_of(conn)) == sorted([(a, "published"), (b, "queued")])
    assert site.client.get("/onboarding/first-episode").json()["state"] == "queued"
    assert "is in your feed" not in site.client.get("/onboarding/subscribe").text

    conn.execute(text("UPDATE jobs SET status = 'failed' WHERE listener_id = :l"), {"l": b})
    assert site.client.get("/onboarding/first-episode").json()["state"] == "later"
    site.client.cookies.clear()
    assert site.sign_in("a@x.test")
    assert site.client.get("/onboarding/first-episode").json()["state"] == "published"


async def test_the_window_holds_with_no_marker_row_at_all_until_0800(
    engine: Engine, committed: None, config: PipelineConfig
) -> None:
    set_marker(engine, DAY, finished=True)
    listener, _ = start_listener(engine)
    publish_row(engine, listener, DAY)
    assert marker(engine, DAY + dt.timedelta(days=1)) is None

    assert await run_next(engine, config, now=at_et(4, 45)) == 0
    assert job_row(engine, listener)[0] == "queued"
    assert await run_next(engine, config, now=at_et(7, 59)) == 0
    assert job_row(engine, listener)[0] == "queued"
    assert await run_next(engine, config, now=at_et(8, 0)) == 0
    assert job_row(engine, listener)[0] == "published"


async def test_the_jobs_episode_is_not_in_the_primary_listeners_feed(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, token = start_listener(engine)
    assert await run_next(engine, config) == 0
    with engine.connect() as conn:
        mine = conn.execute(
            text("SELECT id FROM episodes WHERE listener_id = :l"), {"l": listener}
        ).scalar_one()
        primary = conn.execute(text("SELECT id FROM episodes WHERE listener_id = 1")).scalar_one()
    client = web(engine, tmp_path)
    theirs = client.get("/feed.xml", params={"t": token}).text
    main_feed = client.get("/feed.xml", params={"t": "f" * 30}).text
    assert f"earbrief-episode-{mine}" in theirs and f"earbrief-episode-{primary}" not in theirs
    assert (
        f"earbrief-episode-{primary}" in main_feed and f"earbrief-episode-{mine}" not in main_feed
    )


async def test_the_morning_run_proceeds_when_the_lock_connection_cannot_be_opened(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    morning = start_morning(monkeypatch, config)

    def broken(engine: Engine) -> Connection:
        raise RuntimeError("no connection")

    monkeypatch.setattr(jobs, "_lock_connection", broken)
    assert await run_command._main(DAY) == 0
    assert episode_rows(engine)[1][0] == "published"
    assert [r.headers["Title"] for r in morning.ntfy] == [jobs.LOCK_ALERT_TITLE]


def spend_of(engine: Engine, listener: int) -> tuple[int, int]:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT tokens, tts_characters FROM daily_spend "
                "WHERE listener_id = :l AND episode_date = :d"
            ),
            {"l": listener, "d": DAY},
        ).one()
    return (int(row[0]), int(row[1]))


@pytest.mark.parametrize("at", [1, 2, 3], ids=["script", "tts", "publish"])
async def test_a_timeout_after_committed_stages_counts_the_runs_whole_usage_once(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    at: int,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)

    # A reference listener, identical to the one that times out, runs to the end: its spend is
    # what one whole run of these stages costs.
    # The TTS cache is emptied before each job, so both pay for every segment.
    def uncache() -> None:
        shutil.rmtree(config.tts.audio_dir / "cache", ignore_errors=True)

    ref, _ = start_listener(engine, "ref")
    uncache()
    assert await run_next(engine, config) == 0
    assert job_row(engine, ref)[0] == "published"
    whole = spend_of(engine, ref)
    assert whole[0] > 0 and whole[1] > 0

    listener, _ = start_listener(engine, "late")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters) "
                "VALUES (:l, :d, 7, 3)"
            ),
            {"l": listener, "d": DAY},
        )
    # The deadline passes at checkpoint ``at``: the stages before it have committed their spend,
    # the one in flight is rolled back.
    ticks = iter([0.0] + [0.0] * (at - 1) + [10_000.0] * 100)
    runs = len(run_rows(engine))
    uncache()

    assert await run_next(engine, config, deadline_s=900.0, monotonic=lambda: next(ticks)) == 0

    assert job_row(engine, listener) == ("failed", "timeout", DAY)
    assert episode_rows(engine).get(listener, ("none",))[0] != "published"
    # A timeout at the script checkpoint stops the run before TTS: no characters were used.
    used = (whole[0], whole[1] if at >= 2 else 0)
    assert spend_of(engine, listener) == (7 + used[0], 3 + used[1])
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT outcome, tokens, tts_characters FROM pipeline_runs WHERE listener_id = :l"
            ),
            {"l": listener},
        ).all()
    assert len(run_rows(engine)) == runs + 1
    assert [tuple(r) for r in rows] == [("timeout", *used)]


ERROR_MARKER = "marker-secret-message-ear59b"


def failing_clock(at: int) -> Callable[[], float]:
    """A clock that raises RuntimeError at checkpoint ``at`` (the first call is the job's start)."""
    calls = iter(range(10_000))

    def clock() -> float:
        if next(calls) >= at:
            raise RuntimeError(ERROR_MARKER)
        return 0.0

    return clock


@pytest.mark.parametrize("at", [1, 2], ids=["script", "tts"])
async def test_an_unexpected_error_counts_the_runs_whole_usage_once(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    at: int,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)

    def uncache() -> None:
        shutil.rmtree(config.tts.audio_dir / "cache", ignore_errors=True)

    ref, _ = start_listener(engine, "ref")
    uncache()
    assert await run_next(engine, config) == 0
    whole = spend_of(engine, ref)
    assert whole[0] > 0 and whole[1] > 0

    listener, token = start_listener(engine, "late")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters) "
                "VALUES (:l, :d, 7, 3)"
            ),
            {"l": listener, "d": DAY},
        )
    runs = len(run_rows(engine))
    uncache()
    capsys.readouterr()

    with caplog.at_level(logging.DEBUG):
        assert await run_next(engine, config, deadline_s=900.0, monotonic=failing_clock(at)) == 1

    assert job_row(engine, listener) == ("failed", "error", DAY)
    used = (whole[0], whole[1] if at >= 2 else 0)
    assert spend_of(engine, listener) == (7 + used[0], 3 + used[1])
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT outcome, tokens, tts_characters FROM pipeline_runs WHERE listener_id = :l"
            ),
            {"l": listener},
        ).all()
    assert len(run_rows(engine)) == runs + 1
    assert [tuple(r) for r in rows] == [("error", *used)]
    out = capsys.readouterr()
    everything = out.out + out.err + caplog.text
    assert ERROR_MARKER not in everything
    assert token not in everything


async def test_an_unexpected_error_still_fails_the_job_when_the_accounting_fails(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine, "late")

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("database gone")

    monkeypatch.setattr(jobs, "_account_for_failed_run", broken)
    assert await run_next(engine, config, deadline_s=900.0, monotonic=failing_clock(1)) == 1
    assert job_row(engine, listener) == ("failed", "error", DAY)


async def test_a_timeout_still_fails_the_job_at_once_when_the_accounting_fails(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine, "late")
    ticks = iter([0.0] + [10_000.0] * 1000)

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("database gone")

    monkeypatch.setattr(jobs, "_account_for_failed_run", broken)
    with caplog.at_level(logging.DEBUG):
        assert await run_next(engine, config, deadline_s=900.0, monotonic=lambda: next(ticks)) == 0
    assert job_row(engine, listener) == ("failed", "timeout", DAY)
    assert "job spend not recorded: OSError" in caplog.text


async def test_a_real_accounts_job_names_it_only_by_its_listener_label_everywhere(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """EI-8 on the failure path: the output, the log and the alert carry the account's
    ``listener-N`` label, never its email, feed token or feed URL."""
    await morning_with_stories(engine, config, monkeypatch)
    email = "real.person@example.test"
    with engine.begin() as tx:
        user = accounts.add_user(tx, email, status="invited", now=T0)
        listener = accounts.activate(tx, user, now=T0)
        assert listener is not None
        tx.execute(
            text("UPDATE listeners SET started_at = :n WHERE id = :l"), {"n": NOW, "l": listener}
        )
        token = feed_tokens.rotate(tx, None, NOW, listener_id=listener).token
        jobs.enqueue_first_episode(tx, listener, now=NOW)

    async def broken(*args: object, **kwargs: object) -> PipelineResult:
        raise PipelineError(
            "script", PipelineResult(episode_date=DAY, listener_id=listener), RuntimeError("x")
        )

    monkeypatch.setattr(run_command, "run_pipeline", broken)
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    hosts = Hosts()
    capsys.readouterr()
    try:
        with caplog.at_level(logging.DEBUG):
            assert await run_next(engine, config, hosts=hosts) == 0
    finally:  # the committed fixture's wipe does not know the users table
        with engine.begin() as tx:
            tx.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
    seen = capsys.readouterr()
    everything = (
        seen.out
        + seen.err
        + caplog.text
        + "".join(r.content.decode() + str(r.url) for r in hosts.ntfy)
    )
    assert job_row(engine, listener)[:2] == ("failed", "script")
    assert f"listener-{listener}" in everything
    for secret in (token, email, "@", "/feed.xml", "real.person"):
        assert secret not in everything, secret


# EAR-59b, tester's additions.


class RaisingTTS(FakeTTSClient):
    """Synthesizes normally, then raises a RuntimeError (with secrets in its message) on call
    ``on``. ``charged`` is what the run's budget was charged for the calls that returned."""

    def __init__(self, on: int, message: str) -> None:
        super().__init__()
        self.on = on
        self.message = message
        self.calls = 0
        self.charged = 0

    async def synthesize(self, request: SpeechRequest) -> Speech:
        self.calls += 1
        if self.calls >= self.on:
            raise RuntimeError(self.message)
        speech = await super().synthesize(request)
        self.charged += speech.characters or len(request.text)
        return speech


async def test_an_error_inside_the_tts_stage_counts_what_was_spent_and_leaks_nothing(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A bug part way through TTS (some segments paid for, the stage not finished), for a real
    account: the paid characters and the committed script's tokens land in daily_spend once, and
    no message, email or feed token reaches the output or the log (EI-8, EI-9)."""
    await morning_with_stories(engine, config, monkeypatch)

    def uncache() -> None:
        shutil.rmtree(config.tts.audio_dir / "cache", ignore_errors=True)

    ref, _ = start_listener(engine, "ref")
    uncache()
    assert await run_next(engine, config) == 0
    whole = spend_of(engine, ref)

    email = "real.person@example.test"
    with engine.begin() as tx:
        user = accounts.add_user(tx, email, status="invited", now=T0)
        listener = accounts.activate(tx, user, now=T0)
        assert listener is not None
        tx.execute(
            text("UPDATE listeners SET started_at = :n WHERE id = :l"), {"n": NOW, "l": listener}
        )
        token = feed_tokens.rotate(tx, None, NOW, listener_id=listener).token
        jobs.enqueue_first_episode(tx, listener, now=NOW)
        tx.execute(
            text(
                "INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters) "
                "VALUES (:l, :d, 7, 3)"
            ),
            {"l": listener, "d": DAY},
        )
    tts = RaisingTTS(on=3, message=f"{ERROR_MARKER} {email} {token}")
    runs = len(run_rows(engine))
    uncache()
    capsys.readouterr()
    try:
        with caplog.at_level(logging.DEBUG):
            assert await run_next(engine, config, tts=tts, deadline_s=900.0) == 1
        assert job_row(engine, listener) == ("failed", "error", DAY)
        assert 0 < tts.charged < whole[1]
        assert spend_of(engine, listener) == (7 + whole[0], 3 + tts.charged)
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT outcome, tokens, tts_characters FROM pipeline_runs "
                    "WHERE listener_id = :l"
                ),
                {"l": listener},
            ).all()
        assert len(run_rows(engine)) == runs + 1
        assert [tuple(r) for r in rows] == [("error", whole[0], tts.charged)]
        assert episode_rows(engine).get(listener, ("none",))[0] != "published"
    finally:  # the committed fixture's wipe does not know the users table
        with engine.begin() as tx:
            tx.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
    seen = capsys.readouterr()
    everything = seen.out + seen.err + caplog.text
    for secret in (ERROR_MARKER, token, email, "real.person"):
        assert secret not in everything, secret


async def test_an_error_at_the_publish_checkpoint_counts_the_whole_run(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await morning_with_stories(engine, config, monkeypatch)

    def uncache() -> None:
        shutil.rmtree(config.tts.audio_dir / "cache", ignore_errors=True)

    ref, _ = start_listener(engine, "ref")
    uncache()
    assert await run_next(engine, config) == 0
    whole = spend_of(engine, ref)
    listener, _ = start_listener(engine, "late")
    uncache()
    assert await run_next(engine, config, deadline_s=900.0, monotonic=failing_clock(3)) == 1
    assert job_row(engine, listener) == ("failed", "error", DAY)
    assert spend_of(engine, listener) == whole
    assert episode_rows(engine).get(listener, ("none",))[0] != "published"


async def test_a_raise_inside_the_real_accounting_helper_still_settles_the_job(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The helper itself runs and raises part way (its run-row step), not a stub of it."""
    await morning_with_stories(engine, config, monkeypatch)
    listener, token = start_listener(engine, "late")

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError(ERROR_MARKER)

    monkeypatch.setattr(jobs.runs, "RunRecord", broken)
    capsys.readouterr()
    with caplog.at_level(logging.DEBUG):
        assert await run_next(engine, config, deadline_s=900.0, monotonic=failing_clock(1)) == 1
    assert job_row(engine, listener) == ("failed", "error", DAY)
    seen = capsys.readouterr()
    everything = seen.out + seen.err + caplog.text
    assert ERROR_MARKER not in everything and token not in everything
    assert "job spend not recorded: OSError" in caplog.text


async def test_a_job_with_no_error_writes_no_error_row(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """EI-11: a job that does not fail is accounted exactly once, by the run itself."""
    await morning_with_stories(engine, config, monkeypatch)
    listener, _ = start_listener(engine, "late")
    assert await run_next(engine, config, deadline_s=900.0) == 0
    assert job_row(engine, listener)[0] == "published"
    with engine.connect() as conn:
        outcomes = (
            conn.execute(
                text("SELECT outcome FROM pipeline_runs WHERE listener_id = :l"), {"l": listener}
            )
            .scalars()
            .all()
        )
    assert len(outcomes) == 1 and outcomes[0] not in ("error", "timeout")
