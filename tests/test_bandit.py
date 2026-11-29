"""Exploration: Thompson sampling over topic arms, with graduation (design section 9, EAR-B1).

- **The schedule**: 3 exploration slots on days 1-3 after setup, 2 on days 4-13,
  1 from day 14.
- **The draw**: Thompson order over the arms, never a disabled or graduated one.
- **Placement** (:func:`earbrief.rank.select`, no database): exploration picks
  sit at story position 4 onward, never last, are marked, and keep every
  episode policy.
- **The stage**: the script stage writes them with ``was_exploration`` at
  positions 4-5 of a six-story episode, and gives a new topic its arm first.
- **The posteriors**: the nightly update counts a thumb on an exploration
  segment (up is alpha + 1, down is beta + 1), and nothing else.
- **Graduation**: 8 or more rated trials above the profile median put the arm
  in ``topic_weights`` and out of exploration.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from decimal import Decimal

import pytest
from sqlalchemy import Connection, text

from earbrief import bandit
from earbrief import profile as profiles
from earbrief.bandit import Arm, exploration_slots, thompson_order
from earbrief.llm import EMBEDDING_DIMS, FakeLLMClient
from earbrief.profile import PRIORS
from earbrief.rank import Candidate, Scored, load_config, select
from test_profile import AI, NOW, Segments, days_ago, profile_row, segments
from test_script import DAY, Items, answer, items, run

__all__ = ["items", "segments"]  # fixtures, imported for pytest

CONFIG = load_config()
NOON = dt.datetime(2026, 11, 8, 12, tzinfo=dt.UTC)


def slots_for(stories: int) -> int:
    """A target read time with room for exactly ``stories`` story segments."""
    return CONFIG.open_signoff_seconds + stories * CONFIG.seconds_per_story


# ── The schedule ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("day", "slots"),
    [(1, 3), (2, 3), (3, 3), (4, 2), (7, 2), (13, 2), (14, 1), (15, 1), (90, 1), (None, 1)],
)
def test_exploration_is_front_loaded_3_then_2_then_1_from_day_14(
    day: int | None, slots: int
) -> None:
    assert exploration_slots(day) == slots


def test_setup_day_is_day_1() -> None:
    setup = dt.date(2026, 11, 1)
    assert bandit.day_number(setup, setup) == 1
    assert bandit.day_number(dt.date(2026, 11, 4), setup) == 4
    assert bandit.day_number(dt.date(2026, 10, 30), setup) == 1
    assert bandit.day_number(setup, None) is None


# ── The draw ───────────────────────────────────────────────────────────────


def test_a_disabled_or_graduated_arm_is_never_drawn() -> None:
    arms = [
        Arm("excluded", 1000, 1, disabled=True),
        Arm("graduated", 1000, 1, trials=20, graduated=True),
        Arm("open", 1, 3),
    ]
    for seed in range(200):
        assert thompson_order(arms, random.Random(seed)) == ["open"]


def test_the_draw_favours_the_better_posterior_but_still_explores() -> None:
    arms = [Arm("good", 9, 3), Arm("unknown", 1, 1)]
    firsts = [thompson_order(arms, random.Random(seed))[0] for seed in range(1000)]
    good = firsts.count("good")
    assert 550 < good < 950, good


def test_one_episode_date_always_draws_the_same_order() -> None:
    arms = [Arm(f"t{i}", 1 + i, 3) for i in range(6)]
    first = thompson_order(arms, bandit.episode_rng(DAY))
    assert all(thompson_order(arms, bandit.episode_rng(DAY)) == first for _ in range(5))


# ── Placement ──────────────────────────────────────────────────────────────


def unit(axis: int, size: int = 64) -> list[float]:
    return [1.0 if i == axis else 0.0 for i in range(size)]


def story(
    story_id: int,
    topic: str,
    *,
    importance: int = 4,
    source: str | None = None,
    claim_type: str = "reported_fact",
) -> Candidate:
    return Candidate(
        story_id=story_id,
        claim_type=claim_type,
        independent_source_count=2,
        max_trust=Decimal("0.90"),
        parent_story_id=None,
        last_seen_at=NOON,
        last_aired_on=None,
        importance=importance,
        embedding=unit(story_id),
        topics=[topic],
        entities=[],
        source=source or f"source_{story_id}",
    )


#: Seven strong stories on topics t1-t7, then weak ones on topics no normal slot takes.
NORMAL = [story(i, f"t{i}") for i in range(1, 8)]
WEAK = [
    story(21, "octopus", importance=1),
    story(22, "crypto", importance=1),
    story(23, "chess", importance=1),
]


def explore(
    stories: list[Candidate], n: int, topics: list[str], slots: int, **kwargs: object
) -> list[Scored[Candidate]]:
    return select(
        stories,
        DAY,
        target_seconds=slots_for(n),
        limit=7,
        config=CONFIG,
        explore=topics,
        explore_slots=slots,
        **kwargs,  # type: ignore[arg-type]
    )


def test_an_exploration_pick_takes_story_position_4_and_is_marked() -> None:
    picks = explore(NORMAL + WEAK, 6, ["octopus"], 1)

    assert [p.story.story_id for p in picks] == [1, 2, 3, 21, 4, 5]
    assert [p.exploration for p in picks] == [False, False, False, True, False, False]


def test_exploration_fills_positions_4_to_one_before_last() -> None:
    six = explore(NORMAL + WEAK, 6, ["octopus", "crypto", "chess"], 3)
    seven = explore(NORMAL + WEAK, 7, ["octopus", "crypto", "chess"], 3)

    # Six stories have room for two (positions 4-5); seven for three (4-6).
    assert [i + 1 for i, p in enumerate(six) if p.exploration] == [4, 5]
    assert [i + 1 for i, p in enumerate(seven) if p.exploration] == [4, 5, 6]
    for picks in (six, seven):
        assert not picks[0].exploration and not picks[-1].exploration
        assert [p.story.story_id for p in picks if not p.exploration] == list(
            range(1, len(picks) - sum(p.exploration for p in picks) + 1)
        )


def test_an_episode_of_four_stories_has_no_room_to_explore() -> None:
    picks = explore(NORMAL + WEAK, 4, ["octopus"], 3)
    assert not any(p.exploration for p in picks)


def test_a_covered_or_unairable_topic_is_passed_over_for_the_next() -> None:
    picks = explore(NORMAL + WEAK, 6, ["t1", "nothing_today", "crypto"], 1)

    explored = [p.story.story_id for p in picks if p.exploration]
    assert explored == [22]


def test_the_best_story_in_the_topic_is_the_exploration_pick() -> None:
    better = story(31, "octopus", importance=3)
    picks = explore([*NORMAL, *WEAK, better], 6, ["octopus"], 1)

    assert [p.story.story_id for p in picks if p.exploration] == [31]


def test_exploration_keeps_the_source_cap() -> None:
    # t1-t3 share a source at its cap, so its octopus story cannot join them.
    capped = [story(i, f"t{i}", source="wire" if i <= 3 else None) for i in range(1, 8)]
    picks = explore([*capped, story(21, "octopus", importance=1, source="wire")], 6, ["octopus"], 1)
    assert not any(p.exploration for p in picks)


def test_a_backfill_never_explores() -> None:
    picks = explore(NORMAL + WEAK, 6, ["octopus"], 1, keep=NORMAL[:3])
    assert not any(p.exploration for p in picks)


def test_without_arms_selection_is_unchanged() -> None:
    plain = select(NORMAL + WEAK, DAY, target_seconds=slots_for(6), limit=7, config=CONFIG)
    assert explore(NORMAL + WEAK, 6, [], 3) == plain


# ── The stage ──────────────────────────────────────────────────────────────


def seed_profile(conn: Connection, seeded_on: dt.date) -> None:
    vector = [1.0] + [0.0] * (EMBEDDING_DIMS - 1)
    profiles.save_seed(conn, profiles.Seed(["general news"], vector, {}))
    conn.execute(
        text("UPDATE profile SET seeded_at = :at"),
        {"at": dt.datetime.combine(seeded_on, dt.time(12), tzinfo=dt.UTC)},
    )


def written(conn: Connection) -> list[tuple[int, str, bool]]:
    """The episode's story segments: position, main topic and the exploration flag."""
    return [
        (r.position, r.topic, r.was_exploration)
        for r in conn.execute(
            text("""
                SELECT g.position, i.topics[1] AS topic, g.was_exploration
                FROM segments g
                JOIN stories st ON st.id = g.story_id
                JOIN items i ON i.id = st.canonical_item_id
                WHERE g.kind = 'story'
                ORDER BY g.position
            """)
        )
    ]


