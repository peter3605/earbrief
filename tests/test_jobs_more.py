"""EAR-59 (part 2, EAR-69b): the second half of ``tests/test_jobs.py``, moved unchanged.

The split keeps any one test file from filling a shard alone. Helpers both halves use are in
``tests/jobs_support.py``; ``tests/test_jobs.py`` says what the tests cover.
"""

from __future__ import annotations

import datetime as dt
import logging
import shutil
from collections.abc import Callable

import httpx
import pytest
from sqlalchemy import Connection, Engine, text

from earbrief import accounts, feed_tokens, jobs
from earbrief import run as run_command
from earbrief.guards import AlertConfig, check_published
from earbrief.listeners import create
from earbrief.tts import FakeTTSClient, Speech, SpeechRequest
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
from test_accounts import T0
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_onboarding import finish_flow, invite, listener_of, make
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_run_concurrency import episode_rows, run_rows, start_morning
from test_script import DAY
from test_web_layout import test_page_structure as check_structure

pytestmark = pytest.mark.anyio
ALERTS = AlertConfig(topic="t", server="https://ntfy.invalid")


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
