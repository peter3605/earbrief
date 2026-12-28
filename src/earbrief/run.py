"""The daily run: ``python -m earbrief.run --date YYYY-MM-DD``.

Every stage in order, from wherever the day's last run stopped (see
:mod:`earbrief.worker.pipeline`). Running it twice for one date leaves one
episode and one audio file, byte for byte the same. The ``worker`` console
script is this command.

Needs ``LLM_PROVIDER`` and ``TTS_PROVIDER`` (``fake`` for both runs offline,
though ingest still fetches the real feeds), a database and ffmpeg.

``--dry-run`` checks all of that (the database by connecting to it) and exits
without running a stage; the container image uses it as its smoke test.

Exit status: 0 when the episode is published (now or by an earlier run), 1 when
a stage failed (what finished before it is kept for the next run), 2 when the
run is not configured.

The last line a run prints is its outcome, ``status=published`` or
``status=failed stage=<stage>``, so the box's journal can be checked with one
``journalctl -u earbrief-run | tail -1`` (see :func:`outcome`).

**Order and limits** (EAR-56, ``docs/specs/run-concurrency.md``). The primary
listener's run goes first and alone. Listeners then run one at a time until the
day's stories are built, and after that at most ``LISTENER_CONCURRENCY`` at once,
each on its own connection. ``GLOBAL_DAILY_SPEND_CENTS`` stops new listener
episodes (never the primary's) once the day has spent that much, with one alert
per date. After the primary, listeners go longest wait first
(:func:`earbrief.listeners.build_order`, EAR-B39, decision 0028). Both settings unset
is one listener at a time with no global cap.

**Every listener** (EAR-B11) gets their episode from the one run. The day's
stories (ingest, normalize, cluster) are built once, by the first listener whose
run reaches them; each listener's run then picks, writes, voices and publishes
their own. One listener's failure does not stop the next, an unexpected crash
included (EAR-B38, decision 0027): it is recorded as ``error`` with what it
spent, and only an unreachable database ends the run. The exit status is 1 if any
listener's episode failed, and the outcome line names the first failure in id
order (with ``listener=<name>`` when it is not the primary listener's).

**First-episode jobs** (EAR-59, ``docs/specs/first-episode-jobs.md``). The run holds the
episode-build lock from :mod:`earbrief.jobs` for its whole length (waiting up to 20 minutes for
a job, then running anyway with an alert) and records when it started, built the stories and
finished in ``morning_runs``, which the job runner reads.

**Delivery by time zone** (EAR-B32b, ``docs/specs/time-zone-delivery.md``). With
``DELIVERY_BY_TIME_ZONE`` on, ``worker`` and ``worker --tick`` run :func:`_tick_main`: the
listeners whose local time is in ``[05:00, 06:00)`` are built, each with its own local date, the
primary first. ``worker --date`` is still today's run for that date. With the flag off nothing
here runs and ``--tick`` does nothing.

Every run that reaches the database, published or failed, also leaves one
``pipeline_runs`` row per listener with its per-stage timings, usage and cost
(:mod:`earbrief.runs`), which ``/admin/metrics`` charts.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import logging
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import anyio
import httpx
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from earbrief import (
    audio_deletions,
    delivery,
    jobs,
    llm,
    normalize,
    profile,
    runs,
    script,
    sessionize,
    tts,
)
from earbrief.db import database_url, display_database_url
from earbrief.guards import (
    GLOBAL_CAP_STAGE,
    SPEND_CAP_STAGE,
    SpendConfig,
    alert_best_effort,
    global_cap_reached,
    global_spent_cents,
    set_spend,
    spend_so_far,
)
from earbrief.ingest import new_client
from earbrief.listeners import PRIMARY, Listener, all_listeners, build_order
from earbrief.sources import SourceConfigError, SourceSpec, load_sources
from earbrief.topics import Topic, load_best_effort
from earbrief.worker.pipeline import (
    PipelineConfig,
    PipelineError,
    PipelineResult,
    episode_status,
    run_pipeline,
)

log = logging.getLogger(__name__)

#: The failed stages that push an alert, and the alert's title. A failed script
#: covers every model provider being down after retries and fallback.
ALERT_TITLES = {
    SPEND_CAP_STAGE: "earbrief: spend cap reached",
    "script": "earbrief: no script, nothing published",
}

#: How long the run's sessionize step may wait on a lock, then on any one
#: statement, before it gives up for the day (Postgres interval syntax).
#: The same limits for the audio cleanup's queries (EAR-65).
AUDIO_CLEANUP_LOCK_TIMEOUT = "5s"
AUDIO_CLEANUP_STATEMENT_TIMEOUT = "60s"
SESSIONIZE_LOCK_TIMEOUT = "5s"
SESSIONIZE_STATEMENT_TIMEOUT = "60s"
#: The same limits for the run's profile update.
PROFILE_LOCK_TIMEOUT = "5s"
PROFILE_STATEMENT_TIMEOUT = "60s"
#: How long writing the run's ``pipeline_runs`` row may wait on a lock.
RUN_ROW_LOCK_TIMEOUT = "5s"
#: The same for a crashed run's ``daily_spend`` row.
CRASH_SPEND_LOCK_TIMEOUT = "5s"
#: The build order is a convenience: it gives up rather than hold the morning (EAR-B39).
ORDER_LOCK_TIMEOUT = "5s"
ORDER_STATEMENT_TIMEOUT = "30s"
#: ``pipeline_runs.outcome``, and the failed stage, of a listener's run that crashed (EAR-B38).
CRASH_STAGE = "error"

#: Where ``LISTENER_CONCURRENCY`` may go. 1 is the sequential run of before.
MAX_LISTENER_CONCURRENCY = 8
GLOBAL_CAP_ALERT_TITLE = "earbrief: global spend cap reached"

#: The offline responders of every stage that calls the model.
RESPONDERS = {**normalize.RESPONDERS, **script.RESPONDERS}


@dataclass(frozen=True)
class RunLimits:
    """The morning run's two limits, read once (EAR-56)."""

    #: How many listener episodes after the primary's run at once.
    concurrency: int = 1
    #: Cents the episode date may spend across all listeners; None: no global cap.
    global_cap_cents: int | None = None

    @classmethod
    def from_env(cls) -> RunLimits:
        concurrency = 1
        raw = os.environ.get("LISTENER_CONCURRENCY", "")
        if raw.strip():
            try:
                value = int(raw)
            except ValueError:
                value = 0
            if 1 <= value <= MAX_LISTENER_CONCURRENCY:
                concurrency = value
            else:
                log.warning(
                    "LISTENER_CONCURRENCY=%r is not an integer from 1 to %d; using 1",
                    raw,
                    MAX_LISTENER_CONCURRENCY,
                )
        cap: int | None = None
        raw = os.environ.get("GLOBAL_DAILY_SPEND_CENTS", "")
        if raw.strip():
            try:
                value = int(raw)
            except ValueError:
                value = 0
            if value >= 1:
                cap = value
            else:
                log.warning(
                    "GLOBAL_DAILY_SPEND_CENTS=%r is not a positive integer; no global cap", raw
                )
        return cls(concurrency=concurrency, global_cap_cents=cap)


