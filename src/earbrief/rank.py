"""Stage 4: score the eligible stories and select an episode's (design section 7).

Pure functions of what the caller loaded, so offline replay can re-rank any past
day with different weights. Credibility is settled first, by
:func:`earbrief.eligibility.eligible`. Everything after that is about what makes
a good episode:

- **Score** each story on the section 7 formula. ``follow_up_bonus`` is 1 for a
  story whose parent the listener thumbed up (decision 0002, EAR-42; completions
  replace thumbs once the app player reports them). ``preference_adjustments`` are the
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

**Exploration** (EAR-B1, section 9): given ``explore``, a Thompson-ordered list
of topic arms (:mod:`earbrief.bandit`), and ``explore_slots``, the finished
selection gives up its lowest-ranked stories for the best eligible story in each
of the first topics on that list that it can air and does not already cover.
They go in at story position 4 onward and never last, so an episode of ``n``
stories has room for at most ``n - 4``; a slot no topic can fill keeps its
normal pick. Every episode policy still holds. Exploration picks are marked
``exploration`` and become ``segments.was_exploration``. A backfill (``keep``)
never explores: its stories replace a dropped one, whatever that one was.

**The lead** (EAR-43, decision 0003): the first story position goes to the most
important story that two or more independent outlets carry, so the opening segment has
something to say; see :func:`lead_first`. It reorders the picks and never changes
which are picked.

**No profile** is the normal case until the profile job exists, and the fallback
afterwards. The similarity weight is then shared out across the other terms
in proportion (section 9.0, point 7), follow_up included.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from earbrief import candidates
from earbrief.candidates import LeftOut
from earbrief.eligibility import MAX_ANALYSIS, Story, partition
from earbrief.preferences import Rule, adjust, excluding_rule, snake

log = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "ranking.yaml"
MIN_TOPICS = 3
#: The most stories one source may fill in an episode.
MAX_PER_SOURCE = 3
RECENCY_HALF_LIFE = dt.timedelta(hours=12)
#: Independent sources at which the corroboration term reaches its maximum.
FULL_CORROBORATION_SOURCES = 4
ANALYSIS = "analysis"
#: The first story position (1-based) an exploration pick may take.
EXPLORE_FROM = 4


@dataclass(frozen=True)
class Weights:
    similarity: float
    importance: float
    recency: float
    trust: float
    corroboration: float
    #: Zero when absent, so a ranking file written before EAR-42 scores as it did (EI-11).
    follow_up: float = 0.0

    def without_similarity(self) -> Weights:
        """These weights with similarity's share spread proportionally over the rest."""
        rest = self.importance + self.recency + self.trust + self.corroboration + self.follow_up
        scale = (rest + self.similarity) / rest
        return Weights(
            similarity=0.0,
            importance=self.importance * scale,
            recency=self.recency * scale,
            trust=self.trust * scale,
            corroboration=self.corroboration * scale,
            follow_up=self.follow_up * scale,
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
    #: The listener thumbed up this story's parent (decision 0002). Keyword-only so
    #: subclasses can add required fields after it.
    follow_up: bool = field(default=False, kw_only=True)

    @property
    def topic(self) -> str | None:
        return self.topics[0] if self.topics else None


@dataclass(frozen=True)
class Scored[C: Candidate]:
    story: C
    #: The story's own score, before MMR. This is ``segments.predicted_score``.
    score: float
    #: Picked to explore a topic arm, not on its score: ``segments.was_exploration``.
    exploration: bool = False


@dataclass(frozen=True)
class Selection[C: Candidate]:
    """What :func:`select_with_reasons` decided, and why for each story it left out."""

    picks: list[Scored[C]]
    #: Why each story that was not picked was not, by story id (see :mod:`earbrief.candidates`).
    #: A backfill leaves out the stories it was told to skip and the ones it keeps.
    left_out: dict[int, LeftOut]
    #: The score of every story given, picked or not, under the profile and rules.
    scores: dict[int, float]
    #: Each story's weighted terms and ``rules`` (see :func:`score_terms`), by story id.
    terms: dict[int, dict[str, float]] = field(default_factory=dict)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.sqrt(math.sumprod(a, a) * math.sumprod(b, b))
    return math.sumprod(a, b) / norm if norm else 0.0


def _parts(
    story: Candidate,
    config: RankConfig,
    *,
    newest: dt.datetime,
    profile: Sequence[float] | None,
    rules: Sequence[Rule],
) -> tuple[dict[str, float], float, float]:
    """The weighted terms, the rules adjustment and the final score: one code path.

    The total is summed in the order it always was, so scores are unchanged (EI-1).
    """
    weights = config.weights if profile is not None else config.weights.without_similarity()
    age = max(newest - story.last_seen_at, dt.timedelta())
    importance = weights.importance * (story.importance - 1) / 4
    recency = weights.recency * 0.5 ** (age / RECENCY_HALF_LIFE)
    trust = weights.trust * float(story.max_trust)
    corroboration = weights.corroboration * min(
        1.0,
        math.log1p(story.independent_source_count) / math.log1p(FULL_CORROBORATION_SOURCES),
    )
    follow_up = weights.follow_up * (1 if story.follow_up else 0)
    total = importance + recency + trust + corroboration + follow_up
    similarity = 0.0
    if profile is not None:
        similarity = weights.similarity * cosine(story.embedding, profile)
        total += similarity
    terms = {
        "similarity": similarity,
        "importance": importance,
        "recency": recency,
        "trust": trust,
        "corroboration": corroboration,
        "follow_up": follow_up,
    }
    final = adjust(total, story, rules)
    return terms, final - total, final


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
    return _parts(story, config, newest=newest, profile=profile, rules=rules)[2]


def score_terms(
    story: Candidate,
    config: RankConfig,
    *,
    newest: dt.datetime,
    profile: Sequence[float] | None = None,
    rules: Sequence[Rule] = (),
) -> dict[str, float]:
    """Each weighted term of :func:`score`, plus ``rules``, the adjustment the rules made.

    ``score == sum(terms.values())`` up to rounding (EAR-B30, docs/specs/segment-why.md).
    """
    terms, adjustment, _ = _parts(story, config, newest=newest, profile=profile, rules=rules)
    return {**terms, "rules": adjustment}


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
    explore: Sequence[str] = (),
    explore_slots: int = 0,
) -> list[Scored[C]]:
    """The episode's stories in running order, with their scores.

    :func:`select_with_reasons` without the reasons; see it for the arguments.
    """
    return select_with_reasons(
        stories,
        episode_date,
        target_seconds=target_seconds,
        limit=limit,
        config=config,
        profile=profile,
        rules=rules,
        keep=keep,
        skip=skip,
        explore=explore,
        explore_slots=explore_slots,
    ).picks


