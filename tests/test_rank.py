"""Stage 4: the score, MMR selection and the episode policy. No database."""

from __future__ import annotations

import datetime as dt
import logging
import math
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from earbrief.grounding import MAX_BUDGET_SECONDS, MIN_BUDGET_SECONDS
from earbrief.rank import (
    MAX_PER_SOURCE,
    MIN_TOPICS,
    Candidate,
    Scored,
    Weights,
    cosine,
    lead_first,
    load_config,
    score,
    select,
    story_slots,
)
from earbrief.script import MAX_SEGMENTS

DAY = dt.date(2026, 11, 8)
NOON = dt.datetime(2026, 11, 8, 12, tzinfo=dt.UTC)
CONFIG = load_config()
#: Exactly seven story slots.
TARGET = CONFIG.open_signoff_seconds + 7 * CONFIG.seconds_per_story


def unit(axis: int, size: int = 64) -> list[float]:
    return [1.0 if i == axis else 0.0 for i in range(size)]


def story(
    story_id: int,
    *,
    topic: str | None = None,
    claim_type: str = "reported_fact",
    importance: int = 3,
    trust: str = "0.90",
    sources: int = 2,
    seen: dt.datetime = NOON,
    embedding: list[float] | None = None,
    source: str | None = None,
) -> Candidate:
    """A story on its own topic and axis, so by default nothing is redundant."""
    return Candidate(
        story_id=story_id,
        claim_type=claim_type,
        independent_source_count=sources,
        max_trust=Decimal(trust),
        parent_story_id=None,
        last_seen_at=seen,
        last_aired_on=None,
        importance=importance,
        embedding=embedding if embedding is not None else unit(story_id),
        topics=[topic or f"topic_{story_id}"],
        entities=[],
        source=source or f"source_{story_id}",
    )


def pick(stories: list[Candidate], target: int = TARGET, limit: int = 7) -> list[Candidate]:
    chosen = select(stories, DAY, target_seconds=target, limit=limit, config=CONFIG)
    return [c.story for c in chosen]


def ids(stories: list[Candidate], **kwargs: int) -> list[int]:
    return [s.story_id for s in pick(stories, **kwargs)]


# ── Config ─────────────────────────────────────────────────────────────────


def test_the_shipped_config_is_section_7() -> None:
    assert CONFIG.weights == Weights(0.30, 0.20, 0.15, 0.15, 0.10, 0.10)
    assert CONFIG.mmr_lambda == 0.7


def test_a_misspelled_weight_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text(
        "weights: {similarity: 1, importance: 1, recency: 1, trust: 1, corroboratoin: 1}\n"
        "mmr_lambda: 0.7\nseconds_per_story: 55\nopen_signoff_seconds: 25\n"
    )

    with pytest.raises(TypeError):
        load_config(path)


def test_swapping_the_config_changes_the_selection(tmp_path: Path) -> None:
    important = story(1, importance=5, trust="0.85")
    trusted = story(2, importance=1, trust="1.00")
    path = tmp_path / "candidate.yaml"
    path.write_text(
        "weights: {similarity: 0, importance: 0, recency: 0, trust: 1, corroboration: 0}\n"
        "mmr_lambda: 0.7\nseconds_per_story: 55\nopen_signoff_seconds: 25\n"
    )

    swapped = select(
        [important, trusted], DAY, target_seconds=TARGET, limit=1, config=load_config(path)
    )

    assert ids([important, trusted], limit=1) == [1]
    assert [c.story.story_id for c in swapped] == [2]


# ── Score ──────────────────────────────────────────────────────────────────


def test_a_null_profile_redistributes_the_similarity_weight_proportionally() -> None:
    weights = CONFIG.weights.without_similarity()

    assert weights.similarity == 0
    assert weights.importance == pytest.approx(0.20 / 0.70)
    assert weights.recency == pytest.approx(0.15 / 0.70)
    assert weights.trust == pytest.approx(0.15 / 0.70)
    assert weights.corroboration == pytest.approx(0.10 / 0.70)
    assert weights.follow_up == pytest.approx(0.10 / 0.70)
    original = CONFIG.weights
    assert sum(
        (
            weights.importance,
            weights.recency,
            weights.trust,
            weights.corroboration,
            weights.follow_up,
        )
    ) == pytest.approx(
        original.similarity + original.importance + original.recency + original.trust
        + original.corroboration + original.follow_up
    )  # fmt: skip