def summary(result: PipelineResult, tokens: llm.TokenBudget, chars: tts.CharacterBudget) -> str:
    if result.already_published:
        return f"{result.episode_date}: already published, nothing to do"
    lines = [
        f"{result.episode_date}: started from {result.started_from or 'no episode'}, "
        f"ran {', '.join(result.stages_run) or 'nothing'}"
    ]
    if result.ingest is not None:
        lines.append(
            f"ingest: {result.ingest.items_inserted} new items "
            f"from {len(result.ingest.outcomes)} sources"
        )
    if result.normalize is not None:
        lines.append(
            f"normalize: {result.normalize.written} items "
            f"({result.normalize.cache_hits} from cache)"
        )
    if result.cluster is not None:
        lines.append(
            f"cluster: {result.cluster.stories_created} new stories, "
            f"{result.cluster.items_joined} items joined existing ones"
        )
    if result.local is not None:
        sources = ", ".join(f"{name} {state}" for name, state in result.local.sources.items())
        lines.append(
            f"local: {'omitted' if result.local.omitted else 'traffic and weather'} ({sources})"
        )
    if result.script is not None:
        lines.append(
            f"script: episode {result.script.episode_id}, "
            f"{result.script.picked} stories, {result.script.segments_written} segments"
        )
    if result.tts is not None:
        lines.append(
            f"tts: {result.tts.segments} segments, {result.tts.synthesized} synthesized, "
            f"{result.tts.cache_hits} from cache"
        )
    if result.publish is not None and result.publish.path is not None:
        lines.append(
            f"publish: {result.publish.duration_ms / 1000:.1f}s, "
            f"{result.publish.lufs:.1f} LUFS, {result.publish.path}"
        )
    lines.append(f"spent {tokens.used} tokens, {chars.used} TTS characters")
    return "\n".join(lines)


def outcome(failed_stage: str | None, listener: str | None = None) -> str:
    """The run's last line: what the morning check on the box reads.

    ``listener`` names whose episode failed, when it is not the primary listener's.
    """
    if failed_stage is None:
        return "status=published"
    line = f"status=failed stage={failed_stage}"
    return f"{line} listener={listener}" if listener else line


@dataclass(frozen=True)
class Preflight:
    """Everything a run needs before its first stage, already built."""

    llm_client: llm.LLMClient
    tts_client: tts.TTSClient
    sources: list[SourceSpec]
    # None: no catalog, or one that did not load (logged); the run does not need it.
    topics: list[Topic] | None = None