@pytest.mark.anyio
async def test_the_stage_writes_exploration_segments_at_positions_4_and_5(
    conn: Connection, items: Items
) -> None:
    for i in range(1, 7):
        items.add(importance=4, topic=f"t{i}")
    for topic in ("octopus", "crypto", "banned"):
        items.add(importance=1, topic=topic)
    seed_profile(conn, DAY)  # day 1: three slots wanted, room for two
    profiles.save_priors(
        conn,
        {"octopus": PRIORS["other"], "crypto": PRIORS["adjacent"], "banned": PRIORS["excluded"]},
    )

    await run(conn, FakeLLMClient([answer()]))

    rows = written(conn)
    assert len(rows) == 6
    # The open is position 0, so story position n is segment position n.
    assert [(pos, flag) for pos, _, flag in rows] == [
        (1, False), (2, False), (3, False), (4, True), (5, True), (6, False),
    ]  # fmt: skip
    assert {topic for _, topic, flag in rows if flag} == {"octopus", "crypto"}
    assert "banned" not in {topic for _, topic, _ in rows}


@pytest.mark.anyio
async def test_a_topic_without_an_arm_gets_the_everything_else_prior(
    conn: Connection, items: Items
) -> None:
    for i in range(1, 7):
        items.add(importance=4, topic=f"t{i}")
    seed_profile(conn, DAY)

    await run(conn, FakeLLMClient([answer()]))

    arms = {a["topic"]: a for a in profiles.arms(conn)}
    assert set(arms) == {f"t{i}" for i in range(1, 7)}
    assert all((a["alpha"], a["beta"], a["prior"]) == (1, 3, "other") for a in arms.values())


