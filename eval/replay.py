"""Offline replay: re-rank past days with candidate weights and score them against thumbs.

    uv run python -m eval.replay --from 2026-12-01 --to 2026-12-31 \\
        --weights configs/candidate.yaml

For every episode in the window that rendered, the day's candidate pool is rebuilt
(``raw_items`` is immutable, so the stories it clustered into are still there),
and four rankers order it and pick a slate:

- **candidate**: :mod:`earbrief.rank` with the weights file given. It orders the
  pool by the section 7 score and picks its slate with :func:`earbrief.rank.select`,
  under the episode policy, with exploration off (``explore=()``).
- **recency**: newest ``last_seen_at`` first.
- **importance**: the canonical item's ``importance``, then recency: the order
  :func:`earbrief.script.load_candidates` returns, which is what v0 aired.
- **random**: a shuffle seeded on ``--seed`` and the date, so a re-run prints the
  same numbers.

A baseline's slate is its first ``k`` stories, ``k`` being how many the day aired
on score. Every ranker sees the same pool: the credibility rules and that day's
typed ``exclude`` rules have already taken their stories out.

**The metrics**, averaged over days:

- **nDCG** against the thumbs (EAR-25, thumbs-first): up is relevant (gain 1),
  down is not (gain 0), and an unrated story is left out of both the ranking and
  the ideal. Thumbs exist only for stories that aired, so this scores how a
  ranker orders *the shipped slate*, not the whole pool, and the report says so.
  A day with no thumbs up has no ideal ordering and is not counted.
- **overlap**: the share of the day's aired stories that the ranker's slate also
  holds.
- **topics**: distinct main topics in the slate.

**Exploration segments** (``segments.was_exploration``) are left out of all three:
those stories aired because :mod:`earbrief.bandit` sampled their topic, not on
their score, so a thumb on one says how the arm did, not how the ranking did.
They are counted separately in the report.

**Leakage.** Each day is ranked with what was known at its run (05:00 New York
time): the profile is rebuilt from the seed and the thumbs given before then
(:func:`profile_as_of`), and the typed rules are the submissions made before then.

**What cannot be rebuilt** and is read as it is now: a story's clustering
(its source counts and ``last_seen_at`` may have grown after the day), the seed
vector (a later setup replaces it, and ``seeded_at`` with it, so earlier days
then replay without a seed), and each rule's ``active`` flag. The bandit's arm
posteriors are not versioned either, which is one more reason the replay leaves
exploration out rather than trying to redraw it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import random
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import preferences
from earbrief import profile as profiles
from earbrief.db import database_url, display_database_url
from earbrief.eligibility import eligible
from earbrief.preferences import Rule, excluded
from earbrief.rank import Candidate, RankConfig, load_config, score, select
from earbrief.script import load_candidates, load_stories

#: When the daily run starts: the profile and rules it saw are those from before this.
RUN_TIME = dt.time(5, 0)
RUN_ZONE = ZoneInfo("America/New_York")
#: Episodes whose stories could have been heard, and so thumbed.
AIRED_STATUSES = ("rendered", "published")
SHIPPED_SLATE_NOTE = (
    "nDCG ranks only the shipped slate: thumbs exist only for stories that aired, "
    "so it says how each ranker orders those, not how it ranks the whole pool."
)


# ── What a day is ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Aired:
    """One story segment an episode aired."""

    story_id: int
    #: The thumb: 1 up, -1 down, None unrated.
    rating: int | None = None
    exploration: bool = False


@dataclass(frozen=True)
class Day:
    """Everything a replay needs about one past episode."""

    episode_date: dt.date
    #: The day's pool, before the credibility rules.
    candidates: Sequence[Candidate]
    #: The story segments that aired, in running order.
    aired: Sequence[Aired]
    #: The profile vector at the day's run, or None.
    profile: Sequence[float] | None = None
    #: The active typed rules at the day's run.
    rules: Sequence[Rule] = ()

    @property
    def shipped(self) -> list[Aired]:
        """What aired on score: every story segment except the exploration picks."""
        return [a for a in self.aired if not a.exploration]

    def pool(self) -> list[Candidate]:
        """The stories any ranker may pick: eligible, and not excluded by a typed rule."""
        return [
            s for s in eligible(self.candidates, self.episode_date) if not excluded(s, self.rules)
        ]


# ── Rankers ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Ranked:
    #: The whole pool, best first.
    order: list[Candidate]
    #: The stories the ranker would air.
    slate: list[Candidate]


#: Ranks ``day``'s pool and picks a slate of ``k`` stories.
Ranker = Callable[[Day, list[Candidate], int], Ranked]


def candidate_ranker(config: RankConfig) -> Ranker:
    """:mod:`earbrief.rank` under ``config``, with exploration off."""

    def rank(day: Day, pool: list[Candidate], k: int) -> Ranked:
        newest = max(s.last_seen_at for s in pool)
        scores = {
            s.story_id: score(s, config, newest=newest, profile=day.profile, rules=day.rules)
            for s in pool
        }
        order = sorted(pool, key=lambda s: scores[s.story_id], reverse=True)
        picks = select(
            day.candidates,
            day.episode_date,
            # Exactly k slots: the read-time estimate is not what is being replayed.
            target_seconds=config.open_signoff_seconds + k * config.seconds_per_story,
            limit=k,
            config=config,
            profile=day.profile,
            rules=day.rules,
            explore=(),
        )
        return Ranked(order, [p.story for p in picks])

    return rank


def _top_k(key: Callable[[Candidate], tuple]) -> Ranker:
    def rank(day: Day, pool: list[Candidate], k: int) -> Ranked:
        order = sorted(pool, key=key, reverse=True)
        return Ranked(order, order[:k])

    return rank


recency_ranker = _top_k(lambda s: (s.last_seen_at, s.story_id))
importance_ranker = _top_k(lambda s: (s.importance, s.last_seen_at, s.story_id))


def random_ranker(seed: int) -> Ranker:
    """A shuffle that depends only on ``seed`` and the date."""

    def rank(day: Day, pool: list[Candidate], k: int) -> Ranked:
        order = list(pool)
        random.Random(f"{seed}:{day.episode_date.isoformat()}").shuffle(order)
        return Ranked(order, order[:k])

    return rank


# ── Metrics ────────────────────────────────────────────────────────────────


def dcg(gains: Sequence[float]) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg(order: Sequence[int], relevance: Mapping[int, int]) -> float | None:
    """nDCG of ``order`` over the stories in ``relevance``; the rest are left out.

    None when no story is relevant, as there is then no ideal to compare with.
    """
    ideal = dcg(sorted(relevance.values(), reverse=True))
    if ideal == 0:
        return None
    return dcg([relevance[i] for i in order if i in relevance]) / ideal


def overlap(slate: Sequence[Candidate], shipped: Sequence[int]) -> float | None:
    """The share of ``shipped`` that ``slate`` holds. None if nothing shipped."""
    if not shipped:
        return None
    return len({s.story_id for s in slate} & set(shipped)) / len(set(shipped))


def topics(slate: Sequence[Candidate]) -> int:
    return len({s.topic for s in slate if s.topic})


# ── The replay ─────────────────────────────────────────────────────────────


@dataclass
class Scores:
    ndcg: list[float] = field(default_factory=list)
    overlap: list[float] = field(default_factory=list)
    topics: list[int] = field(default_factory=list)


@dataclass
class Report:
    days: int = 0
    #: Thumbs on stories that aired on score, and in the replayed pool.
    rated: int = 0
    #: Thumbs on exploration segments, left out.
    exploration_rated: int = 0
    #: Thumbs on stories the rebuilt pool no longer holds (or no longer allows).
    rated_missing: int = 0
    #: Days the rebuilt pool was empty, so nothing could be ranked.
    empty_days: int = 0
    rankers: dict[str, Scores] = field(default_factory=dict)


def replay(days: Sequence[Day], rankers: Mapping[str, Ranker]) -> Report:
    report = Report(rankers={name: Scores() for name in rankers})
    for day in days:
        report.days += 1
        report.exploration_rated += sum(a.rating is not None for a in day.aired if a.exploration)
        pool = day.pool()
        in_pool = {s.story_id for s in pool}
        shipped = day.shipped
        rated = {a.story_id: a.rating for a in shipped if a.rating is not None}
        relevance = {sid: int(r > 0) for sid, r in rated.items() if sid in in_pool}
        report.rated += len(relevance)
        report.rated_missing += len(rated) - len(relevance)
        if not pool:
            report.empty_days += 1
            continue
        k = len(shipped)
        for name, rank in rankers.items():
            ranked = rank(day, pool, k)
            scores = report.rankers[name]
            if (n := ndcg([s.story_id for s in ranked.order], relevance)) is not None:
                scores.ndcg.append(n)
            if (o := overlap(ranked.slate, [a.story_id for a in shipped])) is not None:
                scores.overlap.append(o)
            if ranked.slate:
                scores.topics.append(topics(ranked.slate))
    return report


def _mean(values: Sequence[float], fmt: str) -> str:
    return format(fmean(values), fmt) if values else "n/a"


def render(report: Report, start: dt.date, end: dt.date, weights: Path) -> str:
    lines = [
        f"replay {start} to {end}, candidate weights {weights}",
        f"{report.days} episodes; {report.rated} rated stories scored; "
        f"{report.exploration_rated} exploration ratings left out; "
        f"{report.rated_missing} rated stories no longer in the rebuilt pool"
        + (f"; {report.empty_days} days with an empty pool" if report.empty_days else ""),
        SHIPPED_SLATE_NOTE,
        "",
        f"{'ranker':<12} {'nDCG':>6} {'days':>5} {'overlap':>8} {'topics':>7}",
    ]
    for name, s in report.rankers.items():
        lines.append(
            f"{name:<12} {_mean(s.ndcg, '.3f'):>6} {len(s.ndcg):>5} "
            f"{_mean(s.overlap, '.0%'):>8} {_mean(s.topics, '.1f'):>7}"
        )
    return "\n".join(lines)


# ── Loading past days ──────────────────────────────────────────────────────


_EPISODES = text("""
    SELECT id, episode_date FROM episodes
    WHERE listener_id = 1 AND episode_date BETWEEN :start AND :end
      AND status = ANY(:statuses)
    ORDER BY episode_date
