"""The candidate log (EAR-39): why each story was or was not in an episode.

- **Reasons** (:func:`earbrief.rank.select_with_reasons`, no database): each
  outcome a selection can give, from a window built so that reason applies, and
  the same picks as plain ``select``.
- **The log** (database): a fake-provider script run writes one row per story
  in the listener's window, with a score and, for what airs, its segment
  position; a story dropped by grounding is ``dropped_grounding``; re-scripting
  writes the same rows; two listeners' rows are separate and their rules shape
  only their own; a failure to write the log leaves the episode standing.
"""

from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text

from earbrief import candidates as candidate_log
from earbrief import preferences
from earbrief.candidates import (
    ANALYSIS_CAP,
    CLAIM_TYPE,
    DROPPED_GROUNDING,
    DROPPED_SCRIPT,
    EXPLORATION,
    NOT_SELECTED,
    OUTCOMES,
    PICKED,
    PREFERENCE_EXCLUDE,
    RECENTLY_AIRED,
    SINGLE_SOURCE,
    SOURCE_CAP,
    TOPIC_FLOOR,
)
from earbrief.cluster import cluster
from earbrief.listeners import PRIMARY, create
from earbrief.llm import FakeLLMClient, TokenBudget
from earbrief.preferences import Rule
from earbrief.rank import Candidate, load_config, select, select_with_reasons
from earbrief.script import script
from test_script import (
    CONFIG as SCRIPT_CONFIG,
)
from test_script import (
    DAY,
    NOON,
    STORIES_AT_420,
    Items,
    answer,
    reframed,
    run,
    spoil,
)
from test_script import items as items  # the fixture

pytestmark = pytest.mark.anyio

CONFIG = load_config()
SLOTS = CONFIG.open_signoff_seconds + 6 * CONFIG.seconds_per_story
RANK_DAY = dt.date(2026, 11, 8)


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
    aired: dt.date | None = None,
    source: str | None = None,
) -> Candidate:
    return Candidate(
        story_id=story_id,
        claim_type=claim_type,
        independent_source_count=sources,
        max_trust=Decimal(trust),
        parent_story_id=None,
        last_seen_at=NOON,
        last_aired_on=aired,
        importance=importance,
        embedding=unit(story_id),
        topics=[topic or f"topic_{story_id}"],
        entities=[],
        source=source or f"source_{story_id}",
    )


def decide(stories: list[Candidate], *, limit: int = 6, **kwargs: Any):
    return select_with_reasons(
        stories, RANK_DAY, target_seconds=SLOTS, limit=limit, config=CONFIG, **kwargs
    )


# ── Reasons: one test per outcome ──────────────────────────────────────────


