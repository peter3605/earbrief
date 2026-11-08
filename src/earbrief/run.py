"""The daily run: ``python -m earbrief.run --date YYYY-MM-DD``.

Every stage in order, from wherever the day's last run stopped (see
:mod:`earbrief.worker.pipeline`). Running it twice for one date leaves one
episode and one audio file, byte for byte the same. The ``worker`` console
script is this command.

Needs ``LLM_PROVIDER`` and ``TTS_PROVIDER`` (``fake`` for both runs offline,
though ingest still fetches the real feeds), a database and ffmpeg.

Exit status: 0 when the episode is published (now or by an earlier run), 1 when
a stage failed (what finished before it is kept for the next run), 2 when the
run is not configured.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import shutil
import sys
from collections.abc import Sequence

import anyio
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import llm, normalize, script, tts
from earbrief.db import database_url
from earbrief.ingest import new_client
from earbrief.sources import SourceConfigError, load_sources
from earbrief.worker.pipeline import (
    PipelineConfig,
    PipelineError,
    PipelineResult,
    run_pipeline,
)

log = logging.getLogger(__name__)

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


async def _main(episode_date: dt.date) -> int:
    try:
        llm_client = llm.client_from_env(RESPONDERS)
        tts_client = tts.client_from_env()
    except (llm.ProviderNotConfiguredError, tts.ProviderNotConfiguredError) as exc:
        print(exc, file=sys.stderr)
        return 2
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            print(f"{tool} is not on the PATH; the run needs it", file=sys.stderr)
            return 2
    try:
        sources = load_sources()
    except SourceConfigError as exc:
        print(exc, file=sys.stderr)
        return 2

    tokens = llm.TokenBudget.from_env()
    chars = tts.CharacterBudget.from_env()
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.connect() as conn:
            async with new_client() as http:
                try:
                    result = await run_pipeline(
                        conn,
                        episode_date=episode_date,
                        llm=llm_client,
                        tts_client=tts_client,
                        http=http,
                        sources=sources,
                        config=PipelineConfig.from_env(),
                        tokens=tokens,
                        characters=chars,
                        checkpoint=conn.commit,
                    )
                except PipelineError as exc:
                    print(f"{exc}\n{summary(exc.result, tokens, chars)}", file=sys.stderr)
                    return 1
    except OperationalError as exc:
        print(f"cannot reach {database_url()}: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(summary(result, tokens, chars))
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
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return anyio.run(_main, args.date)


if __name__ == "__main__":
    sys.exit(main())