def preflight() -> Preflight | str:
    """Build the clients, find ffmpeg and load the allowlist, or say what is missing.

    A real run and ``--dry-run`` both start here, so the dry run cannot pass on a
    configuration the real run would refuse.
    """
    try:
        llm_client = llm.client_from_env(RESPONDERS)
        tts_client = tts.client_from_env()
    except (llm.ProviderNotConfiguredError, tts.ProviderNotConfiguredError) as exc:
        return str(exc)
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            return f"{tool} is not on the PATH; the run needs it"
    try:
        sources = load_sources()
    except SourceConfigError as exc:
        return str(exc)
    return Preflight(
        llm_client=llm_client,
        tts_client=tts_client,
        sources=sources,
        topics=load_best_effort(sources=sources),
    )


def dry_run() -> int:
    """Check the run is configured and the database answers, then stop.

    Runs no stage: nothing is fetched, nothing is written and nothing is spent.
    Exit status as for a real run: 2 when not configured, 1 when the database
    cannot be reached, 0 when a real run could start.
    """
    ready = preflight()
    if isinstance(ready, str):
        print(ready, file=sys.stderr)
        return 2
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(
        f"dry run: {len(ready.sources)} sources, "
        f"LLM {type(ready.llm_client).__name__}, TTS {type(ready.tts_client).__name__}, "
        "ffmpeg and ffprobe found, database reachable; no stage run"
    )
    return 0


def sessionize_best_effort(engine: Engine) -> None:
    """Turn the audio requests logged since the last run into fetch events.

    It rides on the daily run so the box needs no extra timer. It is about
    earlier episodes, not today's, so a failure here is logged and the run goes
    on: a missing fetch row must never cost a morning's episode. For the same
    reason it never waits long: anything holding a lock on ``listen_events``
    would otherwise hold the whole run behind it.
    """
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{SESSIONIZE_LOCK_TIMEOUT}'"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{SESSIONIZE_STATEMENT_TIMEOUT}'"))
            sessionize.sessionize(conn)
    except SQLAlchemyError as exc:
        log.warning("sessionize skipped: %s", exc)


def profile_update_best_effort(engine: Engine) -> None:
    """Learn from the thumbs given since the last run, before today's ranking reads the profile.

    The nightly profile update (section 9) rides on the daily run like
    sessionize, so the box needs no extra timer. A failure is logged and the run
    goes on with yesterday's profile: a stale profile still makes an episode.
    """
    try:
        with engine.connect() as conn:
            listeners = all_listeners(conn)
    except Exception as exc:  # no profile failure is worth the morning's episode
        log.warning("profile update skipped: %s", exc)
        return
    # One transaction each: one listener's failure keeps nobody else's profile stale.
    for listener in listeners:
        try:
            with engine.begin() as conn:
                conn.execute(text(f"SET LOCAL lock_timeout = '{PROFILE_LOCK_TIMEOUT}'"))
                conn.execute(text(f"SET LOCAL statement_timeout = '{PROFILE_STATEMENT_TIMEOUT}'"))
                profile.update(conn, listener_id=listener.id)
        except Exception as exc:  # no profile failure is worth the morning's episode
            log.warning("profile update skipped for %s: %s", listener.name, exc)


def audio_cleanup_best_effort(
    engine: Engine, audio_dir: Path, day: dt.date, *, now: dt.datetime | None = None
) -> None:
    """Remove audio no feed or resume needs, once every listener's episode is published.

    Off unless ``AUDIO_CLEANUP`` is set. It runs last so it can never delay an
    episode, and a failure is one logged line: the run's exit code is unchanged
    (EAR-65, EI-11). The episodes' audio and the voice cache (EAR-B40) are two
    transactions, so neither failing stops the other. ``now`` is what a cache
    file's age is measured from: the clock, not the run's ``day``.
    """
    try:
        # Imported here: it pulls in the web app for the feed's query, and an
        # import error must be as harmless as any other failure of this step.
        from earbrief import audio_cleanup

        if not audio_cleanup.enabled():
            return
    except Exception as exc:  # no cleanup failure is worth the run's exit status
        log.warning("audio cleanup skipped: %s", exc)
        return

    @contextmanager
    def step() -> Iterator[Connection]:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{AUDIO_CLEANUP_LOCK_TIMEOUT}'"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{AUDIO_CLEANUP_STATEMENT_TIMEOUT}'"))
            yield conn

    removed = audio_cleanup.Removed()
    try:
        with step() as conn:
            removed += audio_cleanup.cleanup(conn, audio_dir, day)
    except Exception as exc:  # no cleanup failure is worth the run's exit status
        log.warning("audio cleanup skipped: %s", exc)
    try:
        with step() as conn:
            removed += audio_cleanup.cleanup_cache(conn, audio_dir, now or dt.datetime.now(dt.UTC))
    except Exception as exc:  # the type only: the message could quote a script (EI-8)
        log.warning("voice cache cleanup skipped: %s", type(exc).__name__)
    audio_cleanup.log_summary(removed)


