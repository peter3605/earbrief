"""Stage 3: clustering items into stories and counting independent sources.

Vectors are built by hand, because ``fake_embedding`` is hash-based and can only
say "identical" or "unrelated". ``vector(axis, angle)`` sits ``angle`` radians
off a basis axis, so two vectors on one axis have a known cosine similarity.
"""

from __future__ import annotations

import datetime as dt
import itertools
import logging
import math
import random
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.cluster import (
    _BEST_STORY,
    BELOW_HISTOGRAM,
    ClusterConfig,
    Member,
    canonical,
    cluster,
    independent_source_count,
    main,
    outlet_key,
    publisher_aliases,
    similarity_bucket,
)
from earbrief.llm import EMBEDDING_DIMS
from earbrief.sources import load_sources, sync_sources

DAY = dt.date(2026, 11, 8)
NOON = dt.datetime(2026, 11, 8, 12, tzinfo=dt.UTC)
_ids = itertools.count(1)

#: The cosine similarity of ``vector(a, x)`` and ``vector(a, y)`` is cos(x - y).
CLOSE = 0.1  # similarity 0.995 against the bare axis
SIMILARITY_0_80 = math.acos(0.80)


def vector(axis: int, angle: float = 0.0) -> str:
    """A unit vector ``angle`` radians off ``axis``, toward the last dimension."""
    values = [0.0] * EMBEDDING_DIMS
    values[axis] = math.cos(angle)
    values[-1] = math.sin(angle)
    return "[" + ",".join(str(v) for v in values) + "]"


def add_item(
    conn: Connection,
    source_id: int,
    embedding: str,
    *,
    at: dt.datetime = NOON,
    cites_source: str | None = None,
    summary: str = "One event happened. It was reported.",
) -> int:
    n = next(_ids)
    raw_id = conn.execute(
        text("""
            INSERT INTO raw_items (source_id, external_id, url, raw_title, published_at,
                                   content_hash)
            VALUES (:source_id, :ext, :url, 'raw', :at, :hash)
            RETURNING id
        """),
        {
            "source_id": source_id,
            "ext": f"ext-{n}",
            "url": f"https://example.invalid/{n}",
            "at": at,
            "hash": f"hash-{n}",
        },
    ).scalar_one()
    return conn.execute(
        text("""
            INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                               claim_type, cites_source, importance, embedding, model_version)
            VALUES (:raw_id, :title, :summary, '{general}', '[]', 'news', 'reported_fact',
                    :cites_source, 3, CAST(:embedding AS vector), 'test')
            RETURNING id
        """),
        {
            "raw_id": raw_id,
            "title": f"Headline {n}",
            "summary": summary,
            "cites_source": cites_source,
            "embedding": embedding,
        },
    ).scalar_one()


def stories(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("""
            SELECT st.id, st.canonical_item_id, st.independent_source_count, st.max_trust,
                   st.parent_story_id, st.first_seen_at, st.last_seen_at,
                   (SELECT array_agg(si.item_id ORDER BY si.item_id)
                    FROM story_items si WHERE si.story_id = st.id) AS item_ids
            FROM stories st ORDER BY st.id
        """)
    ).mappings()
    return [dict(r) for r in rows]


# ── The fixture day from the story's acceptance criteria ───────────────────


def test_three_outlets_on_one_event_form_one_story_with_three_sources(
    conn: Connection, new_source: NewSource
) -> None:
    items = [
        add_item(conn, new_source("Reuters"), vector(0)),
        add_item(conn, new_source("BBC"), vector(0, CLOSE)),
        add_item(conn, new_source("Guardian"), vector(0, -CLOSE)),
    ]

    report = cluster(conn, episode_date=DAY)

    only = stories(conn)
    assert len(only) == 1
    assert only[0]["independent_source_count"] == 3
    assert only[0]["item_ids"] == sorted(items)
    assert report.stories_created == 1
    assert report.items_joined == 2


