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
from html import escape
from pathlib import Path

import anyio
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text

from earbrief import accounts, jobs, onboarding
from earbrief import run as run_command
from earbrief.listeners import create
from earbrief.run import RunLimits
from earbrief.tts import FakeTTSClient, Speech, SpeechRequest
from earbrief.web.app import WebConfig
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from jobs_support import (
    NOW,
    TOPIC,
    Hosts,
    at_et,
    job_row,
    jobs_of,
    marker,
    morning_with_stories,
    publish_row,
    run_next,
    set_marker,
    start_listener,
    web,
)
from test_accounts import T0, count
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_onboarding import feed_token_of, finish_flow, invite, listener_of, make
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import add_listeners, episode_rows, run_rows, start_morning
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_script import DAY

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent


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
    assert "in the next daily run" not in html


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


def test_with_the_setting_off_no_job_is_queued_and_the_page_says_the_next_daily_run(
    conn, tmp_path, mail, clock
) -> None:
    site = make(conn, tmp_path, mail, clock)
    invite(site)
    html = finish_flow(site)
    assert jobs_of(conn) == []
    assert (
        "You\u2019re set up. We\u2019ll make your first episode in the next daily run, "
        "which starts at 5am New York time."
    ) in html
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
    assert r.json() == {"state": state, "message": jobs.message(state, False)}
    page = site.client.get("/onboarding/subscribe")
    assert escape(jobs.message(state, False)).replace("&#x27;", "'") in page.text.replace(
        "&#x27;", "'"
    ).replace("&#39;", "'")
    assert ("Check again" in page.text) is (state in ("queued", "running"))


def test_the_progress_route_says_none_when_no_job_was_queued(conn, tmp_path, mail, clock) -> None:
    site = make(conn, tmp_path, mail, clock)
    invite(site)
    finish_flow(site)
    r = site.client.get("/onboarding/first-episode")
    assert r.json() == {
        "state": "none",
        "message": (
            "We\u2019ll make your first episode in the next daily run, "
            "which starts at 5am New York time."
        ),
    }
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
    assert r.json() == {"state": "none", "message": jobs.message("none", False)}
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
