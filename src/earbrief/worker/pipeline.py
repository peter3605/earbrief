"""The nightly run: every stage, in design order, resumable at the last checkpoint.

Design section 7 fixes the stages and their order, and section 11 fixes how a
run behaves when it is repeated or killed:

- **Idempotent by** ``(listener_id, episode_date)``. The episode row's status
  is the checkpoint. A run looks at it first and starts from the first stage
  whose output is missing:

  ============================  ==========================================
  episode status at the start   the run starts at
  ============================  ==========================================
  no row, ``pending``,          sources sync, then ingest
  ``failed``
  ``scripted``                  TTS (ingest, normalize and script are done)
  ``rendered``                  publish
  ``published``                 nothing: the episode is final
  ============================  ==========================================

  So a run killed during TTS resumes at TTS without fetching a feed or calling
  a model, and a second run of a published day changes nothing, the audio file
  included.
- **Each stage checkpoints its output.** ``checkpoint`` runs after every stage
  (and after every normalize batch); the command passes ``conn.commit``. Work
  done since the last checkpoint is what a kill loses, and every stage is safe
  to repeat: ingest inserts with ``ON CONFLICT DO NOTHING`` behind conditional
  GETs, normalize and TTS are cached by content hash, and publish is bit-exact.
- **A thin day is a short episode** (the script stage writes as many stories as
  there are, from one up). Only a day with nothing eligible, or a script that
  fails twice, ends without an episode, and then the episode is ``failed``.

Cluster and rank are named here because the design orders them, but they are
not built yet: the script stage does v0's selection itself, and clustering
lands with EAR-19. A run reports them as skipped, not as run.

As with the stages, the caller owns the connection. Every client (LLM, TTS,
HTTP) is passed in, which is what lets the tests bind fakes and what makes the
provider a config change.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import httpx
from sqlalchemy import Connection, text

from earbrief.ingest import IngestReport, ingest
from earbrief.llm import LLMClient, TokenBudget
from earbrief.normalize import NormalizeConfig, NormalizeReport, normalize
from earbrief.publish import PublishConfig, PublishError, PublishReport, publish
from earbrief.script import ScriptConfig, ScriptError, ScriptReport, script
from earbrief.sources import SourceSpec, SyncReport, sync_sources
from earbrief.tts import CharacterBudget, TTSClient, TTSConfig, TTSError, TTSReport, tts

log = logging.getLogger(__name__)

STAGES: tuple[str, ...] = (
    "ingest",
    "normalize",
    "cluster",
    "rank",
    "script",
    "tts",
    "publish",
)

#: Where a run starts, by the status of the day's episode when it begins.
RESUME_AT: dict[str | None, str | None] = {
    None: "ingest",
    "pending": "ingest",
    "failed": "ingest",
    "scripted": "tts",
    "rendered": "publish",
    "published": None,
}

_EPISODE_STATUS = text("""
    SELECT status FROM episodes WHERE listener_id = 1 AND episode_date = :date
""")


@dataclass(frozen=True)
class PipelineConfig:
    normalize: NormalizeConfig
    script: ScriptConfig
    tts: TTSConfig
    publish: PublishConfig

    @classmethod
    def from_env(cls) -> PipelineConfig:
        return cls(
            normalize=NormalizeConfig.from_env(),
            script=ScriptConfig.from_env(),
            tts=TTSConfig.from_env(),
            publish=PublishConfig.from_env(),
        )


@dataclass
class PipelineResult:
    """What one run did. A stage's report is None when the run did not reach it."""

    episode_date: dt.date
    #: The episode's status when the run began (None: there was no episode).
    started_from: str | None = None
    stages_run: list[str] = field(default_factory=list)
    sync: SyncReport | None = None
    ingest: IngestReport | None = None
    normalize: NormalizeReport | None = None
    script: ScriptReport | None = None
    tts: TTSReport | None = None
    publish: PublishReport | None = None

    @property
    def already_published(self) -> bool:
        return self.started_from == "published"


class PipelineError(RuntimeError):
    """A stage could not finish, so the day has no published episode yet.

    Whatever the run finished before it was checkpointed. ``result`` holds the
    reports so far, and ``stage`` names the stage that failed.
    """

    def __init__(self, stage: str, result: PipelineResult, cause: Exception) -> None:
        super().__init__(f"{stage}: {cause}")
        self.stage = stage
        self.result = result


async def run_pipeline(
    conn: Connection,
    *,
    episode_date: dt.date,
    llm: LLMClient,
    tts_client: TTSClient,
    http: httpx.AsyncClient,
    sources: Sequence[SourceSpec],
    config: PipelineConfig,
    tokens: TokenBudget,
    characters: CharacterBudget,
    checkpoint: Callable[[], None],
) -> PipelineResult:
    """Run ``episode_date``'s pipeline from wherever its last run stopped.

    ``sources`` is the allowlist, synced into the ``sources`` table before
    ingest so a new night never ingests from an empty or stale table. Build
    ``http`` with :func:`earbrief.ingest.new_client`: its User-Agent is the
    one ``sources check`` verified every feed against.

    Raises :class:`PipelineError` when a stage fails, after checkpointing what
    that stage leaves behind (a failed script marks the episode ``failed``).
    """
    status = conn.execute(_EPISODE_STATUS, {"date": episode_date}).scalar()
    result = PipelineResult(episode_date=episode_date, started_from=status)
    if status not in RESUME_AT:
        raise ValueError(f"episode {episode_date} has unknown status {status!r}")
    start = RESUME_AT[status]
    if start is None:
        log.info("run %s: already published, nothing to do", episode_date)
        return result
    if start != "ingest":
        log.info("run %s: episode is %s; resuming at %s", episode_date, status, start)
    todo = STAGES[STAGES.index(start) :]

    if "ingest" in todo:
        result.sync = sync_sources(conn, sources)
        for name, fail_count in result.sync.held_off:
            log.warning(
                "source %s stays disabled after %d failures; "
                "python -m earbrief.sources sync --reenable %r",
                name,
                fail_count,
                name,
            )
        result.ingest = await ingest(conn, http)
        result.stages_run.append("ingest")
        checkpoint()
        log.info(
            "ingest: %d new items from %d sources",
            result.ingest.items_inserted,
            len(result.ingest.outcomes),
        )

    if "normalize" in todo:
        result.normalize = await normalize(
            conn, llm, config=config.normalize, budget=tokens, on_batch=checkpoint
        )
        result.stages_run.append("normalize")
        checkpoint()
        log.info("normalize: %d items written", result.normalize.written)

    if "script" in todo:
        result.script = ScriptReport()
        try:
            await script(
                conn,
                llm,
                episode_date=episode_date,
                config=config.script,
                budget=tokens,
                report=result.script,
            )
        except ScriptError as exc:
            checkpoint()  # keeps the 'failed' status and any stories made
            raise PipelineError("script", result, exc) from exc
        result.stages_run.append("script")
        checkpoint()

    if "tts" in todo:
        result.tts = TTSReport()
        try:
            await tts(
                conn,
                tts_client,
                episode_date=episode_date,
                config=config.tts,
                budget=characters,
                report=result.tts,
            )
        except TTSError as exc:
            raise PipelineError("tts", result, exc) from exc
        result.stages_run.append("tts")
        checkpoint()

    result.publish = PublishReport()
    try:
        await publish(conn, episode_date=episode_date, config=config.publish, report=result.publish)
    except PublishError as exc:
        raise PipelineError("publish", result, exc) from exc
    result.stages_run.append("publish")
    checkpoint()
    return result