def test_two_outlets_citing_one_original_report_count_as_one(
    conn: Connection, new_source: NewSource
) -> None:
    add_item(conn, new_source("Guardian"), vector(0), cites_source="The Athletic")
    add_item(conn, new_source("BBC"), vector(0, CLOSE), cites_source="the athletic")

    cluster(conn, episode_date=DAY)

    only = stories(conn)
    assert len(only) == 1
    assert only[0]["independent_source_count"] == 1


def test_an_outlet_and_one_citing_it_count_as_one(conn: Connection, new_source: NewSource) -> None:
    add_item(conn, new_source("The Athletic"), vector(0))
    add_item(conn, new_source("BBC"), vector(0, CLOSE), cites_source="Athletic")

    cluster(conn, episode_date=DAY)

    assert stories(conn)[0]["independent_source_count"] == 1


def test_a_follow_up_within_seven_days_links_its_parent(
    conn: Connection, new_source: NewSource
) -> None:
    source = new_source()
    add_item(conn, source, vector(0), at=NOON - dt.timedelta(days=4))
    cluster(conn, episode_date=DAY - dt.timedelta(days=4))
    parent = stories(conn)[0]

    add_item(conn, source, vector(0, CLOSE))
    report = cluster(conn, episode_date=DAY)

    follow_up = stories(conn)[1]
    assert follow_up["parent_story_id"] == parent["id"]
    assert parent["parent_story_id"] is None
    assert report.parents_linked == 1


# ── Boundaries ─────────────────────────────────────────────────────────────


def test_a_story_older_than_seven_days_is_not_a_parent(
    conn: Connection, new_source: NewSource
) -> None:
    source = new_source()
    add_item(conn, source, vector(0), at=NOON - dt.timedelta(days=8))
    cluster(conn, episode_date=DAY - dt.timedelta(days=8))

    add_item(conn, source, vector(0, CLOSE))
    cluster(conn, episode_date=DAY)

    assert stories(conn)[1]["parent_story_id"] is None


def test_an_unrelated_recent_story_is_not_a_parent(conn: Connection, new_source: NewSource) -> None:
    source = new_source()
    add_item(conn, source, vector(0), at=NOON - dt.timedelta(days=4))
    cluster(conn, episode_date=DAY - dt.timedelta(days=4))

    add_item(conn, source, vector(1))
    cluster(conn, episode_date=DAY)

    assert stories(conn)[1]["parent_story_id"] is None


def test_a_story_from_before_the_window_is_not_merged_into(
    conn: Connection, new_source: NewSource
) -> None:
    source = new_source()
    add_item(conn, source, vector(0), at=NOON - dt.timedelta(days=3))
    cluster(conn, episode_date=DAY - dt.timedelta(days=3))

    add_item(conn, source, vector(0))
    cluster(conn, episode_date=DAY)

    assert len(stories(conn)) == 2


def test_items_outside_the_window_are_left_alone(conn: Connection, new_source: NewSource) -> None:
    source = new_source()
    add_item(conn, source, vector(0), at=NOON - dt.timedelta(days=3))
    add_item(conn, source, vector(1), at=NOON + dt.timedelta(days=1))

    assert cluster(conn, episode_date=DAY).considered == 0
    assert stories(conn) == []


def test_unrelated_items_stay_separate(conn: Connection, new_source: NewSource) -> None:
    source = new_source()
    add_item(conn, source, vector(0))
    add_item(conn, source, vector(1))

    cluster(conn, episode_date=DAY)

    assert [s["independent_source_count"] for s in stories(conn)] == [1, 1]


@pytest.mark.parametrize(("threshold", "expected"), [(0.82, 2), (0.75, 1)])
def test_the_threshold_is_config(
    conn: Connection, new_source: NewSource, threshold: float, expected: int
) -> None:
    source = new_source()
    add_item(conn, source, vector(0))
    add_item(conn, source, vector(0, SIMILARITY_0_80))

    cluster(conn, episode_date=DAY, config=ClusterConfig(threshold=threshold))

    assert len(stories(conn)) == expected


