"""Stage 4: score the eligible stories and select an episode's (design section 7).

Pure functions of what the caller loaded, so offline replay can re-rank any past
day with different weights. Credibility is settled first, by
:func:`earbrief.eligibility.eligible`. Everything after that is about what makes
a good episode:

- **Score** each story on the section 7 formula. ``follow_up_bonus`` needs
  listening data and arrives with it. ``preference_adjustments`` are the
  listener's typed rules (:mod:`earbrief.preferences`): an ``exclude`` rule takes
  a story out of the pool after the credibility rules, and ``multiply_score`` /
  ``add_score`` rules change its score, which is the one recorded.
- **Select** by maximal marginal relevance, so five angles on one event do not
  fill the show, until the estimated read time reaches the target.
- **Episode policy**, enforced during selection: at most one ``analysis`` story,
  at most :data:`MAX_PER_SOURCE` stories from any one source, and at least
  :data:`MIN_TOPICS` topics. A pick that would make the topic floor
  unreachable is passed over, however well it scores. A thin day that cannot
  reach the floor runs with the topics it has (section 11): a narrow episode
  beats no episode.

**Why the source cap.** The credibility rules let a single-source story through
only from a primary source (trust 0.90; every outlet is 0.80), so on a day with
few multi-source stories a prolific primary feed is most of the pool, and its
higher trust term ranks it first as well. MMR alone does not stop that: it
penalises stories that say the same thing, not stories from the same feed.
EAR-34's live run, on a sample with only three multi-source stories, aired six
Formula 1 stories of seven that way. A source that fills its quota is passed over, like an
analysis story after the first; a day that only one source covers runs short.

**No profile** is the normal case until the profile job exists, and the fallback
afterwards. The similarity weight is then shared out across the other four terms
in proportion (section 9.0, point 7).
"""

from __future__ import annotations

import datetime as dt
import logging
import math
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from earbrief.eligibility import MAX_ANALYSIS, Story, eligible
from earbrief.preferences import Rule, adjust, excluded

log = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "ranking.yaml"
MIN_TOPICS = 3
#: The most stories one source may fill in an episode.
MAX_PER_SOURCE = 3
RECENCY_HALF_LIFE = dt.timedelta(hours=12)
#: Independent sources at which the corroboration term reaches its maximum.
FULL_CORROBORATION_SOURCES = 4
ANALYSIS = "analysis"


@dataclass(frozen=True)
class Weights:
    similarity: float
    importance: float
    recency: float
    trust: float
    corroboration: float

    def without_similarity(self) -> Weights:
        """These weights with similarity's share spread proportionally over the rest."""
        rest = self.importance + self.recency + self.trust + self.corroboration
        scale = (rest + self.similarity) / rest
        return Weights(
            similarity=0.0,
            importance=self.importance * scale,
            recency=self.recency * scale,
            trust=self.trust * scale,
            corroboration=self.corroboration * scale,
        )


@dataclass(frozen=True)
class RankConfig:
    weights: Weights
    #: λ in the MMR formula: 1 is pure score, 0 is pure diversity.
    mmr_lambda: float
    #: Estimated read time of one story segment.
    seconds_per_story: int
    #: Estimated read time of the open and the sign-off together.
    open_signoff_seconds: int