def test_the_null_profile_score_uses_the_redistributed_weights() -> None:
    subject = story(1, importance=5, trust="0.80", sources=4)

    # Newest story, so recency is 1; four sources is full corroboration.
    expected = (0.20 + 0.15 + 0.15 * 0.80 + 0.10) / 0.70
    assert score(subject, CONFIG, newest=NOON) == pytest.approx(expected)


def test_the_follow_up_bonus_is_its_weight_with_a_profile() -> None:
    plain = story(1, embedding=unit(1))
    follow = replace(plain, follow_up=True)

    gain = score(follow, CONFIG, newest=NOON, profile=unit(2)) - score(
        plain, CONFIG, newest=NOON, profile=unit(2)
    )

    assert gain == pytest.approx(0.10)


def test_the_follow_up_bonus_is_scaled_like_the_other_terms_without_a_profile() -> None:
    plain = story(1)
    follow = replace(plain, follow_up=True)

    gain = score(follow, CONFIG, newest=NOON) - score(plain, CONFIG, newest=NOON)

    assert gain == pytest.approx(0.10 / 0.70)


def test_a_ranking_file_without_follow_up_loads_with_weight_zero_and_scores_as_before(
    tmp_path: Path,
) -> None:
    path = tmp_path / "old.yaml"
    path.write_text(
        "weights: {similarity: 0.30, importance: 0.20, recency: 0.15, trust: 0.15,"
        " corroboration: 0.10}\n"
        "mmr_lambda: 0.7\nseconds_per_story: 55\nopen_signoff_seconds: 25\n"
    )

    old = load_config(path)
    subject = replace(story(1, importance=5, trust="0.80", sources=4), follow_up=True)

    assert old.weights.follow_up == 0.0
    assert old.weights.without_similarity().importance == pytest.approx(0.30)
    assert score(subject, old, newest=NOON) == pytest.approx(
        0.30 * 1 + 0.225 * 1 + 0.225 * 0.80 + 0.15 * 1
    )
    assert score(subject, old, newest=NOON, profile=unit(1)) == score(
        replace(subject, follow_up=False), old, newest=NOON, profile=unit(1)
    )


def test_with_a_profile_similarity_counts_at_its_own_weight() -> None:
    subject = story(1, importance=1, trust="0.00", sources=4, embedding=unit(1))

    expected = 0.30 * 1 + 0.15 * 1 + 0.10 * 1  # similarity, recency, corroboration
    assert score(subject, CONFIG, newest=NOON, profile=unit(1)) == pytest.approx(expected)


def test_recency_halves_every_twelve_hours() -> None:
    fresh = story(1, seen=NOON)
    stale = story(2, seen=NOON - dt.timedelta(hours=12))
    weight = CONFIG.weights.without_similarity().recency

    difference = score(fresh, CONFIG, newest=NOON) - score(stale, CONFIG, newest=NOON)

    assert difference == pytest.approx(weight * 0.5)


def test_corroboration_is_capped_past_four_sources() -> None:
    assert score(story(1, sources=9), CONFIG, newest=NOON) == pytest.approx(
        score(story(1, sources=4), CONFIG, newest=NOON)
    )


def test_cosine_of_a_zero_vector_is_zero() -> None:
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert math.isclose(cosine([1.0, 0.0], [1.0, 0.0]), 1.0)


# ── Selection ──────────────────────────────────────────────────────────────


def test_the_profile_changes_what_is_picked_first() -> None:
    stories = [story(1, importance=4), story(2, importance=3)]

    chosen = select(stories, DAY, target_seconds=TARGET, limit=1, config=CONFIG, profile=unit(2))

    assert chosen[0].story.story_id == 2


