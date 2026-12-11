"""Stage 3: cluster.

Group the items of a rolling 48-hour window into stories (design section 7) and
count how many outlets independently reported each one (section 3).

- **Greedy, oldest item first.** An item joins the most similar story in the
  window at or above the threshold, or starts a new story. Similarity is against
  the story's embedding, which is its canonical item's.
- **Independent sources are originating outlets.** An item's origin is the
  outlet it credits (``cites_source``), or else its own source, mapped to its
  publisher, so two outlets repeating one report count once, and so do two feeds
  of one publisher, or a feed and a credit naming it. This is the no-laundering rule
  (docs/decisions/0001).
- **Canonical item:** highest ``trust_score``, then longest summary.
- **Developing stories.** A new story similar to one last seen in the 7 days
  before the window gets it as ``parent_story_id``.

The 0.86 threshold was chosen by Peter from a labelled sample of real pairs (EAR-44;
see ``eval/cluster_pairs/README.md``, decision 0024). It also gates parent
linking. It is config, and every run logs the distribution of best-match
similarities.

Items already in a story are left alone, which makes a re-run a no-op. That
includes the single-item stories the script stage wrote before this stage
existed: they stay, ``segments`` may point at them, and new items can join them.

Vectors stay in Postgres, as in normalize. The caller owns the transaction.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import math
import os
import re
import sys
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url, display_database_url
from earbrief.script import window

log = logging.getLogger(__name__)

DEFAULT_THRESHOLD = 0.86
#: How far back a new story looks for the story it continues.
PARENT_LOOKBACK_DAYS = 7
#: Label of the histogram bucket for everything too dissimilar to be interesting.
BELOW_HISTOGRAM = "<0.50"


@dataclass(frozen=True)
class ClusterConfig:
    threshold: float = DEFAULT_THRESHOLD

    @classmethod
    def from_env(cls) -> ClusterConfig:
        return cls(threshold=float(os.environ.get("CLUSTER_THRESHOLD") or DEFAULT_THRESHOLD))


@dataclass
class ClusterReport:
    considered: int = 0
    stories_created: int = 0
    items_joined: int = 0
    parents_linked: int = 0
    #: Best-match similarity of each item that had a story to compare with.
    similarities: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class Member:
    """One item of a story, with what the story's aggregates need."""

    item_id: int
    source: str
    trust: Decimal
    summary_length: int
    cites_source: str | None
    seen_at: dt.datetime


def outlet_key(name: str) -> str:
    """An outlet name in a form that compares equal however it was written.

    ``cites_source`` is free text from the model and ``sources.name`` is ours,
    so "the Guardian" has to match "Guardian".
    """
    words = re.findall(r"\w+", name.casefold())
    return " ".join(words[1:] if words[0:1] == ["the"] and len(words) > 1 else words)


def independent_source_count(
    members: Collection[Member], aliases: Mapping[str, str] | None = None
) -> int:
    """How many distinct outlets originated the reporting in these items.

    An item's origin is the old key, ``outlet_key(cites_source or source)``,
    passed through ``aliases`` (feed name key to publisher key), so a credit
    naming a feed and that feed's own items resolve to the same publisher and
    the count can only fall (docs/decisions/0001).
    """
    aliases = aliases or {}
    keys = (outlet_key(m.cites_source or m.source) for m in members)
    return len({aliases.get(k, k) for k in keys})


def publisher_aliases(conn: Connection) -> dict[str, str]:
    """Feed name key to publisher key, for the sources that have a publisher."""
    return {outlet_key(row.name): outlet_key(row.publisher) for row in conn.execute(_PUBLISHERS)}


def canonical(members: Collection[Member]) -> Member:
    """The item that stands for the story. Lowest id breaks a full tie."""
    return max(members, key=lambda m: (m.trust, m.summary_length, -m.item_id))


def similarity_bucket(similarity: float) -> str:
    """The lower edge of the 0.05-wide bucket a similarity falls in."""
    if not similarity >= 0.5:  # also catches NaN, from a zero vector
        return BELOW_HISTOGRAM
    return f"{min(math.floor(similarity * 20), 19) / 20:.2f}"


# ── Database ───────────────────────────────────────────────────────────────

_SEEN_AT = "COALESCE(r.published_at, r.fetched_at)"

_UNCLUSTERED = text(f"""
    SELECT i.id
    FROM items i
    JOIN raw_items r ON r.id = i.raw_item_id
    WHERE {_SEEN_AT} >= :start AND {_SEEN_AT} < :end
      AND NOT EXISTS (SELECT 1 FROM story_items si WHERE si.item_id = i.id)
    ORDER BY {_SEEN_AT}, i.id
""")

# Ordering by the computed similarity, not by ``embedding <=> ...`` directly, is
# deliberate: it keeps the planner off the ivfflat index. That index is
# approximate, and a time-filtered scan of it can return too few rows or none,
# which here would quietly split one event into several stories. An exact scan
# of 48 hours of stories is cheap.
_BEST_STORY = text("""
    SELECT st.id, 1 - (st.embedding <=> i.embedding) AS similarity
    FROM stories st CROSS JOIN items i
    WHERE i.id = :item_id AND st.last_seen_at >= :since AND st.last_seen_at < :until
    ORDER BY similarity DESC, st.id
    LIMIT 1
""")