def load_config(path: Path = DEFAULT_PATH) -> RankConfig:
    """The ranking settings in ``path``. A missing or misspelled key raises."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return RankConfig(**{**raw, "weights": Weights(**raw["weights"])})


@dataclass(frozen=True)
class Candidate(Story):
    """What ranking needs to know about a story, beyond the credibility rules."""

    importance: int
    embedding: Sequence[float]
    #: The canonical item's topics, the first being the story's main one.
    topics: Sequence[str]
    #: The canonical item's entities, ``{"name", "type"}`` each. Rules match on them.
    entities: Sequence[Mapping[str, str]]
    #: The name of the canonical item's source, which the per-source cap counts.
    source: str

    @property
    def topic(self) -> str | None:
        return self.topics[0] if self.topics else None


@dataclass(frozen=True)
class Scored[C: Candidate]:
    story: C
    #: The story's own score, before MMR. This is ``segments.predicted_score``.
    score: float


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.sqrt(math.sumprod(a, a) * math.sumprod(b, b))
    return math.sumprod(a, b) / norm if norm else 0.0


def score(
    story: Candidate,
    config: RankConfig,
    *,
    newest: dt.datetime,
    profile: Sequence[float] | None = None,
    rules: Sequence[Rule] = (),
) -> float:
    """The section 7 score, with the preference rules applied last.

    Recency is measured back from ``newest``.

    ``newest`` is the latest story in the pool rather than the clock, so a replay
    of a past day scores it exactly as that day did, whatever time the run starts.
    ``last_seen_at`` is the story's latest publication time, and is never null.
    """
    weights = config.weights if profile is not None else config.weights.without_similarity()
    age = max(newest - story.last_seen_at, dt.timedelta())
    total = (
        weights.importance * (story.importance - 1) / 4
        + weights.recency * 0.5 ** (age / RECENCY_HALF_LIFE)
        + weights.trust * float(story.max_trust)
        + weights.corroboration
        * min(
            1.0,
            math.log1p(story.independent_source_count) / math.log1p(FULL_CORROBORATION_SOURCES),
        )
    )
    if profile is not None:
        total += weights.similarity * cosine(story.embedding, profile)
    return adjust(total, story, rules)


def story_slots(target_seconds: int, config: RankConfig) -> int:
    """How many story segments fit the target read time. Always at least one."""
    return max(1, (target_seconds - config.open_signoff_seconds) // config.seconds_per_story)


def _reachable_topics(
    remaining: Iterable[Candidate], covered: Collection[str], analysis: int, slots: int
) -> int:
    """The most topics an episode can end up with from this point.

    Any one uncovered topic needs one slot. A topic only ``analysis`` stories
    carry also needs one of the analysis slots left.
    """
    uncovered: set[str] = set()
    without_analysis: set[str] = set()
    for story in remaining:
        if story.topic is None or story.topic in covered:
            continue
        uncovered.add(story.topic)
        if story.claim_type != ANALYSIS:
            without_analysis.add(story.topic)
    analysis_only = len(uncovered) - len(without_analysis)
    new = len(without_analysis) + min(analysis_only, MAX_ANALYSIS - analysis)
    return len(covered) + min(new, slots)


def select[C: Candidate](
    stories: Iterable[C],
    episode_date: dt.date,
    *,
    target_seconds: int,
    limit: int,
    config: RankConfig,
    profile: Sequence[float] | None = None,
    rules: Sequence[Rule] = (),
    keep: Sequence[C] = (),
    skip: Collection[int] = (),
) -> list[Scored[C]]:
    """The episode's stories in running order, with their scores.

    ``stories`` is every candidate, before the credibility rules. ``rules`` are
    the active preference rules. Equal stories keep the order given.

    **Backfill** (EAR-B17) passes ``keep``, stories already airing, which open
    the selection in the order given and count toward every episode policy, and
    ``skip``, the ids of stories that must not be picked (those already tried).
    What follows ``keep`` in the result is then the next-ranked eligible stories
    for the slots left, under the same source cap, analysis limit and topic floor.
    Scores are over the whole pool either way, so a story scores what it did in
    the first selection.
    """
    pool = [s for s in eligible(stories, episode_date) if not excluded(s, rules)]
    if not pool:
        return []

    slots = min(limit, story_slots(target_seconds, config))
    newest = max(s.last_seen_at for s in pool)
    scores = {
        s.story_id: score(s, config, newest=newest, profile=profile, rules=rules) for s in pool
    }
    kept = {s.story_id for s in keep}
    remaining = [s for s in pool if s.story_id not in kept and s.story_id not in skip]
    redundancy = dict.fromkeys(scores, 0.0)

    picks: list[Scored[C]] = []
    covered: set[str] = set()
    analysis = 0
    per_source: Counter[str] = Counter()

    def take(pick: C) -> None:
        nonlocal analysis
        picks.append(Scored(pick, scores.get(pick.story_id, 0.0)))
        if pick in remaining:
            remaining.remove(pick)
        if pick.topic:
            covered.add(pick.topic)
        analysis += pick.claim_type == ANALYSIS
        per_source[pick.source] += 1
        for story in remaining:
            redundancy[story.story_id] = max(
                redundancy[story.story_id], cosine(story.embedding, pick.embedding)
            )

    for story in keep:
        take(story)
    goal = min(MIN_TOPICS, _reachable_topics(remaining, covered, analysis, slots - len(picks)))

    def relevance(story: C) -> float:
        lam = config.mmr_lambda
        return lam * scores[story.story_id] - (1 - lam) * redundancy[story.story_id]

    def keeps_topic_goal(story: C) -> bool:
        after = covered | ({story.topic} if story.topic else set())
        # A pick that fills its source's quota takes that source's other stories too.
        quota = per_source + Counter([story.source])
        return (
            len(after) >= goal
            or _reachable_topics(
                (
                    s
                    for s in remaining
                    if s.story_id != story.story_id and quota[s.source] < MAX_PER_SOURCE
                ),
                after,
                analysis + (story.claim_type == ANALYSIS),
                slots - len(picks) - 1,
            )
            >= goal
        )

    while len(picks) < slots:
        allowed = (
            s
            for s in remaining
            if (s.claim_type != ANALYSIS or analysis < MAX_ANALYSIS)
            and per_source[s.source] < MAX_PER_SOURCE
        )
        ranked = sorted(allowed, key=relevance, reverse=True)
        pick = next((s for s in ranked if keeps_topic_goal(s)), None)
        if pick is None:
            break
        take(pick)

    log.info("rank: eligible by source: %s", _by_source(pool))
    log.info("rank: %d picks by source: %s", len(picks), _by_source(p.story for p in picks))
    if len(covered) < MIN_TOPICS:
        log.info("rank: only %d topics in %d picks on a thin day", len(covered), len(picks))
    return picks


def _by_source(stories: Iterable[Candidate]) -> str:
    """``"name:count"`` pairs, most first, for the log."""
    counts = Counter(s.source for s in stories)
    return ", ".join(f"{name}:{n}" for name, n in counts.most_common()) or "none"
