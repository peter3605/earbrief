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

**Every listener** (EAR-B11) gets their episode from the one run, primary
first. The day's stories (ingest, normalize, cluster) are built once, by the
first listener whose run reaches them; each listener's run then picks,
writes, voices and publishes their own. One listener's failure does not stop
the next. The exit status is 1 if any listener's episode failed, and the
outcome line names the first failure (with ``listener=<name>`` when it is not
the primary listener's).

Every run that reaches the database, published or failed, also leaves one
``pipeline_runs`` row per listener with its per-stage timings, usage and cost
(:mod:`earbrief.runs`), which ``/admin/metrics`` charts.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import shutil
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import anyio
import httpx
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from earbrief import llm, normalize, profile, runs, script, sessionize, tts
from earbrief.db import database_url, display_database_url
from earbrief.guards import SPEND_CAP_STAGE, alert_best_effort
from earbrief.ingest import new_client
from earbrief.listeners import PRIMARY, Listener, all_listeners
from earbrief.sources import SourceConfigError, SourceSpec, load_sources
from earbrief.topics import Topic, load_best_effort
from earbrief.worker.pipeline import (
    PipelineConfig,
    PipelineError,
    PipelineResult,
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

#: The offline responders of every stage that calls the model.
RESPONDERS = {**normalize.RESPONDERS, **script.RESPONDERS}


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


def audio_cleanup_best_effort(engine: Engine, audio_dir: Path, day: dt.date) -> None:
    """Remove audio no feed or resume needs, once every listener's episode is published.

    Off unless ``AUDIO_CLEANUP`` is set. It runs last so it can never delay an
    episode, and a failure is one logged line: the run's exit code is unchanged
    (EAR-65, EI-11).
    """
    try:
        # Imported here: it pulls in the web app for the feed's query, and an
        # import error must be as harmless as any other failure of this step.
        from earbrief import audio_cleanup

        if not audio_cleanup.enabled():
            return
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{AUDIO_CLEANUP_LOCK_TIMEOUT}'"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{AUDIO_CLEANUP_STATEMENT_TIMEOUT}'"))
            audio_cleanup.log_summary(audio_cleanup.cleanup(conn, audio_dir, day))
    except Exception as exc:  # no cleanup failure is worth the run's exit status
        log.warning("audio cleanup skipped: %s", exc)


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
        log.warning("pipeline_runs row not written: %s", exc)


async def _main(episode_date: dt.date) -> int:
    ready = preflight()
    if isinstance(ready, str):
        print(ready, file=sys.stderr)
        return 2

    config = PipelineConfig.from_env()
    engine = create_engine(database_url(), poolclass=NullPool)
    before_ms: dict[str, int] = {}
    clock = time.monotonic()
    sessionize_best_effort(engine)
    before_ms["sessionize"] = _elapsed_ms(clock)
    clock = time.monotonic()
    profile_update_best_effort(engine)
    before_ms["profile"] = _elapsed_ms(clock)

    #: The first failure: its stage, and the listener's name unless primary.
    failed: tuple[str, str | None] | None = None
    try:
        with engine.connect() as conn:
            listeners = all_listeners(conn)
            conn.commit()
            # Each listener's run builds the day's stories until one has: a run
            # that resumes past them, or finds its episode published, skips them.
            shared_done = False
            async with new_client() as http:
                for listener in listeners:
                    result, stage = await _run_listener(
                        conn,
                        engine,
                        http,
                        ready,
                        config,
                        listener=listener,
                        episode_date=episode_date,
                        shared=not shared_done,
                        labelled=len(listeners) > 1,
                        before_ms=before_ms,
                    )
                    # Only the first listener's row carries the steps run before the pipeline.
                    before_ms = {}
                    shared_done = shared_done or "cluster" in result.stages_run
                    if stage is not None and failed is None:
                        failed = (stage, None if listener.id == PRIMARY else listener.name)
        audio_cleanup_best_effort(engine, config.publish.audio_dir, episode_date)
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        print(outcome("database"), file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    if failed is not None:
        print(outcome(*failed), file=sys.stderr)
        return 1
    print(outcome(None))
    return 0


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
) -> tuple[PipelineResult, str | None]:
    """One listener's run: their result, and the stage that failed (None: published)."""
    started_at = dt.datetime.now(dt.UTC)
    # Each listener's run has budgets of its own, as each has a spend cap of its own.
    tokens = llm.TokenBudget.from_env()
    chars = tts.CharacterBudget.from_env()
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
            checkpoint=conn.commit,
            listener_id=listener.id,
            shared=shared,
            topics=ready.topics,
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
        default=dt.datetime.now(dt.UTC).date(),
        help="episode date, YYYY-MM-DD (default: today, UTC)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check providers, ffmpeg, the allowlist and the database, then exit without "
        "running a stage",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.dry_run:
        return dry_run()
    return anyio.run(_main, args.date)


if __name__ == "__main__":
    sys.exit(main())
