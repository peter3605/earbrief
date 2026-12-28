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

Rank is named here because the design orders it, but it is not built yet: the
script stage does v0's selection itself. A run reports it as skipped, not as run.

Just before the script stage, the run fetches the morning's traffic and weather
(:mod:`earbrief.local`) for the script to place after the open, and reports it
as ``local`` in ``stages_run``. It is not one of the seven stages: it is part
of writing the script, runs only when ``PipelineConfig.local`` is set, and
never fails the run. A run that resumes at TTS keeps the segment the script
stage already wrote.

**One listener per call** (EAR-B11). ``listener_id`` picks whose episode the
run resumes, writes and publishes, and whose spend it counts. Ingest, normalize
and cluster are shared: they build the day's stories, which every listener's
episode is picked from. ``shared=False`` skips them, for a listener whose run
follows one that already did them this morning.

As with the stages, the caller owns the connection. Every client (LLM, TTS,
HTTP) is passed in, which is what lets the tests bind fakes and what makes the
provider a config change.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

import httpx
from sqlalchemy import Connection, text

from earbrief import topic_mix
from earbrief.cluster import ClusterConfig, ClusterReport, cluster
from earbrief.guards import (
    SPEND_CAP_STAGE,
    SpendCapExceededError,
    SpendConfig,
    SpendGuard,
    uncached_tts_characters,
)
from earbrief.ingest import IngestReport, ingest
from earbrief.listeners import PRIMARY
from earbrief.llm import LLMClient, TokenBudget
from earbrief.local import LocalConfig, LocalReport, local_segment
from earbrief.normalize import NormalizeConfig, NormalizeReport, normalize
from earbrief.publish import PublishConfig, PublishError, PublishReport, publish
from earbrief.script import ScriptConfig, ScriptError, ScriptReport, script, window
from earbrief.sources import SourceSpec, SyncReport, sync_sources
from earbrief.topics import LOCAL_TOPIC, Topic, sync_topics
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

#: Tokens normalize leaves unspent for the script stage, so a backlog (a first
#: run, or the morning after an outage) cannot take the whole cap. A script with
#: its judge and backfill rounds is design section 13's ~10,000 tokens
#: (``SpendConfig.script_tokens``); this leaves it five times that.
DEFAULT_SCRIPT_RESERVE_TOKENS = 50_000
#: TTS characters the day's spend cap must still fit when normalize stops. An
#: episode at the default seven minutes; 2026-11-22's took 6,650.
DEFAULT_TTS_RESERVE_CHARACTERS = 8_000

#: The stages that build the day's shared stories rather than one listener's episode.
SHARED_STAGES: frozenset[str] = frozenset({"ingest", "normalize", "cluster"})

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
    SELECT status FROM episodes WHERE listener_id = :listener AND episode_date = :date
""")


def episode_status(
    conn: Connection, episode_date: dt.date, *, listener_id: int = PRIMARY
) -> str | None:
    """The status of ``listener_id``'s ``episode_date`` episode; None when there is none."""
    return conn.execute(_EPISODE_STATUS, {"listener": listener_id, "date": episode_date}).scalar()


def gets_local_segment(conn: Connection, listener_id: int) -> bool:
    """Whether ``listener_id``'s episode carries this segment (EAR-68).

    The primary listener always does, without reading the database. Anyone else does only
    when they chose the ``dc_traffic_weather`` topic, so invited listeners outside DC never
    hear DC traffic. ``LOCAL_SEGMENT=off`` is checked by the caller, before this.
    """
    if listener_id == PRIMARY:
        return True
    return (
        conn.execute(
            text("SELECT 1 FROM listener_topics WHERE listener_id = :l AND topic_key = :k"),
            {"l": listener_id, "k": LOCAL_TOPIC},
        ).first()
        is not None
    )


