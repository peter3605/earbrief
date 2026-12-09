"""The credibility rules: each rule on its own, then through the real stages.

The pure tests pin the boundaries. The database tests check that the facts the
rules key on really arrive from clustering and the script stage's query.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.cluster import cluster
from earbrief.eligibility import Story as EligibilityStory
from earbrief.eligibility import eligible, exclusion, is_parent_story_update, partition
from earbrief.ingest import load_fetchable_sources
from earbrief.llm import FakeLLMClient, LLMRequest
from earbrief.script import RULES, NotEnoughStoriesError, load_candidates, prompt_payload
from earbrief.sources import load_sources, sync_sources
from test_script import DAY, NOON, Items, answer, run, segments

pytestmark = pytest.mark.anyio

NEXT_DAY = DAY + dt.timedelta(days=1)


def story(story_id: int = 1, **overrides: Any) -> EligibilityStory:
    fields: dict[str, Any] = {
        "story_id": story_id,
        "claim_type": "reported_fact",
        "independent_source_count": 2,
        "max_trust": Decimal("0.80"),
        "parent_story_id": None,
        "last_seen_at": NOON,
        "last_aired_on": None,
    }
    return EligibilityStory(**fields | overrides)


# ── Claim type ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("claim_type", ["reported_fact", "analysis", "opinion"])
def test_other_claim_types_are_eligible(claim_type: str) -> None:
    assert exclusion(story(claim_type=claim_type), DAY) is None


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"independent_source_count": 5, "max_trust": Decimal("0.99")},
        {"parent_story_id": 9, "last_aired_on": DAY - dt.timedelta(days=1)},
    ],
)
def test_speculation_is_never_eligible(overrides: dict[str, Any]) -> None:
    assert exclusion(story(claim_type="speculation", **overrides), DAY) == "speculation"


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"independent_source_count": 5, "max_trust": Decimal("0.99")},
        {"parent_story_id": 9, "last_aired_on": DAY - dt.timedelta(days=1)},
    ],
)
def test_a_quiz_or_listicle_is_never_eligible(overrides: dict[str, Any]) -> None:
    """Normalize marks quizzes, puzzles and listicles ``not_news`` (EAR-B19)."""
    assert exclusion(story(claim_type="not_news", **overrides), DAY) == "not_news"


# ── Single-source rule ─────────────────────────────────────────────────────


@pytest.mark.parametrize("trust", ["0.00", "0.80", "0.84"])
def test_a_single_source_below_the_threshold_is_excluded(trust: str) -> None:
    candidate = story(independent_source_count=1, max_trust=Decimal(trust))

    assert exclusion(candidate, DAY) == "single_source"


@pytest.mark.parametrize("trust", ["0.85", "0.86", "1.00"])
def test_a_single_source_at_the_threshold_runs_with_attribution(trust: str) -> None:
    candidate = story(independent_source_count=1, max_trust=Decimal(trust))

    assert exclusion(candidate, DAY) is None
    assert candidate.needs_attribution


def test_corroboration_lifts_the_single_source_rule() -> None:
    candidate = story(independent_source_count=2, max_trust=Decimal("0.50"))

    assert exclusion(candidate, DAY) is None
    assert not candidate.needs_attribution


# ── Recently aired ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("days_ago", [1, 3, 7])
def test_a_story_aired_within_seven_days_is_excluded(days_ago: int) -> None:
    candidate = story(last_aired_on=DAY - dt.timedelta(days=days_ago))

    assert exclusion(candidate, DAY) == "recently_aired"


def test_a_story_aired_eight_days_ago_may_run() -> None:
    assert exclusion(story(last_aired_on=DAY - dt.timedelta(days=8)), DAY) is None


def test_a_story_that_gained_reporting_without_a_parent_stays_excluded() -> None:
    candidate = story(last_aired_on=DAY - dt.timedelta(days=2), last_seen_at=NOON)

    assert exclusion(candidate, DAY) == "recently_aired"


def test_a_parent_story_update_may_run_again() -> None:
    candidate = story(
        parent_story_id=9, last_aired_on=DAY - dt.timedelta(days=1), last_seen_at=NOON
    )

    assert is_parent_story_update(candidate)
    assert exclusion(candidate, DAY) is None


def test_a_follow_up_with_nothing_new_does_not_repeat() -> None:
    candidate = story(parent_story_id=9, last_aired_on=NOON.date(), last_seen_at=NOON)

    assert not is_parent_story_update(candidate)
    assert exclusion(candidate, NEXT_DAY) == "recently_aired"


def test_a_follow_up_that_never_aired_may_run() -> None:
    assert exclusion(story(parent_story_id=9), DAY) is None


def test_update_dates_are_compared_in_utc() -> None:
    # 01:00 on the 9th in UTC is still the evening of the 8th in Washington.
    late = dt.datetime(2026, 11, 8, 20, tzinfo=dt.timezone(dt.timedelta(hours=-5)))

    assert is_parent_story_update(story(parent_story_id=9, last_aired_on=DAY, last_seen_at=late))


def test_eligible_keeps_order_and_reports_what_it_dropped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="earbrief.eligibility")
    stories = [
        story(1),
        story(2, claim_type="speculation"),
        story(3, independent_source_count=1),
        story(4),
        story(5, claim_type="not_news"),
    ]

    assert [s.story_id for s in eligible(stories, DAY)] == [1, 4]
    assert "2 eligible, 3 excluded (not_news:1 single_source:1 speculation:1)" in caplog.text


# ── Through the real stages ────────────────────────────────────────────────


@pytest.fixture
def outlet(conn: Connection, new_source: NewSource) -> Items:
    return Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.8))


@pytest.fixture
def other_outlet(conn: Connection, new_source: NewSource) -> Items:
    items = Items(conn, new_source("BBC", source_class="outlet", trust_score=0.8))
    items.n = 1000  # default axes must not collide across sources, and must stay under 1536
    return items


@pytest.fixture
def trusted(conn: Connection, new_source: NewSource) -> Items:
    items = Items(conn, new_source("Reuters", trust_score=0.85))
    items.n = 500
    return items


def aired(conn: Connection) -> set[int]:
    return {r["item_id"] for r in segments(conn) if r["kind"] == "story"}


def test_only_allowlisted_sources_are_read(conn: Connection, new_source: NewSource) -> None:
    allowed = new_source("Guardian", url="https://example.invalid/allowed")
    new_source("Switched off", url="https://example.invalid/off", enabled=False)

    assert [source.id for source in load_fetchable_sources(conn)] == [allowed]


async def test_a_low_trust_single_source_never_reaches_the_prompt(
    conn: Connection, outlet: Items, trusted: Items
) -> None:
    excluded = outlet.add(importance=5)
    kept = trusted.add(importance=1)

    await run(conn, FakeLLMClient([answer()]))

    assert aired(conn) == {kept}
    assert excluded not in aired(conn)


async def test_a_quiz_never_reaches_the_prompt_however_important(
    conn: Connection, outlet: Items, other_outlet: Items, trusted: Items
) -> None:
    quiz = trusted.add("Quiz to identify Formula 1 tracks from single images",
                       importance=5, claim_type="not_news")  # fmt: skip
    kept = outlet.add(axis=4, importance=1)
    other_outlet.add(axis=4, importance=1)

    await run(conn, FakeLLMClient([answer()]))

    assert quiz not in aired(conn)
    assert len(aired(conn)) == 1
    assert aired(conn) <= {kept, kept + 1}


async def test_a_day_of_only_low_trust_single_sources_makes_no_call(
    conn: Connection, outlet: Items
) -> None:
    outlet.many(3)

    with pytest.raises(NotEnoughStoriesError):
        await run(conn, FakeLLMClient([]))


async def test_corroboration_by_two_outlets_makes_a_story_eligible(
    conn: Connection, outlet: Items, other_outlet: Items
) -> None:
    first = outlet.add(axis=1)
    other_outlet.add(axis=1)

    await run(conn, FakeLLMClient([answer()]))

    assert len(aired(conn)) == 1
    assert aired(conn) <= {first, first + 1}


async def test_two_outlets_citing_one_report_count_once(
    conn: Connection, outlet: Items, other_outlet: Items
) -> None:
    outlet.add(axis=1, cites_source="Politico")
    other_outlet.add(axis=1, cites_source="Politico")

    with pytest.raises(NotEnoughStoriesError):
        await run(conn, FakeLLMClient([]))


async def test_the_prompt_flags_a_single_source_story_and_says_what_to_do(
    conn: Connection, outlet: Items, other_outlet: Items, trusted: Items
) -> None:
    single = trusted.add(importance=5)
    outlet.add(axis=7, importance=1)
    other_outlet.add(axis=7, importance=1)
    seen: list[dict[str, Any]] = []
    reply = answer()

    def capture(request: LLMRequest) -> str:
        seen.append(prompt_payload(request))
        return reply(request)

    await run(conn, FakeLLMClient([capture]))

    flags = [s["needs_attribution"] for s in seen[0]["stories"]]
    # The corroborated story leads (EAR-43); the single-source one follows it.
    assert flags == [False, True]
    assert single in aired(conn)
    assert "needs_attribution" in RULES


async def _air_first_day(conn: Connection, source: Items) -> int:
    """Air one story on ``DAY``, returning its canonical item."""
    item = source.add(axis=3)
    await run(conn, FakeLLMClient([answer()]))
    return item


def link_parent(conn: Connection, source: Items, item: int) -> None:
    """Give the story of ``item`` a parent story."""
    parent = conn.execute(
        text("""
            INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at,
                                 independent_source_count, max_trust, embedding)
            SELECT canonical_item_id, first_seen_at - interval '5 days',
                   last_seen_at - interval '5 days', 1, max_trust, embedding
            FROM stories WHERE canonical_item_id = :item
            RETURNING id
        """),
        {"item": item},
    ).scalar_one()
    conn.execute(
        text("""
            UPDATE stories SET parent_story_id = :parent
            WHERE canonical_item_id = :item AND id <> :parent
        """),
        {"parent": parent, "item": item},
    )


async def test_a_follow_up_with_newer_reporting_airs_again(
    conn: Connection, trusted: Items
) -> None:
    item = await _air_first_day(conn, trusted)
    link_parent(conn, trusted, item)
    trusted.add(axis=3, published_at=NOON + dt.timedelta(days=1))

    report = await run(conn, FakeLLMClient([answer()]), date=NEXT_DAY)

    assert report.picked == 1


async def test_an_aired_story_with_newer_reporting_but_no_parent_does_not(
    conn: Connection, trusted: Items
) -> None:
    await _air_first_day(conn, trusted)
    trusted.add(axis=3, published_at=NOON + dt.timedelta(days=1))

    with pytest.raises(NotEnoughStoriesError):
        await run(conn, FakeLLMClient([]), date=NEXT_DAY)


async def test_a_follow_up_with_nothing_new_is_not_repeated_the_next_day(
    conn: Connection, trusted: Items
) -> None:
    item = await _air_first_day(conn, trusted)
    link_parent(conn, trusted, item)

    with pytest.raises(NotEnoughStoriesError):
        await run(conn, FakeLLMClient([]), date=NEXT_DAY)


# ── Sports corroboration from the real allowlist (EAR-38) ──────────────────


def _allowlist_ids(conn: Connection, *names: str) -> list[int]:
    """Sync the checked-in allowlist and return the source ids for ``names``."""
    sync_sources(conn, load_sources())
    return [
        conn.execute(text("SELECT id FROM sources WHERE name = :n"), {"n": name}).scalar_one()
        for name in names
    ]


def test_espn_alone_on_an_nfl_game_is_single_source_and_excluded(conn: Connection) -> None:
    (espn,) = _allowlist_ids(conn, "ESPN NFL")
    Items(conn, espn).add("Panthers beat Buccaneers 38-20", axis=11)
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert kept == []
    assert list(reasons.values()) == ["single_source"]


@pytest.mark.parametrize("second", ["New York Post NFL", "Pro Football Talk"])
def test_espn_and_a_second_outlet_on_one_nfl_game_make_one_eligible_story(
    conn: Connection, second: str
) -> None:
    espn, other = _allowlist_ids(conn, "ESPN NFL", second)
    Items(conn, espn).add("Panthers beat Buccaneers 38-20", axis=11)
    Items(conn, other).add("Panthers crush Bucs on Monday night", axis=11)
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert reasons == {}
    assert len(kept) == 1
    assert kept[0].independent_source_count == 2


# ── Tester additions (EAR-38): no laundering across the new sports outlets ──


def test_a_post_item_crediting_ap_still_corroborates_espn(conn: Connection) -> None:
    """The yaml's claim: a Post-run AP recap counts as AP, an outlet other than ESPN."""
    espn, post = _allowlist_ids(conn, "ESPN NFL", "New York Post NFL")
    Items(conn, espn).add("Panthers beat Buccaneers 38-20", axis=11)
    Items(conn, post).add("Panthers beat Buccaneers 38-20", axis=11, cites_source="AP")
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert reasons == {}
    assert [s.independent_source_count for s in kept] == [2]


