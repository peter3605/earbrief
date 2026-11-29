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
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass

import anyio
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from earbrief import llm, normalize, profile, script, sessionize, tts
from earbrief.db import database_url, display_database_url
from earbrief.guards import SPEND_CAP_STAGE, alert_best_effort
from earbrief.ingest import new_client
from earbrief.sources import SourceConfigError, SourceSpec, load_sources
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
SESSIONIZE_LOCK_TIMEOUT = "5s"
SESSIONIZE_STATEMENT_TIMEOUT = "60s"
#: The same limits for the run's profile update.
PROFILE_LOCK_TIMEOUT = "5s"
PROFILE_STATEMENT_TIMEOUT = "60s"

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


def outcome(failed_stage: str | None) -> str:
    """The run's last line: what the morning check on the box reads."""
    if failed_stage is None:
        return "status=published"
    return f"status=failed stage={failed_stage}"


@dataclass(frozen=True)
class Preflight:
    """Everything a run needs before its first stage, already built."""

    llm_client: llm.LLMClient
    tts_client: tts.TTSClient
    sources: list[SourceSpec]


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
    return Preflight(llm_client=llm_client, tts_client=tts_client, sources=sources)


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
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL lock_timeout = '{PROFILE_LOCK_TIMEOUT}'"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{PROFILE_STATEMENT_TIMEOUT}'"))
            profile.update(conn)
    except Exception as exc:  # no profile failure is worth the morning's episode
        log.warning("profile update skipped: %s", exc)


async def _main(episode_date: dt.date) -> int:
    ready = preflight()
    if isinstance(ready, str):
        print(ready, file=sys.stderr)
        return 2

    tokens = llm.TokenBudget.from_env()
    chars = tts.CharacterBudget.from_env()
    engine = create_engine(database_url(), poolclass=NullPool)
    sessionize_best_effort(engine)
    profile_update_best_effort(engine)
    try:
        with engine.connect() as conn:
            async with new_client() as http:
                try:
                    result = await run_pipeline(
                        conn,
                        episode_date=episode_date,
                        llm=ready.llm_client,
                        tts_client=ready.tts_client,
                        http=http,
                        sources=ready.sources,
                        config=PipelineConfig.from_env(),
                        tokens=tokens,
                        characters=chars,
                        checkpoint=conn.commit,
                    )
                except PipelineError as exc:
                    print(f"{exc}\n{summary(exc.result, tokens, chars)}", file=sys.stderr)
                    print(outcome(exc.stage), file=sys.stderr)
                    if exc.stage in ALERT_TITLES:
                        await alert_best_effort(http, str(exc), title=ALERT_TITLES[exc.stage])
                    return 1
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        print(outcome("database"), file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(summary(result, tokens, chars))
    print(outcome(None))
    return 0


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