def test_mmr_passes_over_a_near_duplicate_for_something_different() -> None:
    same = unit(1)
    stories = [
        story(1, importance=5, embedding=same),
        story(2, importance=5, embedding=same),
        story(3, importance=1),
    ]

    assert ids(stories, limit=2) == [1, 3]


def test_equal_stories_keep_the_order_given() -> None:
    assert ids([story(3), story(1), story(2)], limit=2) == [3, 1]


def test_the_recorded_score_is_the_story_score_not_the_mmr_value() -> None:
    same = unit(1)
    stories = [story(1, importance=5, embedding=same), story(2, importance=4, embedding=same)]

    chosen = select(stories, DAY, target_seconds=TARGET, limit=7, config=CONFIG)

    assert chosen[1].story.story_id == 2
    assert chosen[1].score == pytest.approx(score(stories[1], CONFIG, newest=NOON))


def test_ineligible_stories_are_never_picked() -> None:
    rumour = story(1, claim_type="speculation", importance=5)
    lone_outlet = story(2, sources=1, trust="0.80", importance=5)

    assert ids([rumour, lone_outlet, story(3, importance=1)]) == [3]


def test_no_eligible_story_selects_nothing() -> None:
    assert ids([story(1, claim_type="speculation")]) == []


# ── Read time ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("spare", "slots"),
    [(-1, 2), (0, 3), (CONFIG.seconds_per_story - 1, 3), (CONFIG.seconds_per_story, 4)],
)
def test_selection_stops_at_the_target_read_time(spare: int, slots: int) -> None:
    target = CONFIG.open_signoff_seconds + 3 * CONFIG.seconds_per_story + spare
    stories = [story(i) for i in range(10)]

    assert len(pick(stories, target=target, limit=10)) == slots


def test_the_segment_limit_applies_when_the_target_would_allow_more() -> None:
    assert len(pick([story(i) for i in range(10)], target=10_000, limit=7)) == 7


def test_a_tiny_target_still_gets_one_story() -> None:
    assert story_slots(1, CONFIG) == 1


def test_the_default_420_seconds_picks_six_stories() -> None:
    # Six stories of about 65 s real audio plus a 15-20 s open and signoff land
    # near 410 s. Seven, the count at 55 s a story, ran 472 s (112%) on
    # 2026-11-15 (EAR-B17).
    assert story_slots(420, CONFIG) == 6
    assert len(pick([story(i) for i in range(10)], target=420, limit=MAX_SEGMENTS)) == 6


def test_a_story_slot_is_no_shorter_than_grounding_lets_a_segment_be() -> None:
    # Grounding rejects a segment that reads under MIN_BUDGET_SECONDS, so a slot
    # sized below it would overfill the episode before a word is written.
    assert MIN_BUDGET_SECONDS <= CONFIG.seconds_per_story <= MAX_BUDGET_SECONDS


# ── Episode policy ─────────────────────────────────────────────────────────


def test_never_more_than_one_analysis_however_well_they_score() -> None:
    stories = [story(i, claim_type="analysis", importance=5) for i in range(5)]
    stories += [story(i, importance=1) for i in range(5, 10)]

    chosen = pick(stories)

    assert sum(s.claim_type == "analysis" for s in chosen) == 1
    assert chosen[0].story_id == 0


def test_an_excluded_analysis_does_not_use_up_the_cap() -> None:
    excluded = story(1, claim_type="analysis", sources=1, trust="0.80", importance=5)
    kept = story(2, claim_type="analysis")

    assert ids([excluded, kept]) == [2]


def test_no_source_fills_more_than_three_slots_however_well_it_scores() -> None:
    """EAR-34's live run: one primary source's single-source stories crowded out the rest."""
    f1 = [story(i, source="Formula 1", sources=1, importance=5) for i in range(6)]
    others = [story(i, importance=1) for i in range(6, 12)]

    chosen = pick([*f1, *others])

    assert MAX_PER_SOURCE == 3
    assert len(chosen) == 7
    assert sum(s.source == "Formula 1" for s in chosen) == MAX_PER_SOURCE
    # The multi-source story leads (EAR-43); the three Formula 1 stories follow it in order.
    assert chosen[0].source != "Formula 1"
    assert [s.source for s in chosen[1 : MAX_PER_SOURCE + 1]] == ["Formula 1"] * MAX_PER_SOURCE