def select_with_reasons[C: Candidate](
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
    explore: Sequence[str] = (),
    explore_slots: int = 0,
) -> Selection[C]:
    """The episode's stories in running order, with their scores, and why the rest were left out.

    ``stories`` is every candidate, before the credibility rules. ``rules`` are
    the active preference rules. Equal stories keep the order given.

    **Backfill** (EAR-B17) passes ``keep``, stories already airing, which open
    the selection in the order given and count toward every episode policy, and
    ``skip``, the ids of stories that must not be picked (those already tried).
    What follows ``keep`` in the result is then the next-ranked eligible stories
    for the slots left, under the same source cap, analysis limit and topic floor.
    Scores are over the whole pool either way, so a story scores what it did in
    the first selection.

    ``explore`` is topic arms in Thompson order and ``explore_slots`` how many
    exploration picks the day wants (:mod:`earbrief.bandit`); see the module
    docstring for where they go. Ignored with ``keep``.

    **Reasons** (EAR-39): every story that is not picked comes back in
    ``left_out`` with the reason the code below gave it, in the order
    eligibility, preference, then selection: a source or analysis cap that blocked it
    while it outranked the pick, a pass-over for the topic floor, or simply not high enough.
    Nothing here changes what is selected.
    """
    everyone = list(stories)
    allowed, why_excluded = partition(everyone, episode_date)
    counts = Counter(why_excluded.values())
    log.info(
        "eligibility: %d eligible, %d excluded (%s)",
        len(allowed),
        counts.total(),
        " ".join(f"{reason}:{n}" for reason, n in sorted(counts.items())) or "none",
    )
    left_out: dict[int, LeftOut] = {
        story_id: candidates.from_exclusion(reason) for story_id, reason in why_excluded.items()
    }
    pool: list[C] = []
    for story in allowed:
        rule = excluding_rule(story, rules)
        if rule is None:
            pool.append(story)
        else:
            left_out[story.story_id] = LeftOut(
                candidates.PREFERENCE_EXCLUDE, {"rule": rule.describe()}
            )
    # Recency is measured from the newest story in the pool, so the stories left
    # out score on the same footing; an empty pool falls back to the whole window.
    newest = max((s.last_seen_at for s in pool or everyone), default=None)
    parts = (
        {
            s.story_id: _parts(s, config, newest=newest, profile=profile, rules=rules)
            for s in everyone
        }
        if newest is not None
        else {}
    )
    scores = {story_id: final for story_id, (_, _, final) in parts.items()}
    terms = {story_id: {**t, "rules": adj} for story_id, (t, adj, _) in parts.items()}
    if not pool:
        return Selection([], left_out, scores, terms)

    slots = min(limit, story_slots(target_seconds, config))
    kept = {s.story_id for s in keep}
    remaining = [s for s in pool if s.story_id not in kept and s.story_id not in skip]
    redundancy = dict.fromkeys(scores, 0.0)

    picks: list[Scored[C]] = []
    #: Stories that outranked the pick but were passed over to keep the topic floor.
    passed_over: set[int] = set()
    #: Stories a source or analysis cap blocked while they outranked the pick (first time only).
    capped: dict[int, LeftOut] = {}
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
        pick = None
        for candidate in ranked:
            if keeps_topic_goal(candidate):
                pick = candidate
                break
            passed_over.add(candidate.story_id)
        # What the caps skipped, recorded now: a story the cap blocked while it
        # outranked this pick (or any pick, when there is none).
        bar = relevance(pick) if pick is not None else -math.inf
        for blocked in remaining:
            if blocked.story_id in capped or relevance(blocked) <= bar:
                continue
            if per_source[blocked.source] >= MAX_PER_SOURCE:
                source = blocked.source
                capped[blocked.story_id] = LeftOut(candidates.SOURCE_CAP, {"source": source})
            elif blocked.claim_type == ANALYSIS and analysis >= MAX_ANALYSIS:
                capped[blocked.story_id] = LeftOut(candidates.ANALYSIS_CAP)
        if pick is None:
            break
        take(pick)
    chosen = {p.story.story_id for p in picks}

    if explore and explore_slots > 0 and not keep:
        picks = _with_exploration(picks, pool, scores, explore, explore_slots)
    if not keep:
        # A backfill's picks follow the stories already airing, whose order is settled.
        picks = lead_first(picks)

    aired = {p.story.story_id for p in picks}
    for story in pool:
        if story.story_id in aired or story.story_id in kept or story.story_id in skip:
            continue
        if story.story_id in chosen:  # displaced by an exploration pick
            reason = LeftOut(candidates.NOT_SELECTED)
        elif story.story_id in capped:
            reason = capped[story.story_id]
        elif story.story_id in passed_over:
            reason = LeftOut(candidates.TOPIC_FLOOR)
        else:
            reason = LeftOut(candidates.NOT_SELECTED)
        left_out[story.story_id] = reason

    log.info("rank: eligible by source: %s", _by_source(pool))
    log.info("rank: %d picks by source: %s", len(picks), _by_source(p.story for p in picks))
    if len(covered) < MIN_TOPICS:
        log.info("rank: only %d topics in %d picks on a thin day", len(covered), len(picks))
    return Selection(picks, left_out, scores, terms)