def test_threshold_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLUSTER_THRESHOLD", "0.9")
    assert ClusterConfig.from_env().threshold == 0.9

    monkeypatch.delenv("CLUSTER_THRESHOLD")
    assert ClusterConfig.from_env().threshold == 0.86


# ── Aggregates ─────────────────────────────────────────────────────────────


def test_the_story_takes_its_canonical_item_trust_and_times_from_its_members(
    conn: Connection, new_source: NewSource
) -> None:
    earlier = NOON - dt.timedelta(hours=6)
    add_item(conn, new_source("Blog", trust_score=0.6), vector(0), at=earlier)
    wire = add_item(conn, new_source("Reuters", trust_score=0.95), vector(0, CLOSE))

    cluster(conn, episode_date=DAY)

    only = stories(conn)[0]
    assert only["canonical_item_id"] == wire
    assert only["max_trust"] == Decimal("0.95")
    assert only["first_seen_at"] == earlier
    assert only["last_seen_at"] == NOON
    same_vector = conn.execute(
        text("""
            SELECT st.embedding = i.embedding
            FROM stories st JOIN items i ON i.id = st.canonical_item_id
        """)
    ).scalar()
    assert same_vector is True


def test_equal_trust_prefers_the_longest_summary(conn: Connection, new_source: NewSource) -> None:
    add_item(conn, new_source("Reuters"), vector(0), summary="Short.")
    longer = add_item(conn, new_source("BBC"), vector(0, CLOSE), summary="A longer summary.")

    cluster(conn, episode_date=DAY)

    assert stories(conn)[0]["canonical_item_id"] == longer


# ── Re-runs and existing stories ───────────────────────────────────────────


def test_a_rerun_changes_nothing(conn: Connection, new_source: NewSource) -> None:
    add_item(conn, new_source("Reuters"), vector(0))
    add_item(conn, new_source("BBC"), vector(0, CLOSE))
    cluster(conn, episode_date=DAY)
    before = stories(conn)

    report = cluster(conn, episode_date=DAY)

    assert report.considered == 0
    assert stories(conn) == before