def test_a_day_one_source_covers_runs_short_rather_than_breaking_the_cap() -> None:
    stories = [story(i, source="Formula 1") for i in range(6)] + [story(6, source="BBC")]

    chosen = pick(stories)

    assert [s.source for s in chosen].count("Formula 1") == MAX_PER_SOURCE
    assert len(chosen) == MAX_PER_SOURCE + 1


def test_a_source_quota_is_not_spent_where_it_would_lose_a_topic() -> None:
    """Courts only comes from source A, so A's third slot must be kept for it."""
    stories = [
        story(1, topic="soccer", source="A", importance=5),
        story(2, topic="soccer", source="A", importance=5),
        story(3, topic="soccer", source="A", importance=4),
        story(4, topic="courts", source="A", importance=1),
        story(5, topic="markets", source="B", importance=1),
    ]

    chosen = pick(stories, limit=4)

    assert {s.topic for s in chosen} == {"soccer", "courts", "markets"}
    assert [s.source for s in chosen].count("A") == MAX_PER_SOURCE


def test_the_picks_per_source_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    stories = [story(i, source="Formula 1") for i in range(4)]
    stories += [story(4, source="BBC"), story(5, source="NPR")]

    with caplog.at_level(logging.INFO, logger="earbrief.rank"):
        pick(stories)

    assert "eligible by source: Formula 1:4, BBC:1, NPR:1" in caplog.text
    assert "5 picks by source: Formula 1:3, BBC:1, NPR:1" in caplog.text


def test_at_least_three_topics_even_when_one_topic_scores_best() -> None:
    stories = [story(i, topic="soccer", importance=5) for i in range(8)]
    stories += [story(8, topic="markets", importance=1), story(9, topic="courts", importance=1)]

    chosen = pick(stories)

    assert len(chosen) == 7
    assert len({s.topic for s in chosen}) >= MIN_TOPICS
    assert {8, 9} <= {s.story_id for s in chosen}


def test_three_slots_means_three_different_topics() -> None:
    stories = [story(i, topic="soccer", importance=5) for i in range(4)]
    stories += [story(4, topic="markets", importance=1), story(5, topic="courts", importance=1)]

    assert {s.topic for s in pick(stories, limit=3)} == {"soccer", "markets", "courts"}


def test_the_analysis_cap_is_not_spent_where_it_would_lose_a_topic() -> None:
    """Courts is only reachable through analysis, so soccer's analysis must wait."""
    stories = [
        story(1, topic="soccer", claim_type="analysis", importance=5),
        story(2, topic="courts", claim_type="analysis", importance=1),
        story(3, topic="soccer", importance=4),
        story(4, topic="markets", importance=1),
    ]

    chosen = pick(stories, limit=3)

    assert {s.story_id for s in chosen} == {2, 3, 4}
    assert sum(s.claim_type == "analysis" for s in chosen) == 1


def test_only_the_main_topic_counts_toward_the_floor() -> None:
    soccer = [
        Candidate(**{**story(i, importance=5).__dict__, "topics": ["soccer", f"club_{i}"]})
        for i in range(4)
    ]
    stories = [*soccer, story(4, topic="markets", importance=1), story(5, topic="courts")]

    assert {s.topic for s in pick(stories, limit=3)} == {"soccer", "markets", "courts"}


def test_a_thin_day_runs_with_the_topics_it_has(caplog: pytest.LogCaptureFixture) -> None:
    stories = [story(1, topic="soccer"), story(2, topic="soccer"), story(3, topic="markets")]

    with caplog.at_level(logging.INFO, logger="earbrief.rank"):
        chosen = pick(stories)

    assert len(chosen) == 3
    assert "only 2 topics" in caplog.text


# ── Backfill (keep and skip) ───────────────────────────────────────────────