def audio_deletions_best_effort(engine: Engine, audio_dir: Path) -> None:
    """Remove the audio of deleted accounts, whether or not ``AUDIO_CLEANUP`` is set (EAR-60b).

    Its own step so the files go at least daily without the jobs timer. An empty queue does
    nothing; a failure is one logged line and the run's exit status is unchanged (EI-11).
    """
    try:
        audio_deletions.drain(engine, audio_dir)
    except Exception as exc:  # drain never raises; this is the same guard audio cleanup has
        log.warning("audio deletion skipped: %s", exc)


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def write_run_best_effort(engine: Engine, run: runs.RunRecord) -> None:
    """Store the run's ``pipeline_runs`` row, in a transaction of its own.

    A run whose row cannot be written has still done its work: the failure is
    logged, and the exit status stays the run's. Like sessionize, it never
    waits long on a lock: the run is over, and nothing should hold it open.
    """
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{RUN_ROW_LOCK_TIMEOUT}'"))
            runs.write(conn, run)
    except Exception as exc:  # no bookkeeping failure is worth the run's exit status
        # The type only: a crashed run's row comes through here too (EI-8).
        log.warning("pipeline_runs row not written: %s", type(exc).__name__)


async def _main(episode_date: dt.date) -> int:
    ready = preflight()
    if isinstance(ready, str):
        print(ready, file=sys.stderr)
        return 2

    config = PipelineConfig.from_env()
    engine = create_engine(database_url(), poolclass=NullPool)
    # A first-episode job may be building: wait for it (up to 20 minutes), then run anyway with
    # an alert. The primary's episode matters more than an overlap (EAR-59, EI-11).
    lock = jobs.acquire_waiting(engine)
    try:
        if lock is None:
            await _alert_no_lock()
        jobs.mark_started(engine, episode_date)
        try:
            return await _run_morning(engine, ready, config, episode_date)
        finally:
            jobs.mark_finished(engine, episode_date)
    finally:
        jobs.release(lock)
        engine.dispose()


async def _tick_main(
    now: dt.datetime,
    config_delivery: delivery.DeliveryConfig,
    *,
    window_slack: dt.timedelta = dt.timedelta(0),
) -> int:
    """One delivery tick at ``now`` (spec Part B, steps 1-6). Exit status as for a run.

    Nobody due: nothing is recorded and nothing but the database is touched. Otherwise the
    listeners due are built primary first, each for its own local date. Only a tick that includes
    the primary writes ``morning_runs`` (see :func:`_note_tick_stories`). The stories end at
    ``now + window_slack``: the command passes :data:`delivery.WINDOW_SLACK`, because items
    without a publication time are dated by when this run fetches them.
    """
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        try:
            with engine.connect() as conn:
                due = delivery.due_listeners(conn, now)
                fresh = delivery.shared_is_fresh(conn, now, config_delivery.shared_refresh)
                conn.commit()
        except OperationalError as exc:
            print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
            print(outcome("database"), file=sys.stderr)
            return 1
        if not due:
            log.info("tick %s: no listener is due", now.isoformat(timespec="minutes"))
            return 0
        ready = preflight()
        if isinstance(ready, str):
            print(ready, file=sys.stderr)
            return 2
        begun = dt.datetime.now(dt.UTC)
        config = PipelineConfig.from_env()
        lock = jobs.acquire_waiting(engine)
        try:
            if lock is None:
                await _alert_no_lock()
            # Whoever held the lock may have built these listeners while this tick waited
            # (an overlapping tick or run): work out again who is due and whether the shared
            # stages are fresh, and build only what is still undone.
            due, fresh = _due_after_wait(engine, now, config_delivery, begun, due, fresh)
            if not due:
                log.info(
                    "tick %s: nobody is still due after the lock",
                    now.isoformat(timespec="minutes"),
                )
                return 0
            primary = delivery.includes_primary(due)
            plan = _TickPlan(
                due=due,
                now=now,
                window_end=now + window_slack,
                reuse_shared=primary is None and fresh,
            )
            log.info(
                "tick %s: building listeners %s",
                now.isoformat(timespec="minutes"),
                ", ".join(str(d.listener.id) for d in due),
            )
            if primary is not None:
                jobs.mark_started(engine, primary.episode_date)
            try:
                return await _run_morning(
                    engine, ready, config, min(plan.dates.values()), plan=plan
                )
            finally:
                if primary is not None:
                    jobs.mark_finished(engine, primary.episode_date)
        finally:
            jobs.release(lock)
    finally:
        engine.dispose()