def test_a_later_item_joins_a_story_a_segment_already_points_at(
    conn: Connection, new_source: NewSource
) -> None:
    add_item(conn, new_source("Reuters"), vector(0))
    cluster(conn, episode_date=DAY)
    story = stories(conn)[0]
    episode = conn.execute(
        text("INSERT INTO episodes (episode_date, status) VALUES (:d, 'scripted') RETURNING id"),
        {"d": DAY},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text, est_seconds)
            VALUES (:e, :s, 'story', 0, 'text', 60)
        """),
        {"e": episode, "s": story["id"]},
    )

    add_item(conn, new_source("BBC"), vector(0, CLOSE), at=NOON + dt.timedelta(hours=1))
    cluster(conn, episode_date=DAY)

    after = stories(conn)
    assert [s["id"] for s in after] == [story["id"]]
    assert after[0]["independent_source_count"] == 2


# ── Observability and the exact scan ───────────────────────────────────────


def test_each_run_logs_the_similarity_distribution(
    conn: Connection, new_source: NewSource, caplog: pytest.LogCaptureFixture
) -> None:
    source = new_source()
    add_item(conn, source, vector(0))
    add_item(conn, source, vector(0))
    add_item(conn, source, vector(1))

    with caplog.at_level(logging.INFO, logger="earbrief.cluster"):
        report = cluster(conn, episode_date=DAY)

    assert report.similarities == {"0.95": 1, BELOW_HISTOGRAM: 1}
    assert f"{BELOW_HISTOGRAM}:1 0.95:1" in caplog.text


def test_the_similarity_search_never_uses_the_approximate_index(
    conn: Connection, new_source: NewSource
) -> None:
    item = add_item(conn, new_source(), vector(0))
    conn.execute(text("SET LOCAL enable_seqscan = off"))

    plan = conn.execute(
        text("EXPLAIN " + _BEST_STORY.text),
        {
            "item_id": item,
            "since": NOON - dt.timedelta(days=2),
            "until": NOON + dt.timedelta(days=1),
        },
    ).scalars()

    assert not any("stories_embedding_idx" in line for line in plan)


# ── Pure rules ─────────────────────────────────────────────────────────────


def member(
    item_id: int = 1,
    source: str = "Reuters",
    *,
    trust: str = "0.90",
    summary_length: int = 10,
    cites_source: str | None = None,
) -> Member:
    return Member(item_id, source, Decimal(trust), summary_length, cites_source, NOON)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("The Guardian", "guardian"),
        ("the  Guardian!", "Guardian"),
        ("New York Times", "new-york times"),
    ],
)
def test_outlet_names_compare_however_they_are_written(a: str, b: str) -> None:
    assert outlet_key(a) == outlet_key(b)


def test_an_outlet_named_only_the_keeps_its_name() -> None:
    assert outlet_key("The") == "the"


def test_the_same_outlet_twice_counts_once() -> None:
    assert independent_source_count([member(1), member(2)]) == 1


def test_a_full_tie_picks_the_lowest_id() -> None:
    assert canonical([member(2), member(1)]).item_id == 1


@pytest.mark.parametrize(
    ("similarity", "bucket"),
    [
        (0.49, BELOW_HISTOGRAM),
        (-0.2, BELOW_HISTOGRAM),
        (math.nan, BELOW_HISTOGRAM),
        (0.5, "0.50"),
        (0.83, "0.80"),
        (1.0, "0.95"),
    ],
)
def test_similarity_buckets(similarity: float, bucket: str) -> None:
    assert similarity_bucket(similarity) == bucket


def test_the_command_rejects_a_bad_date(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--date", "yesterday"])


ALIASES = {
    outlet_key("ESPN NFL"): outlet_key("ESPN"),
    outlet_key("ESPN NBA"): outlet_key("ESPN"),
    outlet_key("New York Post NFL"): outlet_key("New York Post"),
    outlet_key("Pro Football Talk"): outlet_key("NBC Sports"),
    outlet_key("NPR News"): outlet_key("NPR"),
}


def test_two_feeds_of_one_publisher_count_as_one_outlet() -> None:
    members = [member(1, "ESPN NFL"), member(2, "ESPN NBA")]
    assert independent_source_count(members, ALIASES) == 1


def test_a_credit_matches_a_publisher() -> None:
    members = [member(1, "ESPN NFL"), member(2, "New York Post NFL", cites_source="ESPN")]
    assert independent_source_count(members, ALIASES) == 1


def test_a_credit_naming_a_feed_matches_that_feeds_own_items() -> None:
    credit = "Pro Football Talk"
    pft = [member(1, credit), member(2, "New York Post NFL", cites_source=credit)]
    assert independent_source_count(pft, ALIASES) == 1
    npr = [member(1, "NPR News"), member(2, "Guardian World", cites_source="NPR News")]
    assert independent_source_count(npr, ALIASES) == 1


def test_a_source_without_a_publisher_is_its_own_outlet() -> None:
    members = [member(1, "Guardian World"), member(2, "NPR News")]
    assert independent_source_count(members, ALIASES) == 2
    assert independent_source_count([member(1, "Reuters"), member(2, "Reuters")], ALIASES) == 1


# ── Tester additions (EAR-38 fix round 2): the count can only fall ─────────


def _old_count(members: Sequence[Member]) -> int:
    """The count before decision 0001, written out independently of cluster.py."""
    return len({outlet_key(m.cites_source or m.source) for m in members})


def _allowlist_aliases() -> dict[str, str]:
    return {
        outlet_key(spec.name): outlet_key(spec.publisher)
        for spec in load_sources()
        if spec.publisher is not None
    }


def _allowlist_names() -> list[str]:
    """Every name an item's source or credit could carry, plus near misses."""
    specs = load_sources()
    names = {spec.name for spec in specs} | {s.publisher for s in specs if s.publisher}
    return sorted(names | {"AP", "Reuters", "the ESPN", "ProFootballTalk", "PFT", "npr news"})