def test_a_post_item_crediting_espn_does_not_corroborate_espn(conn: Connection) -> None:
    """No laundering (design §3.5): the Post re-running ESPN's report is still only ESPN."""
    espn, post = _allowlist_ids(conn, "ESPN NFL", "New York Post NFL")
    Items(conn, espn).add("Panthers beat Buccaneers 38-20", axis=11)
    Items(conn, post).add("Panthers beat Buccaneers 38-20", axis=11, cites_source="ESPN")
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert kept == []
    assert list(reasons.values()) == ["single_source"]


def test_two_post_items_crediting_one_report_count_once(conn: Connection) -> None:
    nfl, pft = _allowlist_ids(conn, "New York Post NFL", "Pro Football Talk")
    Items(conn, nfl).add("Panthers beat Buccaneers 38-20", axis=11, cites_source="AP")
    Items(conn, pft).add("Panthers beat Buccaneers 38-20", axis=11, cites_source="AP")
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert kept == []
    assert list(reasons.values()) == ["single_source"]


def test_one_publisher_across_two_of_its_feeds_is_one_outlet(conn: Connection) -> None:
    """The Post is one publisher; its NFL and NBA feeds carrying one story are not two outlets."""
    nfl, nba = _allowlist_ids(conn, "New York Post NFL", "New York Post NBA")
    Items(conn, nfl).add("Post column on the weekend in sports", axis=11)
    Items(conn, nba).add("Post column on the weekend in sports", axis=11)
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert kept == []
    assert list(reasons.values()) == ["single_source"]


def test_a_post_item_crediting_pro_football_talk_does_not_corroborate_it(conn: Connection) -> None:
    """A credit naming a feed resolves to that feed's publisher, so a re-run is one outlet."""
    pft, post = _allowlist_ids(conn, "Pro Football Talk", "New York Post NFL")
    Items(conn, pft).add("Panthers beat Buccaneers 38-20", axis=11)
    credit = "Pro Football Talk"
    Items(conn, post).add("Panthers beat Buccaneers 38-20", axis=11, cites_source=credit)
    cluster(conn, episode_date=DAY)

    kept, reasons = partition(load_candidates(conn, DAY), DAY)

    assert kept == []
    assert list(reasons.values()) == ["single_source"]