@dataclass(frozen=True)
class PipelineConfig:
    normalize: NormalizeConfig
    script: ScriptConfig
    tts: TTSConfig
    publish: PublishConfig
    spend: SpendConfig = field(default_factory=SpendConfig)
    cluster: ClusterConfig = field(default_factory=ClusterConfig)
    #: The traffic-and-weather segment's sources; None leaves it out.
    local: LocalConfig | None = None
    #: Tokens of the run's cap that normalize may not spend. Normalize also
    #: stops once the day's spend cap would no longer fit this many tokens and
    #: ``tts_reserve_characters`` characters, if it fitted them to begin with.
    script_reserve_tokens: int = DEFAULT_SCRIPT_RESERVE_TOKENS
    tts_reserve_characters: int = DEFAULT_TTS_RESERVE_CHARACTERS

    @classmethod
    def from_env(cls) -> PipelineConfig:
        return cls(
            normalize=NormalizeConfig.from_env(),
            script=ScriptConfig.from_env(),
            tts=TTSConfig.from_env(),
            publish=PublishConfig.from_env(),
            spend=SpendConfig.from_env(),
            cluster=ClusterConfig.from_env(),
            local=LocalConfig.from_env(),
            script_reserve_tokens=int(
                os.environ.get("SCRIPT_TOKEN_RESERVE") or DEFAULT_SCRIPT_RESERVE_TOKENS
            ),
            tts_reserve_characters=int(
                os.environ.get("TTS_CHARACTER_RESERVE") or DEFAULT_TTS_RESERVE_CHARACTERS
            ),
        )


@dataclass
class PipelineResult:
    """What one run did. A stage's report is None when the run did not reach it."""

    episode_date: dt.date
    listener_id: int = PRIMARY
    #: The episode's status when the run began (None: there was no episode).
    started_from: str | None = None
    stages_run: list[str] = field(default_factory=list)
    sync: SyncReport | None = None
    ingest: IngestReport | None = None
    normalize: NormalizeReport | None = None
    cluster: ClusterReport | None = None
    local: LocalReport | None = None
    script: ScriptReport | None = None
    tts: TTSReport | None = None
    publish: PublishReport | None = None
    #: Milliseconds each stage the run reached took, in the order run. A stage
    #: that failed is timed up to the failure (``pipeline_runs.stage_ms``).
    stage_ms: dict[str, int] = field(default_factory=dict)

    @contextmanager
    def timed(self, stage: str) -> Iterator[None]:
        started = time.monotonic()
        try:
            yield
        finally:
            self.stage_ms[stage] = round((time.monotonic() - started) * 1000)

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