""")

_AIRED = text("""
    SELECT s.story_id, s.was_exploration, g.rating
    FROM segments s
    LEFT JOIN segment_ratings g ON g.segment_id = s.id
    WHERE s.episode_id = :episode_id AND s.kind = 'story' AND s.story_id IS NOT NULL
    ORDER BY s.position
""")


def run_started(episode_date: dt.date) -> dt.datetime:
    """When ``episode_date``'s daily run started."""
    return dt.datetime.combine(episode_date, RUN_TIME, RUN_ZONE)


def profile_as_of(
    seed: profiles.Profile | None, ratings: Sequence[profiles.Rating], cutoff: dt.datetime
) -> list[float] | None:
    """The profile the nightly update would have left before ``cutoff``.

    The seed counts if setup ran before then. The learned part is the thumbs
    given before then, decayed back from then, and the seed fades against how
    many there were, exactly as :func:`earbrief.profile.update` does at night.
    """
    seed_vector = (
        seed.seed_embedding
        if seed is not None and seed.seeded_at is not None and seed.seeded_at < cutoff
        else None
    )
    before = [r for r in ratings if r.rated_at < cutoff]
    return profiles.blend(seed_vector, profiles.learned_vector(before, cutoff), len(before))


def rules_as_of(submissions: Sequence[preferences.Submission], cutoff: dt.datetime) -> list[Rule]:
    """The active rules typed before ``cutoff``, oldest submission first."""
    return [
        rule
        for sub in sorted(submissions, key=lambda s: (s.created_at, s.id))
        if sub.created_at < cutoff
        for _, rule in sub.rules
        if rule.active
    ]