def _due_after_wait(
    engine: Engine,
    now: dt.datetime,
    config_delivery: delivery.DeliveryConfig,
    begun: dt.datetime,
    due: list[delivery.Due],
    fresh: bool,
) -> tuple[list[delivery.Due], bool]:
    """Who is due, and whether the shared stages are fresh, once the build lock is held.

    A listener another run attempted while this tick waited (a pipeline run finished since
    ``begun``) is left out, failed or not: each listener gets one attempt per tick window (spec
    Part B). A database error here keeps the earlier answer: the morning's episode never waits on
    this check (EI-11).
    """
    try:
        with engine.connect() as conn:
            again = delivery.due_listeners(conn, now)
            fresh = delivery.shared_is_fresh(conn, now, config_delivery.shared_refresh)
            tried = {
                (row[0], row[1])
                for row in conn.execute(
                    text(
                        "SELECT listener_id, episode_date FROM pipeline_runs"
                        " WHERE finished_at >= :t"
                    ),
                    {"t": begun},
                )
            }
            conn.commit()
    except SQLAlchemyError as exc:
        log.warning("tick: due not rechecked after the lock: %s", type(exc).__name__)
        return due, fresh
    return [d for d in again if (d.listener.id, d.episode_date) not in tried], fresh


async def _alert_no_lock() -> None:
    try:
        async with new_client() as http:
            await alert_best_effort(
                http,
                "The morning run could not take the episode-build lock (a first-episode job "
                "may still be building); it ran without it.",
                title=jobs.LOCK_ALERT_TITLE,
            )
    except Exception as exc:  # no alert failure is worth the morning's episode
        log.error("lock alert not sent: %s", type(exc).__name__)


@dataclass(frozen=True)
class _TickPlan:
    """What a delivery tick adds to the morning run: who, on which dates, to which cutoff."""

    due: list[delivery.Due]
    #: The tick's instant, which the shared stages are recorded at.
    now: dt.datetime
    #: Where the stories a listener may use end.
    window_end: dt.datetime
    #: The shared stages are fresh enough that no run repeats them.
    reuse_shared: bool

    @property
    def dates(self) -> dict[int, dt.date]:
        return {d.listener.id: d.episode_date for d in self.due}


async def _run_morning(
    engine: Engine,
    ready: Preflight,
    config: PipelineConfig,
    episode_date: dt.date,
    plan: _TickPlan | None = None,
) -> int:
    before_ms: dict[str, int] = {}
    clock = time.monotonic()
    sessionize_best_effort(engine)
    before_ms["sessionize"] = _elapsed_ms(clock)
    clock = time.monotonic()
    profile_update_best_effort(engine)
    before_ms["profile"] = _elapsed_ms(clock)

    limits = RunLimits.from_env()
    #: Each listener's failed stage (None: has an episode), by listener id.
    stages: dict[int, str | None] = {}
    try:
        with engine.connect() as conn:
            listeners = [d.listener for d in plan.due] if plan else all_listeners(conn)
            conn.commit()
            async with new_client() as http:
                flow = _Morning(
                    engine, http, ready, config, limits, episode_date, len(listeners) > 1, plan
                )
                flow.before_ms = before_ms
                pending = list(listeners)
                ordered = False
                # Each listener's run builds the day's stories until one has: a run
                # that resumes past them, or finds its episode published, skips them.
                shared_done = plan.reuse_shared if plan else False
                built_marked = False
                # The primary first and alone; then one at a time while the shared
                # stages are not built (concurrent runs would race on them).
                while pending and not (shared_done and limits.concurrency > 1):
                    # Ordered only once the primary is done, so ordering can never
                    # cost their episode (EI-11).
                    if not ordered and pending[0].id != PRIMARY:
                        pending, ordered = flow.in_build_order(conn, pending), True
                    listener = pending.pop(0)
                    result, stage = await flow.run_one(conn, listener, shared=not shared_done)
                    stages[listener.id] = stage
                    if plan is not None:
                        _note_tick_stories(engine, plan, listener, result)
                    elif not built_marked and _built_stories(result):
                        built_marked = True
                        jobs.mark_stories_built(engine, episode_date)
                    if limits.concurrency > 1:
                        shared_done = shared_done or _built_stories(result)
                    else:
                        # As before: only a run that ran the cluster stage built them.
                        shared_done = shared_done or "cluster" in result.stages_run
                if pending:
                    if not ordered:
                        pending = flow.in_build_order(conn, pending)
                    await flow.run_concurrently(pending, stages)
                await flow.alert_global_cap()
        audio_cleanup_best_effort(engine, config.publish.audio_dir, episode_date)
        audio_deletions_best_effort(engine, config.publish.audio_dir)
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        print(outcome("database"), file=sys.stderr)
        return 1
    # The first failure in listener order, not in finishing order: its stage, and the
    # listener's name unless primary.
    for listener in listeners:
        stage = stages.get(listener.id)
        if stage is not None:
            print(
                outcome(stage, None if listener.id == PRIMARY else listener.name), file=sys.stderr
            )
            return 1
    print(outcome(None))
    return 0


