"""One ``pipeline_runs`` row per daily run (design section 11, EAR-B6).

:func:`record` turns what a run did into a :class:`RunRecord`, and
:func:`write` stores it. ``python -m earbrief.run`` writes one at the end of
every run that reached the database, published or failed, in a transaction of
its own: a failed run's connection may be unusable, and the row matters most
for exactly those runs.

The usage is this run's, not the day's. Two runs of one day split the day's
spend between them; ``daily_spend`` and ``episodes.cost_cents`` hold the total.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import Connection, text

from earbrief.guards import SpendConfig
from earbrief.listeners import PRIMARY
from earbrief.worker.pipeline import PipelineResult

#: ``outcome`` for a run that ended with the episode published (now or earlier).
PUBLISHED = "published"

_INSERT = text("""
    INSERT INTO pipeline_runs
        (listener_id, episode_date, started_at, finished_at, started_from, outcome, stage_ms,
         tokens, tts_characters, cost_cents, grounding_checked, grounding_rejected)
    VALUES
        (:listener_id, :episode_date, :started_at, :finished_at, :started_from, :outcome,
         CAST(:stage_ms AS jsonb), :tokens, :tts_characters, :cost_cents,
         :grounding_checked, :grounding_rejected)
    RETURNING id
""")


@dataclass(frozen=True)
class RunRecord:
    episode_date: dt.date
    started_at: dt.datetime
    finished_at: dt.datetime
    started_from: str | None
    outcome: str
    stage_ms: Mapping[str, int]
    tokens: int
    tts_characters: int
    cost_cents: float
    grounding_checked: int | None
    grounding_rejected: int | None
    listener_id: int = PRIMARY


def record(
    result: PipelineResult,
    *,
    failed_stage: str | None,
    started_at: dt.datetime,
    finished_at: dt.datetime,
    tokens: int,
    characters: int,
    spend: SpendConfig,
    before_ms: Mapping[str, int] | None = None,
) -> RunRecord:
    """The row for one run.

    ``before_ms`` times the steps the command runs ahead of the pipeline
    (sessionize, the profile update); they come first in ``stage_ms``.
    """
    script = result.script
    return RunRecord(
        episode_date=result.episode_date,
        started_at=started_at,
        finished_at=finished_at,
        started_from=result.started_from,
        outcome=PUBLISHED if failed_stage is None else failed_stage,
        stage_ms={**(before_ms or {}), **result.stage_ms},
        tokens=tokens,
        tts_characters=characters,
        cost_cents=spend.cents(tokens, characters),
        grounding_checked=script.grounding_checked if script is not None else None,
        grounding_rejected=script.grounding_rejected if script is not None else None,
        listener_id=result.listener_id,
    )


def write(conn: Connection, run: RunRecord) -> int:
    """Insert the row and return its id. The caller owns the transaction."""
    return conn.execute(
        _INSERT,
        {
            "listener_id": run.listener_id,
            "episode_date": run.episode_date,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "started_from": run.started_from,
            "outcome": run.outcome,
            "stage_ms": json.dumps(dict(run.stage_ms)),
            "tokens": run.tokens,
            "tts_characters": run.tts_characters,
            "cost_cents": round(run.cost_cents, 4),
            "grounding_checked": run.grounding_checked,
            "grounding_rejected": run.grounding_rejected,
        },
    ).scalar_one()