def backfill(
    stories: list[Candidate], keep: list[Candidate], skip: set[int], slots: int = 6
) -> list[int]:
    """The ids select adds after ``keep`` for a ``slots``-story episode."""
    target = CONFIG.open_signoff_seconds + slots * CONFIG.seconds_per_story
    chosen = select(
        stories, DAY, target_seconds=target, limit=MAX_SEGMENTS, config=CONFIG, keep=keep, skip=skip
    )
    assert [c.story.story_id for c in chosen[: len(keep)]] == [s.story_id for s in keep]
    return [c.story.story_id for c in chosen[len(keep) :]]


def test_a_backfill_takes_the_next_ranked_story_for_the_empty_slot() -> None:
    stories = [story(i, importance=5 - i // 2) for i in range(1, 10)]
    first = pick(stories, target=CONFIG.open_signoff_seconds + 6 * CONFIG.seconds_per_story)
    dropped = first[2]
    aired = [s for s in first if s is not dropped]
    tried = {s.story_id for s in first}

    added = backfill(stories, aired, tried)

    expected = ids([s for s in stories if s.story_id not in tried], limit=1)
    assert added == expected
    assert dropped.story_id not in added


def test_a_backfill_keeps_the_per_source_cap_and_the_analysis_limit() -> None:
    # The two best stories left would be a fourth Formula 1 story and a second
    # analysis; both are passed over for the next one that keeps the policy.
    aired = [story(i, source="Formula 1") for i in (1, 2, 3)] + [
        story(4, claim_type="analysis"),
        story(5),
    ]
    stories = [
        *aired,
        story(6, source="Formula 1", importance=5),
        story(7, claim_type="analysis", importance=5),
        story(8, importance=1),
        story(9, importance=1),
    ]

    assert backfill(stories, aired, {1, 2, 3, 4, 5, 10}) == [8]


def test_a_backfill_never_picks_a_skipped_story() -> None:
    stories = [story(i) for i in range(1, 8)]

    assert backfill(stories, stories[:5], {1, 2, 3, 4, 5, 6}) == [7]


def test_a_backfill_with_nothing_left_adds_nothing() -> None:
    stories = [story(i) for i in range(1, 7)]

    assert backfill(stories, stories[:5], {1, 2, 3, 4, 5, 6}) == []


def test_a_backfill_still_reaches_the_topic_floor() -> None:
    # Two topics airing and one slot left: the replacement brings the third,
    # even though a story on a covered topic scores higher.
    aired = [story(1, topic="soccer"), story(2, topic="soccer"), story(3, topic="markets")]
    stories = [
        *aired,
        story(4, topic="soccer", importance=5),
        story(5, topic="weather", importance=1),
    ]

    assert backfill(stories, aired, {1, 2, 3, 9}, slots=4) == [5]


# ── The lead (EAR-43) ──────────────────────────────────────────────────────


def scored(*stories: Candidate, explore: tuple[int, ...] = ()) -> list[Scored[Candidate]]:
    return [
        Scored(s, score=1.0 - i / 100, exploration=s.story_id in explore)
        for i, s in enumerate(stories)
    ]


def order(picks: list[Scored[Candidate]]) -> list[int]:
    return [p.story.story_id for p in picks]


def test_the_most_important_corroborated_story_leads_and_the_others_keep_their_order() -> None:
    picks = scored(
        story(1, sources=1, importance=5),
        story(2, sources=2, importance=3),
        story(3, sources=3, importance=4),
        story(4, sources=1, importance=2),
    )

    assert order(lead_first(picks)) == [3, 1, 2, 4]


def test_ties_on_importance_go_to_score_then_to_pick_order() -> None:
    a, b = story(1, importance=4), story(2, importance=4)
    higher_score = [Scored(a, score=0.5), Scored(b, score=0.9)]
    equal = [Scored(a, score=0.5), Scored(b, score=0.5)]

    assert order(lead_first(higher_score)) == [2, 1]
    assert order(lead_first(equal)) == [1, 2]


def test_no_corroborated_story_leaves_the_order_unchanged() -> None:
    picks = scored(*(story(i, sources=1, importance=5 - i) for i in range(4)))

    assert order(lead_first(picks)) == [0, 1, 2, 3]


def test_exploration_picks_keep_their_positions() -> None:
    picks = scored(
        story(1, importance=2),
        story(2, importance=5, sources=1),
        story(3, importance=1),
        story(4, importance=5),
        story(5, importance=5),
        explore=(2, 4),
    )

    result = lead_first(picks)

    # Story 5 is the best non-exploration pick; exploration picks 2 and 4 stay in slots 2 and 4.
    assert order(result) == [5, 2, 1, 4, 3]
    assert [p.exploration for p in result] == [p.exploration for p in picks]


def test_the_set_of_picks_is_unchanged_by_the_lead_rule() -> None:
    picks = scored(*(story(i, sources=1 + i % 3, importance=i % 5 + 1) for i in range(7)))

    assert sorted(order(lead_first(picks))) == sorted(order(picks))
    assert (
        order(lead_first(picks))[0]
        == max(
            (p for p in picks if p.story.independent_source_count >= 2),
            key=lambda p: (p.story.importance, p.score),
        ).story.story_id
    )


def test_select_puts_the_lead_first_without_changing_what_is_picked() -> None:
    stories = [story(1, sources=1, importance=5), story(2, sources=2, importance=2)]

    chosen = pick(stories)

    assert chosen[0].story_id == 2
    assert sorted(s.story_id for s in chosen) == [1, 2]


# ── The score's terms (EAR-B30a) ───────────────────────────────────────────


def test_the_score_is_the_sum_of_its_terms_and_the_rules_adjustment() -> None:
    from earbrief.preferences import Rule
    from earbrief.rank import score_terms

    profile = unit(1)
    stories = [
        story(1, importance=5, sources=4, trust="0.95", embedding=unit(1)),
        story(2, importance=1, sources=1, trust="0.50", seen=NOON - dt.timedelta(hours=30)),
        replace(story(3, topic="sport"), follow_up=True),
    ]
    rules = [
        [],
        [Rule(scope=("topic", "sport"), action="multiply_score", factor=0.5)],
        [Rule(scope=("global", None), action="add_score", value=0.07)],
    ]
    for given in (None, profile):
        for rule_set in rules:
            for s in stories:
                kwargs = {"newest": NOON, "profile": given, "rules": rule_set}
                terms = score_terms(s, CONFIG, **kwargs)
                assert set(terms) == {
                    "similarity",
                    "importance",
                    "recency",
                    "trust",
                    "corroboration",
                    "follow_up",
                    "rules",
                }
                assert sum(terms.values()) == pytest.approx(score(s, CONFIG, **kwargs), abs=1e-12)
                if given is None:
                    assert terms["similarity"] == 0.0
                if not rule_set:
                    assert terms["rules"] == 0.0


def test_a_rule_that_raises_the_score_has_a_positive_adjustment_and_a_penalty_a_negative_one() -> (
    None
):
    from earbrief.preferences import Rule
    from earbrief.rank import score_terms

    s = story(1)
    up = score_terms(s, CONFIG, newest=NOON, rules=[Rule(("global", None), "add_score", value=0.1)])
    down = score_terms(
        s, CONFIG, newest=NOON, rules=[Rule(("global", None), "multiply_score", factor=0.5)]
    )
    assert up["rules"] == pytest.approx(0.1)
    assert down["rules"] < 0


def test_a_selection_carries_the_terms_of_every_story_it_scored() -> None:
    from earbrief.rank import select_with_reasons

    stories = [story(i) for i in range(1, 9)]
    selection = select_with_reasons(
        stories, DAY, target_seconds=TARGET, limit=7, config=CONFIG, profile=unit(1)
    )
    assert set(selection.terms) == set(selection.scores) == {s.story_id for s in stories}
    for story_id, terms in selection.terms.items():
        assert sum(terms.values()) == pytest.approx(selection.scores[story_id], abs=1e-12)
