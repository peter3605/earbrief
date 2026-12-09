"""The credibility rules, as hard filters (design sections 3 and 7, stage 4).

Credibility never depends on the model behaving, so these are plain functions of
what the database already knows about a story, and every episode goes through
them before a prompt is built:

- ``speculation`` is never eligible.
- ``not_news`` is never eligible: a quiz, puzzle, listicle or "guess the ..."
  item, which normalize marks so a thin day cannot fill a slot with one.
- A story from a single independent source needs ``max_trust`` of at least 0.85.
  At or above that it may run, flagged ``needs_attribution``.
- A story an earlier episode covered in the last 7 days does not run again,
  unless it is a parent-story update.

An episode's cap of one ``analysis`` story is here too, as :data:`MAX_ANALYSIS`,
and :mod:`earbrief.rank` applies it while selecting.

The other section 3 rules are met upstream and reach this module as data: the
allowlist at ingest, and no-laundering in ``independent_source_count``, which
clustering counts by originating outlet.

**What counts as a parent-story update.** A follow-up is its own story row with
``parent_story_id`` set (cluster stage), so it has never aired just because its
parent did and needs no exception for that. The exception only matters for a
follow-up that has itself aired, and it applies only if the follow-up has newer
reporting than that episode. Without that second condition it would repeat
unchanged on the next morning, while it is still in the 48-hour window.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

log = logging.getLogger(__name__)

#: Decimal because ``stories.max_trust`` is ``numeric(3,2)``: the boundary is exact.
SINGLE_SOURCE_MIN_TRUST = Decimal("0.85")
#: A story aired in an episode up to this many days earlier is not picked again.
AIRED_LOOKBACK_DAYS = 7
MAX_ANALYSIS = 1


@dataclass(frozen=True)
class Story:
    """What the rules need to know about a story."""

    story_id: int
    claim_type: str
    independent_source_count: int
    max_trust: Decimal
    parent_story_id: int | None
    last_seen_at: dt.datetime
    #: The latest earlier episode that aired this story, if any did.
    last_aired_on: dt.date | None

    @property
    def single_source(self) -> bool:
        return self.independent_source_count <= 1

    @property
    def needs_attribution(self) -> bool:
        """The segment must name the outlet rather than state this as fact."""
        return self.single_source


def is_parent_story_update(story: Story) -> bool:
    """A follow-up with reporting from after the episode that last aired it."""
    return (
        story.parent_story_id is not None
        and story.last_aired_on is not None
        and story.last_seen_at.astimezone(dt.UTC).date() > story.last_aired_on
    )


def exclusion(story: Story, episode_date: dt.date) -> str | None:
    """Why ``story`` may not run in ``episode_date``'s episode, or None if it may."""
    if story.claim_type == "speculation":
        return "speculation"
    if story.claim_type == "not_news":
        return "not_news"
    if story.single_source and story.max_trust < SINGLE_SOURCE_MIN_TRUST:
        return "single_source"
    since = episode_date - dt.timedelta(days=AIRED_LOOKBACK_DAYS)
    if (
        story.last_aired_on is not None
        and since <= story.last_aired_on < episode_date
        and not is_parent_story_update(story)
    ):
        return "recently_aired"
    return None


def partition[S: Story](
    stories: Iterable[S], episode_date: dt.date
) -> tuple[list[S], dict[int, str]]:
    """The stories that may run, in the order given, and ``{story_id: reason}`` for the rest.

    The reasons are :func:`exclusion`'s own, handed back so the candidate log
    (:mod:`earbrief.candidates`) records them rather than re-deriving them.
    """
    kept: list[S] = []
    reasons: dict[int, str] = {}
    for story in stories:
        reason = exclusion(story, episode_date)
        if reason is None:
            kept.append(story)
        else:
            reasons[story.story_id] = reason
    return kept, reasons


def eligible[S: Story](stories: Iterable[S], episode_date: dt.date) -> list[S]:
    """The stories that may run, in the order given. Logs what was excluded and why."""
    kept, reasons = partition(stories, episode_date)
    excluded = Counter(reasons.values())
    log.info(
        "eligibility: %d eligible, %d excluded (%s)",
        len(kept),
        excluded.total(),
        " ".join(f"{reason}:{n}" for reason, n in sorted(excluded.items())) or "none",
    )
    return kept
