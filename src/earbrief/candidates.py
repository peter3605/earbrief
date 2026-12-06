"""The candidate log: why each story was or was not in an episode (design section 7, stage 4).

Selection used to recompute its reasons and throw them away, so finding out why
a story was missing meant reading code. The script stage now records, per
listener and date, one row per story in the candidate window with its score and
its outcome, and ``python -m earbrief.admin why`` prints them. The contract is
``docs/specs/candidate-log.md`` (EAR-39).

The reasons come from the code that decides them
(:func:`earbrief.eligibility.exclusion`, :func:`earbrief.rank.select_with_reasons`)
and are only recorded here, never changed (EI-1). Rows are written once the
episode's segments are final, so they describe what airs, including a story
that was picked and then dropped by grounding.

The log is best effort (EI-11): a failure to write it is logged and the
episode's segments still commit. Every query is scoped by ``listener_id``
(EI-4), and re-writing a date replaces its rows, so a re-script writes the same
ones (EI-6).

This module imports neither :mod:`earbrief.rank` nor :mod:`earbrief.script`, so
both can use it.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

log = logging.getLogger(__name__)

PICKED = "picked"
EXPLORATION = "exploration"
SINGLE_SOURCE = "single_source"
RECENTLY_AIRED = "recently_aired"
CLAIM_TYPE = "claim_type"
PREFERENCE_EXCLUDE = "preference_exclude"
SOURCE_CAP = "source_cap"
ANALYSIS_CAP = "analysis_cap"
TOPIC_FLOOR = "topic_floor"
DROPPED_GROUNDING = "dropped_grounding"
DROPPED_SCRIPT = "dropped_script"
NOT_SELECTED = "not_selected"

#: Every outcome the table's CHECK constraint accepts (migration 0018).
OUTCOMES = (
    PICKED,
    EXPLORATION,
    SINGLE_SOURCE,
    RECENTLY_AIRED,
    CLAIM_TYPE,
    PREFERENCE_EXCLUDE,
    SOURCE_CAP,
    ANALYSIS_CAP,
    TOPIC_FLOOR,
    DROPPED_GROUNDING,
    DROPPED_SCRIPT,
    NOT_SELECTED,
)


@dataclass(frozen=True)
class LeftOut:
    """Why selection did not pick a story: an outcome and small optional context."""

    outcome: str
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Entry:
    """One row to write."""

    story_id: int
    outcome: str
    score: float | None = None
    position: int | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Row:
    """One logged story with what the ``why`` command shows beside it."""

    story_id: int
    outcome: str
    score: Decimal | None
    position: int | None
    detail: Mapping[str, Any]
    sources: int
    max_trust: Decimal
    topic: str | None
    title: str


def from_exclusion(reason: str) -> LeftOut:
    """The outcome for a reason :func:`earbrief.eligibility.exclusion` gave."""
    if reason in ("speculation", "not_news"):
        return LeftOut(CLAIM_TYPE, {"claim_type": reason})
    return LeftOut(reason)


def entries(
    story_ids: Iterable[int],
    *,
    scores: Mapping[int, float],
    left_out: Mapping[int, LeftOut],
    aired: Mapping[int, tuple[int, bool]],
    tried: Collection[int],
    grounding_failed: Collection[int] = (),
    terms: Mapping[int, Mapping[str, float]] | None = None,
    sources: Mapping[int, int] | None = None,
) -> list[Entry]:
    """One entry per story in the window, as the episode finally turned out.

    ``aired`` maps a story's id to its segment position and whether it was an
    exploration pick. ``tried`` is every story that was sent to the script
    model; one of those that did not air is ``dropped_grounding`` if grounding
    failed it (``grounding_failed``) and ``dropped_script`` otherwise (the reply
    failed validation or left it out). Anything else keeps the reason selection
    gave it.

    ``terms`` (each story's weighted score terms and ``rules``, see
    :func:`earbrief.rank.score_terms`) and ``sources`` (the independent-source count its
    listener's ranking saw) go into ``detail`` of picked and exploration rows only, for the
    "Sources and why" view (EAR-B30, ``docs/specs/segment-why.md``). Numbers round to 4 places.
    """
    out: list[Entry] = []
    for story_id in story_ids:
        score = scores.get(story_id)
        if story_id in aired:
            position, exploring = aired[story_id]
            detail: dict[str, Any] = {}
            if terms is not None and story_id in terms:
                recorded = {k: round(v, 4) for k, v in terms[story_id].items()}
                rules = recorded.pop("rules", 0.0)
                detail = {"terms": recorded, "rules": rules}
                if sources is not None and story_id in sources:
                    detail["sources"] = int(sources[story_id])
            out.append(
                Entry(story_id, EXPLORATION if exploring else PICKED, score, position, detail)
            )
        elif story_id in tried:
            outcome = DROPPED_GROUNDING if story_id in grounding_failed else DROPPED_SCRIPT
            out.append(Entry(story_id, outcome, score))
        else:
            why = left_out.get(story_id) or LeftOut(NOT_SELECTED)
            out.append(Entry(story_id, why.outcome, score, detail=why.detail))
    return out


_DELETE = text(
    "DELETE FROM candidate_outcomes WHERE listener_id = :listener AND episode_date = :date"
)

_INSERT = text("""
    INSERT INTO candidate_outcomes (listener_id, episode_date, story_id, outcome, score,
                                    position, detail)
    VALUES (:listener, :date, :story_id, :outcome, :score, :position, CAST(:detail AS jsonb))
""")


def write(
    conn: Connection,
    listener_id: int,
    episode_date: dt.date,
    rows: Callable[[], Iterable[Entry]] | Iterable[Entry],
) -> bool:
    """Replace ``listener_id``'s rows for ``episode_date``. False, logged, on any failure.

    ``rows`` may be a function that reads and builds them; it then runs inside
    the guard too. Everything happens under a savepoint, so a failure rolls back
    only the log: the caller's transaction, with the episode's segments in it,
    carries on (EI-11).
    """
    try:
        with conn.begin_nested():
            built = rows() if callable(rows) else rows
            batch = [
                {
                    "listener": listener_id,
                    "date": episode_date,
                    "story_id": r.story_id,
                    "outcome": r.outcome,
                    "score": r.score,
                    "position": r.position,
                    "detail": json.dumps(dict(r.detail)),
                }
                for r in built
            ]
            conn.execute(_DELETE, {"listener": listener_id, "date": episode_date})
            if batch:
                conn.execute(_INSERT, batch)
    except Exception:
        log.warning(
            "candidates: could not write the candidate log for listener %d on %s; "
            "the episode is unaffected",
            listener_id,
            episode_date,
            exc_info=True,
        )
        return False
    return True


_SELECT_DAY = text("""
    SELECT c.story_id, c.outcome, c.score, c.position, c.detail,
           st.independent_source_count AS sources, st.max_trust,
           i.topics[1] AS topic, i.title
    FROM candidate_outcomes c
    JOIN stories st ON st.id = c.story_id
    JOIN items i ON i.id = st.canonical_item_id
    WHERE c.listener_id = :listener AND c.episode_date = :date
      AND (CAST(:grep AS text) IS NULL
           OR position(lower(CAST(:grep AS text)) IN lower(i.title)) > 0)
    ORDER BY c.score DESC NULLS LAST, c.story_id
""")


def for_day(
    conn: Connection, listener_id: int, episode_date: dt.date, *, grep: str | None = None
) -> list[Row]:
    """``listener_id``'s logged stories for ``episode_date``, best score first, NULLs last.

    ``grep`` keeps the stories whose title contains it, ignoring case.
    """
    found = conn.execute(
        _SELECT_DAY, {"listener": listener_id, "date": episode_date, "grep": grep or None}
    ).mappings()
    return [Row(**row) for row in found]