_INSERT_STORY = text(f"""
    INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at,
                         independent_source_count, max_trust, embedding, parent_story_id)
    SELECT i.id, {_SEEN_AT}, {_SEEN_AT}, 1, s.trust_score, i.embedding, :parent_id
    FROM items i
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE i.id = :item_id
    RETURNING id
""")

_LINK = text("INSERT INTO story_items (story_id, item_id) VALUES (:story_id, :item_id)")

_PUBLISHERS = text("SELECT name, publisher FROM sources WHERE publisher IS NOT NULL")

_MEMBERS = text(f"""
    SELECT i.id AS item_id, s.name AS source, s.trust_score AS trust,
           length(i.summary) AS summary_length, i.cites_source, {_SEEN_AT} AS seen_at
    FROM story_items si
    JOIN items i ON i.id = si.item_id
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE si.story_id = :story_id
""")

_UPDATE_STORY = text("""
    UPDATE stories st
    SET canonical_item_id = i.id,
        first_seen_at = :first_seen,
        last_seen_at = :last_seen,
        independent_source_count = :source_count,
        max_trust = :max_trust,
        embedding = i.embedding
    FROM items i
    WHERE st.id = :story_id AND i.id = :canonical_id
""")


def _best_story(
    conn: Connection, item_id: int, since: dt.datetime, until: dt.datetime
) -> tuple[int, float] | None:
    row = conn.execute(_BEST_STORY, {"item_id": item_id, "since": since, "until": until}).first()
    return (row.id, row.similarity) if row is not None else None


def _refresh(conn: Connection, story_id: int, aliases: Mapping[str, str]) -> None:
    """Recompute a story's aggregates from its members after one joined."""
    members = [Member(**row) for row in conn.execute(_MEMBERS, {"story_id": story_id}).mappings()]
    conn.execute(
        _UPDATE_STORY,
        {
            "story_id": story_id,
            "canonical_id": canonical(members).item_id,
            "first_seen": min(m.seen_at for m in members),
            "last_seen": max(m.seen_at for m in members),
            "source_count": independent_source_count(members, aliases),
            "max_trust": max(m.trust for m in members),
        },
    )


def _log_similarities(report: ClusterReport) -> None:
    buckets = sorted(report.similarities, key=lambda b: (b != BELOW_HISTOGRAM, b))
    log.info(
        "cluster: best-match similarity distribution (bucket:count): %s",
        " ".join(f"{b}:{report.similarities[b]}" for b in buckets) or "none",
    )


# ── The stage ──────────────────────────────────────────────────────────────


def cluster(
    conn: Connection,
    *,
    episode_date: dt.date,
    config: ClusterConfig | None = None,
    window_end: dt.datetime | None = None,
) -> ClusterReport:
    """Put every unclustered item in ``episode_date``'s window into a story.

    ``window_end`` is a delivery tick's instant (:func:`earbrief.script.window`).
    """
    config = config or ClusterConfig()
    report = ClusterReport()
    start, end = window(episode_date, window_end)
    parent_since = end - dt.timedelta(days=PARENT_LOOKBACK_DAYS)

    aliases = publisher_aliases(conn)
    item_ids = conn.execute(_UNCLUSTERED, {"start": start, "end": end}).scalars().all()
    report.considered = len(item_ids)
    for item_id in item_ids:
        best = _best_story(conn, item_id, start, end)
        if best is not None:
            report.similarities[similarity_bucket(best[1])] += 1

        if best is not None and best[1] >= config.threshold:
            conn.execute(_LINK, {"story_id": best[0], "item_id": item_id})
            _refresh(conn, best[0], aliases)
            report.items_joined += 1
            continue

        parent = _best_story(conn, item_id, parent_since, start)
        parent_id = parent[0] if parent is not None and parent[1] >= config.threshold else None
        story_id = conn.execute(
            _INSERT_STORY, {"item_id": item_id, "parent_id": parent_id}
        ).scalar_one()
        conn.execute(_LINK, {"story_id": story_id, "item_id": item_id})
        report.stories_created += 1
        report.parents_linked += parent_id is not None

    _log_similarities(report)
    return report


# ── Command ────────────────────────────────────────────────────────────────


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.cluster",
        description="Group the 48 hours of items before an episode date into stories (stage 3).",
    )
    parser.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        default=dt.datetime.now(dt.UTC).date(),
        help="episode date, YYYY-MM-DD (default: today, UTC)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.begin() as conn:
            report = cluster(conn, episode_date=args.date, config=ClusterConfig.from_env())
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(
        f"{report.considered} items: {report.stories_created} new stories "
        f"({report.parents_linked} continuing an earlier one), "
        f"{report.items_joined} joined existing stories"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