def _fits_policy(stories: Sequence[Candidate], topic_floor: int) -> bool:
    per_source = Counter(s.source for s in stories)
    return (
        sum(s.claim_type == ANALYSIS for s in stories) <= MAX_ANALYSIS
        and max(per_source.values(), default=0) <= MAX_PER_SOURCE
        and len({s.topic for s in stories if s.topic}) >= topic_floor
    )


def _with_exploration[C: Candidate](
    picks: list[Scored[C]],
    pool: Sequence[C],
    scores: Mapping[int, float],
    explore: Sequence[str],
    slots: int,
) -> list[Scored[C]]:
    """``picks`` with up to ``slots`` exploration picks at story position 4 onward.

    Walks ``explore`` in order. A topic the episode already covers, or one with
    no eligible story that keeps the episode policy, is passed over for the
    next. Each exploration pick displaces the lowest-ranked normal pick left,
    so the normal picks keep their running order and one of them stays last.
    """
    room = min(slots, len(picks) - EXPLORE_FROM)
    if room <= 0:
        return picks
    floor = min(MIN_TOPICS, len({p.story.topic for p in picks if p.story.topic}))
    used = {p.story.story_id for p in picks}
    explored: list[Scored[C]] = []
    for topic in explore:
        if len(explored) == room:
            break
        normal = [p.story for p in picks[: len(picks) - len(explored) - 1]]
        current = [*normal, *(e.story for e in explored)]
        if topic in {snake(s.topic) for s in current if s.topic}:
            continue
        candidates = sorted(
            (s for s in pool if s.story_id not in used and s.topic and snake(s.topic) == topic),
            key=lambda s: scores[s.story_id],
            reverse=True,
        )
        found = next((s for s in candidates if _fits_policy([*current, s], floor)), None)
        if found is None:
            continue
        explored.append(Scored(found, scores[found.story_id], exploration=True))
        used.add(found.story_id)
    if not explored:
        log.info("rank: no exploration topic could be aired today")
        return picks
    normal_picks = picks[: len(picks) - len(explored)]
    at = EXPLORE_FROM - 1
    log.info(
        "rank: exploring %s at story positions %d-%d",
        ", ".join(snake(e.story.topic or "") for e in explored),
        EXPLORE_FROM,
        EXPLORE_FROM + len(explored) - 1,
    )
    return [*normal_picks[:at], *explored, *normal_picks[at:]]


def lead_first[C: Candidate](picks: Sequence[Scored[C]]) -> list[Scored[C]]:
    """``picks`` with the lead in the first position (EAR-43, decision 0003).

    The lead is the non-exploration pick with the highest ``importance`` among those
    with two or more independent sources, ties broken by score and then by pick order;
    with no such pick it is the first pick, as before. Only the order changes: the
    other non-exploration picks keep their relative order and exploration picks keep
    their positions, so nothing is picked or dropped (EI-1).
    """
    normal = [i for i, p in enumerate(picks) if not p.exploration]
    corroborated = [i for i in normal if picks[i].story.independent_source_count >= 2]
    if not corroborated:
        return list(picks)
    lead = max(corroborated, key=lambda i: (picks[i].story.importance, picks[i].score, -i))
    order = [lead, *(i for i in normal if i != lead)]
    result = list(picks)
    for slot, i in zip(normal, order, strict=True):
        result[slot] = picks[i]
    return result


def _by_source(stories: Iterable[Candidate]) -> str:
    """``"name:count"`` pairs, most first, for the log."""
    counts = Counter(s.source for s in stories)
    return ", ".join(f"{name}:{n}" for name, n in counts.most_common()) or "none"