def test_every_story_not_picked_has_a_reason_and_every_story_a_score() -> None:
    stories = [story(i, importance=5 - i // 3) for i in range(1, 10)]

    result = decide(stories)

    picked = {p.story.story_id for p in result.picks}
    assert len(picked) == 6
    assert set(result.left_out) == {s.story_id for s in stories} - picked
    assert all(r.outcome == NOT_SELECTED for r in result.left_out.values())
    assert set(result.scores) == {s.story_id for s in stories}
    assert all(result.scores[p.story.story_id] == p.score for p in result.picks)


def test_selection_is_the_same_with_or_without_the_reasons() -> None:
    stories = [story(i, importance=5 - i // 3, topic=f"t{i % 4}") for i in range(1, 14)]
    stories += [story(20, claim_type="speculation"), story(21, trust="0.5", sources=1)]

    plain = select(stories, RANK_DAY, target_seconds=SLOTS, limit=6, config=CONFIG)

    assert plain == decide(stories).picks


def test_a_single_source_story_under_the_trust_threshold() -> None:
    result = decide([story(1), story(2, trust="0.80", sources=1)])

    assert result.left_out[2].outcome == SINGLE_SOURCE
    assert 2 in result.scores


def test_a_story_aired_in_the_last_week() -> None:
    result = decide([story(1), story(2, aired=RANK_DAY - dt.timedelta(days=2))])

    assert result.left_out[2].outcome == RECENTLY_AIRED


@pytest.mark.parametrize("claim_type", ["speculation", "not_news"])
def test_speculation_and_not_news_are_claim_type_with_the_type_in_detail(
    claim_type: str,
) -> None:
    result = decide([story(1), story(2, claim_type=claim_type)])

    assert result.left_out[2].outcome == CLAIM_TYPE
    assert result.left_out[2].detail == {"claim_type": claim_type}


def test_a_listeners_exclude_rule_is_preference_exclude_with_the_rule_in_detail() -> None:
    rule = Rule(scope=("topic", "sport"), action="exclude")

    result = decide([story(1, topic="news"), story(2, topic="sport")], rules=[rule])

    assert result.left_out[2].outcome == PREFERENCE_EXCLUDE
    assert result.left_out[2].detail == {"rule": rule.describe()}
    assert 1 not in result.left_out


def test_eligibility_comes_before_preference_in_the_order_of_reasons() -> None:
    rule = Rule(scope=("topic", "sport"), action="exclude")

    result = decide([story(1), story(2, topic="sport", claim_type="speculation")], rules=[rule])

    assert result.left_out[2].outcome == CLAIM_TYPE


def test_a_source_that_used_its_share_is_source_cap() -> None:
    stories = [story(i, source="Formula 1", importance=5) for i in range(1, 6)]
    stories += [story(i, importance=2) for i in range(6, 12)]

    result = decide(stories)

    capped = [i for i, r in result.left_out.items() if r.outcome == SOURCE_CAP]
    assert sorted(capped) == [4, 5]
    assert result.left_out[4].detail == {"source": "Formula 1"}


def test_a_second_analysis_story_is_analysis_cap() -> None:
    stories = [story(i, claim_type="analysis", importance=5) for i in (1, 2)]
    stories += [story(i, importance=2) for i in range(3, 10)]

    result = decide(stories)

    assert result.left_out[2].outcome == ANALYSIS_CAP
    assert 1 not in result.left_out


def test_a_story_passed_over_to_reach_the_topic_floor_is_topic_floor() -> None:
    stories = [story(i, topic="soccer", importance=5) for i in range(4)]
    stories += [story(4, topic="markets", importance=1), story(5, topic="courts", importance=1)]

    result = decide(stories, limit=3)

    assert {p.story.story_id for p in result.picks} >= {4, 5}
    assert len(result.left_out) == 3
    assert {r.outcome for r in result.left_out.values()} == {TOPIC_FLOOR}


def test_a_lower_scoring_story_is_not_selected() -> None:
    stories = [story(i, importance=5) for i in range(1, 7)] + [story(7, importance=1)]

    result = decide(stories)

    assert result.left_out[7].outcome == NOT_SELECTED
    assert result.scores[7] < min(p.score for p in result.picks)


def test_a_story_that_would_not_have_made_the_cut_anyway_is_not_source_cap() -> None:
    stories = [story(i, source="Formula 1", importance=5) for i in range(1, 4)]
    stories += [story(i, importance=4) for i in range(4, 10)]
    stories += [story(20, source="Formula 1", importance=1)]

    result = decide(stories)

    assert {p.story.story_id for p in result.picks} >= {1, 2, 3}
    assert result.left_out[20].outcome == NOT_SELECTED


def test_a_source_cap_is_recorded_when_the_story_outranked_the_pick() -> None:
    stories = [story(i, source="Formula 1", importance=5) for i in range(1, 6)]
    stories += [story(i, importance=2) for i in range(6, 12)]

    result = decide(stories)

    assert result.left_out[4].outcome == SOURCE_CAP
    assert result.left_out[5].outcome == SOURCE_CAP


def test_an_exploration_pick_is_marked_and_the_displaced_pick_is_not_selected() -> None:
    normal = [story(i, topic=f"t{i}") for i in range(1, 8)]
    weak = story(21, topic="octopus", importance=1)

    result = decide([*normal, weak], explore=["octopus"], explore_slots=1)

    assert [p.story.story_id for p in result.picks if p.exploration] == [21]
    displaced = {s.story_id for s in normal} - {p.story.story_id for p in result.picks}
    assert displaced and all(result.left_out[i].outcome == NOT_SELECTED for i in displaced)


def test_a_backfill_does_not_report_what_it_keeps_or_skips() -> None:
    stories = [story(i) for i in range(1, 10)]
    first = decide(stories)
    kept = [p.story for p in first.picks[:5]]

    result = decide(stories, keep=kept, skip={p.story.story_id for p in first.picks})

    assert not {s.story_id for s in kept} & set(result.left_out)
    assert not {p.story.story_id for p in first.picks} & set(result.left_out)


def test_a_pool_the_rules_empty_still_reports_every_story() -> None:
    result = decide([story(1, claim_type="speculation"), story(2, trust="0.5", sources=1)])

    assert result.picks == []
    assert {i: r.outcome for i, r in result.left_out.items()} == {
        1: CLAIM_TYPE,
        2: SINGLE_SOURCE,
    }
    assert set(result.scores) == {1, 2}


# ── The log ────────────────────────────────────────────────────────────────


def rows(conn: Connection, listener: int = PRIMARY, date: dt.date = DAY) -> list[dict[str, Any]]:
    return [
        {
            "story_id": r.story_id,
            "outcome": r.outcome,
            "score": r.score,
            "position": r.position,
            "detail": dict(r.detail),
        }
        for r in candidate_log.for_day(conn, listener, date)
    ]


def story_count(conn: Connection) -> int:
    return conn.execute(text("SELECT count(*) FROM stories")).scalar_one()


def distinct_topics(conn: Connection) -> None:
    conn.execute(text("UPDATE items SET topics = ARRAY['topic_' || id]"))


async def test_a_script_run_logs_one_row_per_story_in_the_window(
    conn: Connection, items: Items, new_source: Any
) -> None:
    items.many(STORIES_AT_420 + 2)
    items.add("Rumour about a merger", claim_type="speculation")
    items.add("Guess the capital", claim_type="not_news")
    blog = Items(conn, new_source("Blog", source_class="outlet", trust_score=0.5))
    blog.n = 100
    blog.add("One blog says something", axis=900)
    distinct_topics(conn)

    await run(conn, FakeLLMClient([answer()]))

    logged = rows(conn)
    assert len(logged) == story_count(conn) == STORIES_AT_420 + 5
    assert len({r["story_id"] for r in logged}) == len(logged)
    assert all(r["score"] is not None for r in logged)
    outcomes = [r["outcome"] for r in logged]
    assert outcomes.count(PICKED) == STORIES_AT_420
    assert outcomes.count(NOT_SELECTED) == 2
    assert outcomes.count(CLAIM_TYPE) == 2
    assert outcomes.count(SINGLE_SOURCE) == 1
    assert {r["outcome"] for r in logged} <= set(OUTCOMES)
    # The positions are the segments' own, and only what airs has one.
    aired = dict(
        conn.execute(text("SELECT story_id, position FROM segments WHERE kind = 'story'")).all()
    )
    assert {r["story_id"]: r["position"] for r in logged if r["position"] is not None} == aired
    assert all((r["position"] is not None) == (r["outcome"] == PICKED) for r in logged)
    # A pick's score is what the segment records.
    predicted = dict(conn.execute(text("SELECT story_id, predicted_score FROM segments")).all())
    for r in logged:
        if r["outcome"] == PICKED:
            assert float(r["score"]) == pytest.approx(float(predicted[r["story_id"]]))


async def test_a_story_aired_yesterday_is_recently_aired_today(
    conn: Connection, items: Items
) -> None:
    items.many(5, importance=5)
    items.many(5, published_at=NOON + dt.timedelta(days=1))
    distinct_topics(conn)
    await run(conn, FakeLLMClient([answer()]))
    tomorrow = DAY + dt.timedelta(days=1)

    await run(conn, FakeLLMClient([answer()]), date=tomorrow)

    logged = rows(conn, date=tomorrow)
    assert [r["outcome"] for r in logged].count(RECENTLY_AIRED) == 5
    assert [r["outcome"] for r in logged].count(PICKED) == 5
    assert len(rows(conn)) == 5  # the first day's own log is untouched


async def test_a_story_dropped_by_grounding_is_logged_and_its_replacement_picked(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)
    distinct_topics(conn)
    client = FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed])

    await run(conn, client)

    logged = rows(conn)
    dropped = [r for r in logged if r["outcome"] == DROPPED_GROUNDING]
    picked = [r for r in logged if r["outcome"] == PICKED]
    assert len(dropped) == 1 and dropped[0]["position"] is None
    assert dropped[0]["score"] is not None
    assert len(picked) == STORIES_AT_420
    assert sorted(r["position"] for r in picked) == list(range(1, STORIES_AT_420 + 1))
    assert sum(r["outcome"] == NOT_SELECTED for r in logged) == 1


async def test_a_story_the_model_left_out_or_validation_dropped_is_dropped_script(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)
    distinct_topics(conn)

    def left_out(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return segs[1:]

    def too_short(segs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        segs[0]["est_seconds"] = 1  # outside 45-95: validation drops it
        return segs

    for edit in (left_out, too_short):
        conn.execute(text("DELETE FROM candidate_outcomes"))
        conn.execute(text("DELETE FROM episodes"))
        await run(conn, FakeLLMClient([answer(edit), answer(), reframed]))

        logged = rows(conn)
        dropped = [r for r in logged if r["outcome"] == DROPPED_SCRIPT]
        assert len(dropped) == 1 and dropped[0]["position"] is None, edit.__name__
        assert dropped[0]["score"] is not None
        assert not [r for r in logged if r["outcome"] == DROPPED_GROUNDING]
        assert len([r for r in logged if r["outcome"] == PICKED]) == STORIES_AT_420


async def test_a_failure_reading_or_building_the_log_is_logged_and_the_episode_stands(
    conn: Connection,
    items: Items,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    items.many(STORIES_AT_420)
    distinct_topics(conn)

    def boom(*args: Any, **kwargs: Any) -> list[Any]:
        raise RuntimeError("entries failed")

    monkeypatch.setattr(candidate_log, "entries", boom)

    with caplog.at_level(logging.WARNING, logger="earbrief.candidates"):
        report = await run(conn, FakeLLMClient([answer()]))

    assert "could not write the candidate log for listener 1 on" in caplog.text
    assert report.segments_written == STORIES_AT_420 + 2
    status = conn.execute(
        text("SELECT status FROM episodes WHERE episode_date = :d"), {"d": DAY}
    ).scalar_one()
    assert status == "scripted"
    assert rows(conn) == []


async def test_rescripting_a_date_writes_the_same_rows(conn: Connection, items: Items) -> None:
    items.many(STORIES_AT_420 + 3)
    distinct_topics(conn)
    await run(conn, FakeLLMClient([answer()]))
    first = rows(conn)

    await run(conn, FakeLLMClient([answer(signoff="A new sign-off.")]))

    assert rows(conn) == first
    assert len(first) == STORIES_AT_420 + 3


async def scripted(conn: Connection, listener: int) -> None:
    await script(
        conn,
        FakeLLMClient([answer()]),
        episode_date=DAY,
        config=SCRIPT_CONFIG,
        budget=TokenBudget(limit=10**7),
        listener_id=listener,
    )


async def test_two_listeners_get_separate_rows_and_a_rule_shapes_only_its_owners(
    conn: Connection, items: Items
) -> None:
    ids = items.many(STORIES_AT_420 + 1)
    distinct_topics(conn)
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    skipped = conn.execute(
        text("SELECT topics[1] FROM items WHERE id = :id"), {"id": ids[0]}
    ).scalar_one()
    rule = Rule(scope=("topic", skipped), action="exclude")
    preferences.store(conn, "none of that", [rule], episode_id=None, listener_id=guest)

    await scripted(conn, PRIMARY)
    await scripted(conn, guest)

    primary_rows, guest_rows = rows(conn, PRIMARY), rows(conn, guest)
    assert len(primary_rows) == len(guest_rows) == STORIES_AT_420 + 1
    assert PREFERENCE_EXCLUDE not in {r["outcome"] for r in primary_rows}
    excluded = [r for r in guest_rows if r["outcome"] == PREFERENCE_EXCLUDE]
    assert len(excluded) == 1 and excluded[0]["detail"] == {"rule": rule.describe()}
    total = conn.execute(text("SELECT count(*) FROM candidate_outcomes")).scalar_one()
    assert total == len(primary_rows) + len(guest_rows)
    # Another listener's date has nothing, and nothing is read across listeners.
    other = create(conn, "third").id
    assert rows(conn, other) == []


async def test_a_failure_writing_the_log_is_logged_and_the_episode_stands(
    conn: Connection,
    items: Items,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    items.many(STORIES_AT_420)
    distinct_topics(conn)
    await run(conn, FakeLLMClient([answer()]))
    before = rows(conn)
    monkeypatch.setattr(candidate_log, "_INSERT", text("INSERT INTO no_such_table VALUES (1)"))

    with caplog.at_level(logging.WARNING, logger="earbrief.candidates"):
        report = await run(conn, FakeLLMClient([answer(signoff="Still airs.")]))

    assert "could not write the candidate log for listener 1 on" in caplog.text
    assert report.segments_written == STORIES_AT_420 + 2
    status, signoff = conn.execute(
        text("""
            SELECT e.status, (SELECT script_text FROM segments
                              WHERE episode_id = e.id AND kind = 'signoff')
            FROM episodes e WHERE e.episode_date = :d
        """),
        {"d": DAY},
    ).one()
    assert (status, signoff) == ("scripted", "Still airs.")
    # The savepoint took the failed delete with it: yesterday's rows are intact.
    assert rows(conn) == before


def test_for_day_only_returns_the_asked_listeners_rows(conn: Connection, items: Items) -> None:
    items.many(2)
    cluster(conn, episode_date=DAY)
    a, b = conn.execute(text("SELECT id FROM stories ORDER BY id")).scalars().all()
    guest = create(conn, "guest").id
    candidate_log.write(conn, PRIMARY, DAY, [candidate_log.Entry(a, PICKED, 1.0, 1)])
    candidate_log.write(conn, guest, DAY, [candidate_log.Entry(b, NOT_SELECTED, 0.5)])

    assert [r["story_id"] for r in rows(conn, PRIMARY)] == [a]
    assert [r["story_id"] for r in rows(conn, guest)] == [b]
    # Writing one listener's day does not touch the other's.
    candidate_log.write(conn, PRIMARY, DAY, [])
    assert rows(conn, PRIMARY) == []
    assert len(rows(conn, guest)) == 1


def test_an_exploration_row_keeps_its_outcome_and_position(conn: Connection, items: Items) -> None:
    items.add()
    cluster(conn, episode_date=DAY)
    sid = conn.execute(text("SELECT id FROM stories")).scalar_one()

    candidate_log.write(conn, PRIMARY, DAY, [candidate_log.Entry(sid, EXPLORATION, 0.4, 4)])

    (row,) = rows(conn)
    assert (row["outcome"], row["position"]) == (EXPLORATION, 4)


def test_entries_mark_an_aired_exploration_a_dropped_pick_and_the_rest() -> None:
    from earbrief.candidates import LeftOut, entries

    got = entries(
        [1, 2, 3, 4, 5],
        scores={1: 0.9, 2: 0.8, 3: 0.7},
        left_out={4: LeftOut(SOURCE_CAP, {"source": "x"})},
        aired={1: (1, False), 2: (4, True)},
        tried={1, 2, 3, 5},
        grounding_failed={3},
    )

    assert [(e.story_id, e.outcome, e.position, e.score) for e in got] == [
        (1, PICKED, 1, 0.9),
        (2, EXPLORATION, 4, 0.8),
        (3, DROPPED_GROUNDING, None, 0.7),
        (4, SOURCE_CAP, None, None),
        (5, DROPPED_SCRIPT, None, None),
    ]
    assert got[3].detail == {"source": "x"}


# ── Added by the tester (EAR-39) ───────────────────────────────────────────


async def test_a_script_run_logs_exploration_picks_with_their_positions_and_scores(
    conn: Connection, items: Items
) -> None:
    """End to end: the bandit's picks are ``exploration`` rows at the segments' positions."""
    from earbrief import profile as profiles
    from earbrief.llm import EMBEDDING_DIMS
    from earbrief.profile import PRIORS

    for i in range(1, 7):
        items.add(importance=4, topic=f"t{i}")
    for topic in ("octopus", "crypto", "banned"):
        items.add(importance=1, topic=topic)
    vector = [1.0] + [0.0] * (EMBEDDING_DIMS - 1)
    profiles.save_seed(conn, profiles.Seed(["general news"], vector, {}))
    conn.execute(
        text("UPDATE profile SET seeded_at = :at"),
        {"at": dt.datetime.combine(DAY, dt.time(12), tzinfo=dt.UTC)},
    )
    profiles.save_priors(
        conn,
        {"octopus": PRIORS["other"], "crypto": PRIORS["adjacent"], "banned": PRIORS["excluded"]},
    )

    await run(conn, FakeLLMClient([answer()]))

    logged = {r["story_id"]: r for r in rows(conn)}
    assert len(logged) == story_count(conn) == 9
    segs = conn.execute(
        text("""
            SELECT story_id, position, was_exploration, predicted_score
            FROM segments WHERE kind = 'story'
        """)
    ).all()
    assert sum(s.was_exploration for s in segs) == 2
    for s in segs:
        row = logged[s.story_id]
        assert row["outcome"] == (EXPLORATION if s.was_exploration else PICKED)
        assert row["position"] == s.position
        assert float(row["score"]) == pytest.approx(float(s.predicted_score))
    rest = [r for r in logged.values() if r["position"] is None]
    assert len(rest) == 3
    assert all(r["outcome"] == NOT_SELECTED and r["score"] is not None for r in rest)


async def test_rescripting_after_a_new_rule_replaces_the_rows_rather_than_adding(
    conn: Connection, items: Items
) -> None:
    ids = items.many(STORIES_AT_420 + 2)
    distinct_topics(conn)
    await run(conn, FakeLLMClient([answer()]))
    before = {r["story_id"]: r["outcome"] for r in rows(conn)}
    topic = conn.execute(
        text("SELECT topics[1] FROM items WHERE id = :id"), {"id": ids[0]}
    ).scalar_one()
    rule = Rule(scope=("topic", topic), action="exclude")
    preferences.store(conn, "no more", [rule], episode_id=None, listener_id=PRIMARY)

    await run(conn, FakeLLMClient([answer()]))

    after = {r["story_id"]: r["outcome"] for r in rows(conn)}
    assert set(after) == set(before)
    assert list(after.values()).count(PREFERENCE_EXCLUDE) == 1
    assert PREFERENCE_EXCLUDE not in before.values()
    total = conn.execute(
        text("SELECT count(*) FROM candidate_outcomes WHERE episode_date = :d"), {"d": DAY}
    ).scalar_one()
    assert total == len(after)


async def test_rescripting_a_day_with_a_grounding_drop_writes_the_same_rows(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 2)
    distinct_topics(conn)
    await run(conn, FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed]))
    first = rows(conn)

    await run(conn, FakeLLMClient([answer(spoil(0)), answer(spoil(0)), answer(), reframed]))

    assert rows(conn) == first
    assert DROPPED_GROUNDING in {r["outcome"] for r in first}


async def test_the_guest_listeners_run_leaves_the_primary_rows_untouched(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 1)
    distinct_topics(conn)
    cluster(conn, episode_date=DAY)
    await scripted(conn, PRIMARY)
    primary_before = rows(conn, PRIMARY)
    guest = create(conn, "guest").id

    await scripted(conn, guest)
    await scripted(conn, guest)

    assert rows(conn, PRIMARY) == primary_before
    guest_ids = {r["story_id"] for r in rows(conn, guest)}
    assert guest_ids == {r["story_id"] for r in primary_before}
    by_listener = dict(
        conn.execute(
            text("SELECT listener_id, count(*) FROM candidate_outcomes GROUP BY listener_id")
        ).all()
    )
    assert by_listener == {PRIMARY: len(primary_before), guest: len(guest_ids)}


def test_grep_treats_like_wildcards_as_text(conn: Connection, items: Items) -> None:
    items.add("Rates rise 5% today")
    items.add("Rates rise again")
    cluster(conn, episode_date=DAY)
    ids = conn.execute(text("SELECT id FROM stories")).scalars().all()
    candidate_log.write(
        conn, PRIMARY, DAY, [candidate_log.Entry(i, NOT_SELECTED, 0.1) for i in ids]
    )

    found = candidate_log.for_day(conn, PRIMARY, DAY, grep="5%")
    assert [r.title for r in found] == ["Rates rise 5% today"]
    assert candidate_log.for_day(conn, PRIMARY, DAY, grep="r_tes") == []


# ── Tester, fix round 1: caps recorded when they skip, not from end counters ──


def test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap() -> None:
    # Three Formula 1 stories fill the source's share and are the lowest normal
    # picks, so the exploration pick displaces one of them. That story was picked,
    # not skipped by the cap; a later, weaker Formula 1 story never outranked a pick.
    strong = [story(i, topic=f"t{i}", importance=5) for i in range(1, 4)]
    f1 = [story(i, source="Formula 1", topic=f"t{i}", importance=3) for i in range(4, 7)]
    late = story(30, source="Formula 1", topic="late", importance=1)
    weak = story(21, topic="octopus", importance=1)

    plain = decide([*strong, *f1, late])
    assert sum(p.story.source == "Formula 1" for p in plain.picks) == 3

    result = decide([*strong, *f1, late, weak], explore=["octopus"], explore_slots=1)

    assert [p.story.story_id for p in result.picks if p.exploration] == [21]
    displaced = {s.story_id for s in f1} - {p.story.story_id for p in result.picks}
    assert len(displaced) == 1
    (gone,) = displaced
    assert result.left_out[gone] == candidate_log.LeftOut(NOT_SELECTED)
    assert result.left_out[30].outcome == NOT_SELECTED


def test_an_analysis_story_that_would_not_have_made_the_cut_is_not_analysis_cap() -> None:
    stories = [story(1, claim_type="analysis", importance=5)]
    stories += [story(i, importance=4) for i in range(2, 9)]
    stories += [story(20, claim_type="analysis", importance=1)]

    result = decide(stories)

    assert 1 in {p.story.story_id for p in result.picks}
    assert result.left_out[20].outcome == NOT_SELECTED


def test_an_analysis_story_that_outranked_the_pick_is_analysis_cap() -> None:
    stories = [story(i, claim_type="analysis", importance=5) for i in (1, 2)]
    stories += [story(i, importance=4) for i in range(3, 10)]
    stories += [story(20, claim_type="analysis", importance=1)]

    result = decide(stories)

    assert result.left_out[2].outcome == ANALYSIS_CAP
    assert result.left_out[20].outcome == NOT_SELECTED


# ── The score terms in detail (EAR-B30a) ───────────────────────────────────


def test_entries_put_terms_rules_and_sources_in_picked_and_exploration_detail_only() -> None:
    terms = {
        1: {"similarity": 0.123456, "importance": 0.1, "rules": 0.05},
        2: {"similarity": 0.2, "rules": 0.0},
        3: {"similarity": 0.3, "rules": 0.0},
        4: {"similarity": 0.4, "rules": 0.0},
    }
    out = candidate_log.entries(
        [1, 2, 3, 4],
        scores={1: 1.0, 2: 0.9, 3: 0.8, 4: 0.7},
        left_out={4: candidate_log.LeftOut(NOT_SELECTED)},
        aired={1: (1, False), 2: (2, True)},
        tried={1, 2, 3},
        terms=terms,
        sources={1: 3, 2: 1, 3: 2, 4: 2},
    )
    by_id = {e.story_id: e for e in out}
    assert by_id[1].detail == {
        "terms": {"similarity": 0.1235, "importance": 0.1},
        "rules": 0.05,
        "sources": 3,
    }
    assert by_id[2].outcome == EXPLORATION
    assert by_id[2].detail == {"terms": {"similarity": 0.2}, "rules": 0.0, "sources": 1}
    assert by_id[3].outcome == DROPPED_SCRIPT and dict(by_id[3].detail) == {}
    assert by_id[4].outcome == NOT_SELECTED and dict(by_id[4].detail) == {}


async def test_a_script_run_records_terms_on_what_airs_and_a_rerun_rewrites_them(
    conn: Connection, items: Items
) -> None:
    items.many(STORIES_AT_420 + 3)
    distinct_topics(conn)
    await run(conn, FakeLLMClient([answer()]))
    first = rows(conn)

    picked = [r for r in first if r["outcome"] == PICKED]
    others = [r for r in first if r["outcome"] != PICKED]
    assert len(picked) == STORIES_AT_420 and others
    for r in picked:
        assert set(r["detail"]) == {"terms", "rules", "sources"}
        assert set(r["detail"]["terms"]) == {
            "similarity",
            "importance",
            "recency",
            "trust",
            "corroboration",
            "follow_up",
        }
        assert r["detail"]["sources"] >= 1
        total = sum(r["detail"]["terms"].values()) + r["detail"]["rules"]
        assert total == pytest.approx(float(r["score"]), abs=1e-3)
    assert all("terms" not in r["detail"] for r in others)

    conn.execute(text("UPDATE candidate_outcomes SET detail = '{\"stale\": 1}'"))
    await run(conn, FakeLLMClient([answer(signoff="A new sign-off.")]))
    assert rows(conn) == first


async def test_a_failure_building_the_detail_still_lets_the_episode_finish(
    conn: Connection,
    items: Items,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    items.many(STORIES_AT_420)
    distinct_topics(conn)
    real = candidate_log.entries

    def broken(*args: Any, **kwargs: Any) -> list[Any]:
        kwargs["terms"] = {sid: {"similarity": "not a number"} for sid in kwargs["scores"]}
        return real(*args, **kwargs)

    monkeypatch.setattr(candidate_log, "entries", broken)

    with caplog.at_level(logging.WARNING, logger="earbrief.candidates"):
        report = await run(conn, FakeLLMClient([answer()]))

    assert "could not write the candidate log" in caplog.text
    assert report.segments_written == STORIES_AT_420 + 2
    assert rows(conn) == []