def load_days(conn: Connection, start: dt.date, end: dt.date) -> list[Day]:
    """Every episode from ``start`` to ``end`` that rendered, as a :class:`Day`."""
    seed = profiles.load(conn)
    ratings = profiles.ratings(conn)
    submissions = preferences.submissions(conn)
    days = []
    for episode in conn.execute(
        _EPISODES, {"start": start, "end": end, "statuses": list(AIRED_STATUSES)}
    ).mappings():
        date = episode["episode_date"]
        aired = [
            Aired(row["story_id"], row["rating"], row["was_exploration"])
            for row in conn.execute(_AIRED, {"episode_id": episode["id"]}).mappings()
        ]
        cutoff = run_started(date)
        candidates = load_candidates(conn, date, rated_before=cutoff)
        # A story that aired can have moved out of the window since (a later item
        # joined its cluster); it was in that day's pool, so it goes back in.
        have = {c.story_id for c in candidates}
        candidates += load_stories(
            conn, {a.story_id for a in aired} - have, date, rated_before=cutoff
        )
        days.append(
            Day(
                episode_date=date,
                candidates=candidates,
                aired=aired,
                profile=profile_as_of(seed, ratings, cutoff),
                rules=rules_as_of(submissions, cutoff),
            )
        )
    return days


# ── Command ────────────────────────────────────────────────────────────────


@contextmanager
def _connect() -> Iterator[Connection]:
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.connect() as conn:
            yield conn
    finally:
        engine.dispose()


def rankers(config: RankConfig, seed: int) -> dict[str, Ranker]:
    return {
        "candidate": candidate_ranker(config),
        "recency": recency_ranker,
        "importance": importance_ranker,
        "random": random_ranker(seed),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m eval.replay",
        description="Re-rank past episodes with candidate weights and score them against thumbs.",
    )
    parser.add_argument("--from", dest="start", type=dt.date.fromisoformat, required=True)
    parser.add_argument("--to", dest="end", type=dt.date.fromisoformat, required=True)
    parser.add_argument(
        "--weights", type=Path, required=True, help="a ranking config, as config/ranking.yaml"
    )
    parser.add_argument("--seed", type=int, default=0, help="the random baseline's seed")
    args = parser.parse_args(argv)
    if args.end < args.start:
        parser.error("--to is before --from")
    config = load_config(args.weights)
    try:
        with _connect() as conn:
            days = load_days(conn, args.start, args.end)
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    if not days:
        print(f"no rendered episodes from {args.start} to {args.end}", file=sys.stderr)
        return 1
    print(render(replay(days, rankers(config, args.seed)), args.start, args.end, args.weights))
    return 0


if __name__ == "__main__":
    sys.exit(main())