@pytest.mark.anyio
async def test_before_setup_nothing_is_explored_and_no_arm_is_made(
    conn: Connection, items: Items
) -> None:
    for i in range(1, 7):
        items.add(importance=4, topic=f"t{i}")
    items.add(importance=1, topic="octopus")

    await run(conn, FakeLLMClient([answer()]))

    assert not any(flag for _, _, flag in written(conn))
    assert profiles.arms(conn) == []


# ── The posteriors ─────────────────────────────────────────────────────────


def arm(conn: Connection, topic: str) -> tuple[float, float, int]:
    a = next(a for a in profiles.arms(conn) if a["topic"] == topic)
    return a["alpha"], a["beta"], a["trials"]


def test_an_exploration_thumbs_up_adds_one_to_alpha(conn: Connection, segments: Segments) -> None:
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    segments.rate(segments.add(AI, "octopus", exploration=True), 1)

    profiles.update(conn, NOW)

    assert arm(conn, "octopus") == (2, 3, 1)


def test_an_exploration_thumbs_down_adds_one_to_beta(conn: Connection, segments: Segments) -> None:
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    segments.rate(segments.add(AI, "octopus", exploration=True), -1)

    profiles.update(conn, NOW)

    assert arm(conn, "octopus") == (1, 4, 1)