def _note_tick_stories(
    engine: Engine, plan: _TickPlan, listener: Listener, result: PipelineResult
) -> None:
    """Record what a tick's run built, in the right place.

    ``morning_runs`` is the primary's alone: the jobs' quiet window reads it for the ET date, so
    another zone's tick must never write it. When the shared stages ran, ``shared_stage_runs``
    says so, for ``SHARED_REFRESH_MINUTES``.
    """
    day = plan.dates[listener.id]
    if "cluster" in result.stages_run:
        delivery.record_shared_run(engine, finished_at=plan.now, episode_date=day)
    if listener.id == PRIMARY and _built_stories(result):
        jobs.mark_stories_built(engine, day)


def _built_stories(result: PipelineResult) -> bool:
    """Whether the day's shared stages exist after this run (so the next need not run them)."""
    return "cluster" in result.stages_run or result.started_from in (
        "scripted",
        "rendered",
        "published",
    )


class _Morning:
    """What the listeners' runs of one morning share: the clients, the limits, the skips."""

    def __init__(
        self,
        engine: Engine,
        http: httpx.AsyncClient,
        ready: Preflight,
        config: PipelineConfig,
        limits: RunLimits,
        episode_date: dt.date,
        labelled: bool,
        plan: _TickPlan | None = None,
    ) -> None:
        self.engine = engine
        self.http = http
        self.ready = ready
        self.config = config
        self.limits = limits
        self.episode_date = episode_date
        self.labelled = labelled
        self.plan = plan
        #: Only the first run's row carries the steps run before the pipeline.
        self.before_ms: dict[str, int] = {}
        self.skipped: list[Listener] = []

    def date_of(self, listener: Listener) -> dt.date:
        """The episode date of this listener's run: their own local date in a tick."""
        return self.plan.dates[listener.id] if self.plan else self.episode_date

    def in_build_order(self, conn: Connection, listeners: list[Listener]) -> list[Listener]:
        """``listeners`` (in id order, without the primary) by who has waited longest.

        Best effort: an ordering that fails, a lost connection included, leaves id order (EI-11).
        Only an unreachable database ends the run.
        """
        try:
            conn.execute(text(f"SET LOCAL lock_timeout = '{ORDER_LOCK_TIMEOUT}'"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{ORDER_STATEMENT_TIMEOUT}'"))
            found = build_order(conn, [(who, self.date_of(who)) for who in listeners])
            conn.commit()
            return found
        except Exception as exc:  # no ordering failure is worth an episode
            log.warning("build order not used, building in id order: %s", type(exc).__name__)
            _require_database(conn)
            return listeners

    def _capped(self, conn: Connection, listener: Listener) -> bool:
        """Whether the global cap keeps this listener's run from starting.

        Never for the primary listener, and never for a listener already published (their
        run does nothing). A cap check that fails is logged and ignored: a broken cap must
        never cost an episode.
        """
        if self.limits.global_cap_cents is None or listener.id == PRIMARY:
            return False
        try:
            day = self.date_of(listener)
            if episode_status(conn, day, listener_id=listener.id) == "published":
                return False
            reached = global_cap_reached(
                conn,
                episode_date=day,
                config=self.config.spend,
                cap_cents=self.limits.global_cap_cents,
            )
            conn.commit()
            return reached
        except Exception as exc:  # a broken cap costs no episode
            log.error("global spend cap check failed; running without it: %s", exc)
            with contextlib.suppress(Exception):  # the run goes on either way
                conn.rollback()
            return False

    async def run_one(
        self, conn: Connection, listener: Listener, *, shared: bool
    ) -> tuple[PipelineResult, str | None]:
        """One listener's run, with a crash contained to them (EAR-B38, decision 0027).

        Raises :class:`OperationalError` only when the database is unreachable.
        """
        before_ms, self.before_ms = self.before_ms, {}
        if self._capped(conn, listener):
            return self._skip(listener, before_ms)
        day = self.date_of(listener)
        # Made here so that a crash leaves them behind for the row and the spend.
        started_at = dt.datetime.now(dt.UTC)
        tokens = llm.TokenBudget.from_env()
        chars = tts.CharacterBudget.from_env()
        result = PipelineResult(episode_date=day, listener_id=listener.id)
        earlier: tuple[int, int] | None = None
        try:
            earlier = spend_so_far(conn, listener_id=listener.id, episode_date=day)
            return await _run_listener(
                conn,
                self.engine,
                self.http,
                self.ready,
                self.config,
                listener=listener,
                episode_date=day,
                shared=shared,
                labelled=self.labelled,
                before_ms=before_ms,
                window_end=self.plan.window_end if self.plan else None,
                started_at=started_at,
                tokens=tokens,
                chars=chars,
                result=result,
            )
        except Exception as exc:  # no one listener's crash costs another their episode
            _require_database(conn)
            if earlier is not None:  # unread: the run stopped before it could spend
                self._record_crash_spend(
                    result,
                    tokens=earlier[0] + tokens.used,
                    characters=earlier[1] + chars.used,
                )
            try:
                write_run_best_effort(
                    self.engine,
                    runs.record(
                        result,
                        failed_stage=CRASH_STAGE,
                        started_at=started_at,
                        finished_at=dt.datetime.now(dt.UTC),
                        tokens=tokens.used,
                        characters=chars.used,
                        spend=self.config.spend,
                        before_ms=before_ms,
                    ),
                )
            except Exception as acc:  # the run goes on without the row
                log.warning("pipeline_runs row not written: %s", type(acc).__name__)
            # The type only: a message or traceback can carry script text or a URL (EI-8).
            log.error("listener %d failed: %s", listener.id, type(exc).__name__)
            return result, CRASH_STAGE

    def _record_crash_spend(self, result: PipelineResult, *, tokens: int, characters: int) -> None:
        """The rolled-back stage was paid for too, and both caps read ``daily_spend`` (EI-9)."""
        try:
            with self.engine.begin() as other:
                other.execute(text(f"SET LOCAL lock_timeout = '{CRASH_SPEND_LOCK_TIMEOUT}'"))
                set_spend(
                    other,
                    listener_id=result.listener_id,
                    episode_date=result.episode_date,
                    tokens=tokens,
                    characters=characters,
                    never_lower=True,
                )
        except Exception as exc:  # the run goes on either way
            log.warning(
                "listener %d spend not recorded: %s", result.listener_id, type(exc).__name__
            )

    def _skip(
        self, listener: Listener, before_ms: dict[str, int]
    ) -> tuple[PipelineResult, str | None]:
        now = dt.datetime.now(dt.UTC)
        result = PipelineResult(episode_date=self.date_of(listener), listener_id=listener.id)
        write_run_best_effort(
            self.engine,
            runs.record(
                result,
                failed_stage=GLOBAL_CAP_STAGE,
                started_at=now,
                finished_at=now,
                tokens=0,
                characters=0,
                spend=self.config.spend,
                before_ms=before_ms,
            ),
        )
        prefix = f"[{listener.name}] " if self.labelled else ""
        print(
            f"{prefix}{GLOBAL_CAP_STAGE}: the day's global spend cap is reached; "
            "no episode started",
            file=sys.stderr,
        )
        self.skipped.append(listener)
        return result, GLOBAL_CAP_STAGE

    async def run_concurrently(
        self, listeners: Sequence[Listener], stages: dict[int, str | None]
    ) -> None:
        """Run ``listeners`` (shared stages already built), each on its own connection.

        The limiter admits them in the order given.
        """
        limiter = anyio.CapacityLimiter(self.limits.concurrency)
        unreachable: list[OperationalError] = []

        async def one(listener: Listener) -> None:
            async with limiter:
                try:
                    with self._connect() as conn:
                        _, stage = await self.run_one(conn, listener, shared=False)
                except OperationalError as exc:
                    unreachable.append(exc)
                    return
                except Exception as exc:  # nothing may cancel the other listeners' runs
                    log.error("listener %d failed: %s", listener.id, type(exc).__name__)
                    stage = CRASH_STAGE
                stages[listener.id] = stage

        async with anyio.create_task_group() as tasks:
            for listener in listeners:
                tasks.start_soon(one, listener)
        if unreachable:
            raise unreachable[0]

    def _connect(self) -> Connection:
        """A connection for one concurrent run; a refused one is asked for once more.

        A second refusal means the database is unreachable (decision 0027).
        """
        try:
            return self.engine.connect()
        except OperationalError as exc:
            log.warning("connection refused, trying once more: %s", type(exc).__name__)
            return self.engine.connect()

    async def alert_global_cap(self) -> None:
        """One alert per episode date, kept in ``global_cap_alerts`` (best effort)."""
        if not self.skipped:
            return
        # One alert per date; in a tick the dates are the listeners' own local ones.
        days = [self.date_of(listener) for listener in self.skipped]
        for day in sorted(set(days)):
            await alert_global_cap_once(
                self.engine,
                self.http,
                episode_date=day,
                spend=self.config.spend,
                cap_cents=self.limits.global_cap_cents,
                skipped=days.count(day),
            )


async def alert_global_cap_once(
    engine: Engine,
    http: httpx.AsyncClient,
    *,
    episode_date: dt.date,
    spend: SpendConfig,
    cap_cents: int | None,
    skipped: int,
) -> None:
    """One alert per episode date, kept in ``global_cap_alerts`` (best effort).

    Shared by the morning run and the first-episode jobs, so a day that both skip still alerts once.
    """
    try:
        with engine.begin() as conn:
            sent = conn.execute(
                text("""
                    INSERT INTO global_cap_alerts (episode_date) VALUES (:date)
                    ON CONFLICT DO NOTHING RETURNING episode_date
                """),
                {"date": episode_date},
            ).first()
            spent = global_spent_cents(conn, episode_date=episode_date, config=spend)
        if sent is None:
            return
        await alert_best_effort(
            http,
            f"{episode_date}: the day has spent {spent:.1f} of {cap_cents} cents. "
            f"{skipped} listener(s) got no episode this run.",
            title=GLOBAL_CAP_ALERT_TITLE,
        )
    except Exception as exc:  # no alert failure is worth the run's exit status
        log.error("global spend cap alert not sent: %s", type(exc).__name__)


def _require_database(conn: Connection) -> None:
    """After a crash, roll back and check the database answers, reconnecting once.

    It answering means the crash was that listener's alone (a dropped connection included).
    Not answering raises :class:`OperationalError`, which ends the run (decision 0027).
    """

    def ping() -> None:
        conn.execute(text("SELECT 1"))
        conn.rollback()

    delivery.with_rollback(conn)
    try:
        ping()
        return
    except Exception as exc:
        log.warning("database check failed, reconnecting: %s", type(exc).__name__)
    with contextlib.suppress(Exception):  # the second ping says whether it worked
        conn.invalidate()
    delivery.with_rollback(conn)
    try:
        ping()
    except OperationalError:
        raise
    except Exception as exc:
        raise OperationalError("SELECT 1", None, exc) from None


async def _run_listener(
    conn: Connection,
    engine: Engine,
    http: httpx.AsyncClient,
    ready: Preflight,
    config: PipelineConfig,
    *,
    listener: Listener,
    episode_date: dt.date,
    shared: bool,
    labelled: bool,
    before_ms: dict[str, int],
    checkpoint: Callable[[], None] | None = None,
    tokens: llm.TokenBudget | None = None,
    chars: tts.CharacterBudget | None = None,
    window_end: dt.datetime | None = None,
    started_at: dt.datetime | None = None,
    result: PipelineResult | None = None,
) -> tuple[PipelineResult, str | None]:
    """One listener's run: their result, and the stage that failed (None: published).

    ``checkpoint`` is what commits after each stage; a first-episode job passes one that also
    enforces its deadline (EAR-59), and keeps the budgets so it can account for a run it stops.
    The morning run passes ``started_at``, the budgets and an empty ``result`` for the same
    reason: to account for a run that crashes (EAR-B38).
    """
    started_at = started_at or dt.datetime.now(dt.UTC)
    # Each listener's run has budgets of its own, as each has a spend cap of its own.
    tokens = tokens or llm.TokenBudget.from_env()
    chars = chars or tts.CharacterBudget.from_env()
    prefix = f"[{listener.name}] " if labelled else ""

    def run_row(result: PipelineResult, failed_stage: str | None) -> runs.RunRecord:
        return runs.record(
            result,
            failed_stage=failed_stage,
            started_at=started_at,
            finished_at=dt.datetime.now(dt.UTC),
            tokens=tokens.used,
            characters=chars.used,
            spend=config.spend,
            before_ms=before_ms,
        )

    try:
        result = await run_pipeline(
            conn,
            episode_date=episode_date,
            llm=ready.llm_client,
            tts_client=ready.tts_client,
            http=http,
            sources=ready.sources,
            config=config,
            tokens=tokens,
            characters=chars,
            checkpoint=checkpoint or conn.commit,
            listener_id=listener.id,
            shared=shared,
            topics=ready.topics,
            window_end=window_end,
            result=result,
        )
    except PipelineError as exc:
        conn.rollback()
        write_run_best_effort(engine, run_row(exc.result, exc.stage))
        print(f"{prefix}{exc}\n{summary(exc.result, tokens, chars)}", file=sys.stderr)
        if exc.stage in ALERT_TITLES:
            who = f" ({listener.name})" if labelled else ""
            await alert_best_effort(http, f"{exc}{who}", title=ALERT_TITLES[exc.stage])
        return exc.result, exc.stage
    write_run_best_effort(engine, run_row(result, None))
    print(prefix + summary(result, tokens, chars))
    return result, None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.run",
        description="Run the whole pipeline for one episode date, resuming where it stopped.",
    )
    parser.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        default=None,
        help="episode date, YYYY-MM-DD (default: today, UTC). Always today's run for that date, "
        "whether or not delivery by time zone is on",
    )
    parser.add_argument(
        "--tick",
        action="store_true",
        help="the hourly delivery tick (needs DELIVERY_BY_TIME_ZONE; otherwise does nothing)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check providers, ffmpeg, the allowlist and the database, then exit without "
        "running a stage",
    )
    args = parser.parse_args(argv)
    if args.tick and args.date is not None:
        parser.error("--tick and --date cannot be used together")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.dry_run:
        return dry_run()
    settings = delivery.DeliveryConfig.from_env()
    if args.tick and not settings.enabled:
        log.info("delivery by time zone is off")
        return 0
    if settings.enabled and args.date is None:
        return anyio.run(
            partial(
                _tick_main,
                dt.datetime.now(dt.UTC),
                settings,
                window_slack=delivery.WINDOW_SLACK,
            )
        )
    return anyio.run(_main, args.date or dt.datetime.now(dt.UTC).date())


if __name__ == "__main__":
    sys.exit(main())