def _sync_topics_best_effort(conn: Connection, topics: Sequence[Topic]) -> None:
    """Load the topic catalog beside the allowlist; a failure is logged, never raised (EI-11).

    The catalog reaches ranking only through topic changes (``topic_mix.py``, EAR-B55), so a bad
    one must not cost a morning (EI-11). The savepoint keeps the failed attempt from poisoning the
    run's transaction.
    """
    try:
        with conn.begin_nested():
            log.info(sync_topics(conn, topics).line)
    except Exception:
        log.warning("topics: sync failed, run goes on without it", exc_info=True)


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
    listener_id: int = PRIMARY,
    shared: bool = True,
    topics: Sequence[Topic] | None = None,
    window_end: dt.datetime | None = None,
    result: PipelineResult | None = None,
) -> PipelineResult:
    """Run ``episode_date``'s pipeline from wherever its last run stopped.

    ``sources`` is the allowlist, synced into the ``sources`` table before
    ingest so a new night never ingests from an empty or stale table. Build
    ``http`` with :func:`earbrief.ingest.new_client`: its User-Agent is the
    one ``sources check`` verified every feed against.

    Raises :class:`PipelineError` when a stage fails, after checkpointing what
    that stage leaves behind (a failed script marks the episode ``failed``).
    Before each paid stage the day's projected spend is checked, and a breach
    raises it with ``stage`` set to ``SPEND_CAP_STAGE`` before that stage starts.

    ``window_end`` (EAR-B32b): a delivery tick's cutoff. The stories normalize, cluster and the
    script use end there (:func:`earbrief.script.window`); None keeps the day's own window.

    ``result`` (EAR-B38): a result for this listener and date to fill in and return, so that a
    caller still has what the run did when something other than a :class:`PipelineError` ends it.
    """
    status = episode_status(conn, episode_date, listener_id=listener_id)
    if result is None:
        result = PipelineResult(episode_date=episode_date, listener_id=listener_id)
    result.started_from = status
    if status not in RESUME_AT:
        raise ValueError(f"episode {episode_date} has unknown status {status!r}")
    start = RESUME_AT[status]
    if start is None:
        log.info("run %s: already published, nothing to do", episode_date)
        return result
    if start != "ingest":
        log.info("run %s: episode is %s; resuming at %s", episode_date, status, start)
    todo = [
        stage for stage in STAGES[STAGES.index(start) :] if shared or stage not in SHARED_STAGES
    ]

    spend = SpendGuard.load(
        conn,
        config=config.spend,
        episode_date=episode_date,
        tokens=tokens,
        characters=characters,
        listener_id=listener_id,
    )

    def save() -> None:
        spend.record(conn)
        checkpoint()

    def guard(stage: str, *, tokens: int = 0, characters: int = 0) -> None:
        try:
            spend.check(stage, tokens=tokens, characters=characters)
        except SpendCapExceededError as exc:
            raise PipelineError(SPEND_CAP_STAGE, result, exc) from exc

    if "ingest" in todo:
        with result.timed("ingest"):
            result.sync = sync_sources(conn, sources)
            if topics:
                _sync_topics_best_effort(conn, topics)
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
        guard("normalize", tokens=config.spend.normalize_tokens)

        def keeps_reserve() -> bool:
            return spend.allows(
                tokens=config.script_reserve_tokens, characters=config.tts_reserve_characters
            )

        # A day that cannot fit the reserve even now is left to the stage
        # guards, as before: holding normalize back would only turn a spend
        # cap stop into an episode with no stories.
        hold_back = keeps_reserve()
        if not hold_back:
            log.warning(
                "normalize: the %s cent cap cannot fit the script and TTS reserve; "
                "normalize is not held back",
                config.spend.cap_cents,
            )
        with result.timed("normalize"):
            result.normalize = await normalize(
                conn,
                llm,
                config=config.normalize,
                budget=tokens,
                on_batch=save,
                window=window(episode_date, window_end),
                reserve=config.script_reserve_tokens,
                can_spend=keeps_reserve if hold_back else None,
            )
            result.stages_run.append("normalize")
            save()
        log.info("normalize: %d items written", result.normalize.written)

    if "cluster" in todo:
        with result.timed("cluster"):
            result.cluster = cluster(
                conn, episode_date=episode_date, config=config.cluster, window_end=window_end
            )
            checkpoint()
            # Listed only once committed: the next listener builds the stories otherwise
            # (EAR-B38).
            result.stages_run.append("cluster")
        log.info(
            "cluster: %d new stories, %d items joined existing ones",
            result.cluster.stories_created,
            result.cluster.items_joined,
        )

    # Traffic and weather: fetched fresh for the script it airs in, and never a
    # reason to fail the run. Every source down means an episode without it.
    local = None
    # Only the primary listener and listeners who chose dc_traffic_weather get it (EAR-68).
    if "script" in todo and config.local is not None and gets_local_segment(conn, listener_id):
        with result.timed("local"):
            result.local = LocalReport()
            local = await local_segment(
                http, episode_date=episode_date, config=config.local, report=result.local
            )
            result.stages_run.append("local")

    if "script" in todo:
        guard("script", tokens=config.spend.script_tokens)
        result.script = ScriptReport()
        with result.timed("script"):
            # Vectors for topics changed since sign-up (EAR-B55); without them, the old mix.
            await topic_mix.ensure_vectors(
                conn,
                llm,
                listener_id=listener_id,
                model=config.normalize.embed_model,
                budget=tokens,
                fits=lambda n: spend.allows(
                    tokens=n + config.script_reserve_tokens,
                    characters=config.tts_reserve_characters,
                ),
                save=save,
            )
            try:
                await script(
                    conn,
                    llm,
                    episode_date=episode_date,
                    config=config.script,
                    budget=tokens,
                    report=result.script,
                    local=local,
                    can_spend=lambda n: spend.allows(tokens=n),
                    listener_id=listener_id,
                    window_end=window_end,
                    embed_model=config.normalize.embed_model,
                )
            except ScriptError as exc:
                save()  # keeps the 'failed' status
                raise PipelineError("script", result, exc) from exc
            result.stages_run.append("script")
            save()

    if "tts" in todo:
        guard(
            "tts",
            characters=uncached_tts_characters(
                conn, episode_date=episode_date, config=config.tts, listener_id=listener_id
            ),
        )
        result.tts = TTSReport()
        with result.timed("tts"):
            try:
                await tts(
                    conn,
                    tts_client,
                    episode_date=episode_date,
                    config=config.tts,
                    budget=characters,
                    report=result.tts,
                    listener_id=listener_id,
                )
            except TTSError as exc:
                save()  # the stage writes nothing when it fails, but the characters are paid for
                raise PipelineError("tts", result, exc) from exc
            result.stages_run.append("tts")
            save()

    result.publish = PublishReport()
    with result.timed("publish"):
        try:
            await publish(
                conn,
                episode_date=episode_date,
                config=config.publish,
                report=result.publish,
                listener_id=listener_id,
            )
        except PublishError as exc:
            raise PipelineError("publish", result, exc) from exc
        result.stages_run.append("publish")
        spend.record(conn)
        spend.write_episode_cost(conn)
        checkpoint()
    return result