def test_unrated_and_normal_slot_segments_change_nothing(
    conn: Connection, segments: Segments
) -> None:
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    segments.add(AI, "octopus", exploration=True)  # aired, never rated
    segments.rate(segments.add(AI, "octopus"), 1)  # rated, but not explored

    profiles.update(conn, NOW)

    assert arm(conn, "octopus") == (1, 3, 0)


# ── Graduation ─────────────────────────────────────────────────────────────


def hand_set_weights(conn: Connection, weights: dict[str, float]) -> None:
    conn.execute(
        text("""
            INSERT INTO profile (listener_id, topic_weights) VALUES (1, CAST(:w AS jsonb))
            ON CONFLICT (listener_id) DO UPDATE SET topic_weights = EXCLUDED.topic_weights
        """),
        {"w": json.dumps(weights)},
    )


def explore_and_rate(
    segments: Segments, topic: str, ups: int, downs: int, at: dt.datetime = NOW
) -> None:
    for rating in [1] * ups + [-1] * downs:
        segments.rate(segments.add(AI, topic, exploration=True), rating, at=at)


def graduated(conn: Connection) -> set[str]:
    return {a["topic"] for a in profiles.arms(conn) if a["graduated_at"] is not None}


def test_eight_good_trials_graduate_an_arm_into_the_topic_weights(
    conn: Connection, segments: Segments
) -> None:
    hand_set_weights(conn, {"markets": 0.4, "weather": 0.6})  # median 0.5
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    explore_and_rate(segments, "octopus", ups=8, downs=0)  # Beta(9, 3): mean 0.75

    result = profiles.update(conn, NOW)

    assert result.graduated == ("octopus",)
    assert graduated(conn) == {"octopus"}
    assert "octopus" in profile_row(conn).topic_weights
    assert all(a.topic != "octopus" for a in profiles.load_arms(conn) if a.explorable)


def test_seven_trials_are_not_enough(conn: Connection, segments: Segments) -> None:
    hand_set_weights(conn, {"markets": 0.4, "weather": 0.6})
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    explore_and_rate(segments, "octopus", ups=7, downs=0)

    profiles.update(conn, NOW)

    assert graduated(conn) == set()


def test_eight_trials_under_the_median_do_not_graduate(
    conn: Connection, segments: Segments
) -> None:
    hand_set_weights(conn, {"markets": 0.4, "weather": 0.6})
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    explore_and_rate(segments, "octopus", ups=4, downs=4)  # Beta(5, 7): mean 0.42

    profiles.update(conn, NOW)

    assert graduated(conn) == set()


def test_a_graduate_whose_ratings_aged_out_joins_at_its_posterior_mean(
    conn: Connection, segments: Segments
) -> None:
    hand_set_weights(conn, {"markets": 0.4, "weather": 0.6})
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    explore_and_rate(segments, "octopus", ups=8, downs=0, at=days_ago(90))

    profiles.update(conn, NOW)

    assert profile_row(conn).topic_weights["octopus"] == 0.75


def test_graduation_is_once_and_survives_a_rerun(conn: Connection, segments: Segments) -> None:
    hand_set_weights(conn, {"markets": 0.4, "weather": 0.6})
    profiles.save_priors(conn, {"octopus": PRIORS["other"]})
    explore_and_rate(segments, "octopus", ups=8, downs=0)

    profiles.update(conn, NOW)
    stamped = profiles.arms(conn)[0]["graduated_at"]
    again = profiles.update(conn, NOW + dt.timedelta(days=1))

    assert again.graduated == ()
    assert profiles.arms(conn)[0]["graduated_at"] == stamped


def test_a_disabled_arm_never_graduates(conn: Connection, segments: Segments) -> None:
    hand_set_weights(conn, {"markets": 0.4, "weather": 0.6})
    profiles.save_priors(conn, {"octopus": PRIORS["excluded"]})
    explore_and_rate(segments, "octopus", ups=10, downs=0)

    profiles.update(conn, NOW)

    assert graduated(conn) == set()