def _members(rng: random.Random, names: Sequence[str], size: int) -> list[Member]:
    sources = [s.name for s in load_sources()]
    return [
        member(i, rng.choice(sources), cites_source=rng.choice([None, *names]))
        for i in range(1, size + 1)
    ]


def test_publisher_aliases_never_raise_a_count_over_the_real_allowlist() -> None:
    """Property: with the checked-in publishers, no set of items counts higher than before.

    Every (source, credit) pair against every other pair, then seeded random
    stories of up to eight items.
    """
    aliases = _allowlist_aliases()
    assert aliases, "the allowlist names publishers, so the map is not empty"
    names = _allowlist_names()
    sources = [s.name for s in load_sources()]
    pairs = [member(1, s, cites_source=c) for s in sources for c in (None, *names)]

    fell = 0
    for a in pairs:
        for b in pairs:
            both = [a, Member(2, b.source, b.trust, 10, b.cites_source, NOON)]
            new, old = independent_source_count(both, aliases), _old_count(both)
            assert new <= old, (a, b)
            fell += new < old
    rng = random.Random(38)
    for _ in range(3000):
        members = _members(rng, names, rng.randint(1, 8))
        assert independent_source_count(members, aliases) <= _old_count(members), members
    assert fell > 0, "some pairs must actually fall, or the aliases do nothing"


def test_items_touching_no_aliased_name_count_exactly_as_before() -> None:
    aliases = _allowlist_aliases()
    names = [n for n in _allowlist_names() if outlet_key(n) not in aliases]
    sources = [s.name for s in load_sources() if outlet_key(s.name) not in aliases]
    rng = random.Random(380)
    for _ in range(2000):
        members = [
            member(i, rng.choice(sources), cites_source=rng.choice([None, *names]))
            for i in range(1, rng.randint(1, 8) + 1)
        ]
        assert independent_source_count(members, aliases) == _old_count(members), members
        assert independent_source_count(members) == _old_count(members)


def test_the_database_publisher_map_matches_the_allowlist(conn: Connection) -> None:
    sync_sources(conn, load_sources())
    assert publisher_aliases(conn) == _allowlist_aliases()
    assert publisher_aliases(conn)[outlet_key("Pro Football Talk")] == "nbc sports"


def test_a_stored_count_is_the_aliased_count_and_never_above_the_old_one(
    conn: Connection,
) -> None:
    """Through ``cluster``: one story of mixed feeds and credits on the real allowlist."""
    sync_sources(conn, load_sources())
    ids = dict(conn.execute(text("SELECT name, id FROM sources")).tuples().all())
    items = [
        ("ESPN NFL", None),
        ("ESPN NBA", None),
        ("New York Post NFL", "Pro Football Talk"),
        ("Pro Football Talk", None),
        ("New York Post NBA", "ESPN"),
        ("NPR News", None),
        ("New York Post NHL", "NPR News"),
    ]
    for name, credit in items:
        add_item(conn, ids[name], vector(5), cites_source=credit)
    cluster(conn, episode_date=DAY)

    (only,) = stories(conn)
    members = [member(i, name, cites_source=c) for i, (name, c) in enumerate(items, 1)]
    assert _old_count(members) == 5
    # ESPN x3 (two feeds and a credit), NBC Sports x2, NPR x2 -> three outlets.
    assert only["independent_source_count"] == 3
