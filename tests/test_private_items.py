"""Forwarded newsletters are private to the primary listener (EAR-50).

Spec: ``docs/specs/private-items.md``. Covers:

- **Counting** — for another listener a newsletter is not an outlet and not a trust score, so
  a story backed by a feed and a newsletter is single-source for them and corroborated for the
  primary; a story only a newsletter backs is not their candidate at all.
- **The representative item** — a story whose canonical item is a newsletter reads from the best
  visible member for another listener, and the segment records it, so show notes, feedback,
  chapters, ``/listen`` and the admin page never show the newsletter's title or link.
- **The primary is unchanged** — candidates equal the stored columns, with and without email
  items, and the segment records the canonical item; old segments with no ``item_id`` still show it.
- **Recency and vector** (EAR-50b) — another listener's `last_seen_at` and embedding come from
  the items they can see: a newsletter does not keep a story in their window, bring back a
  follow-up they heard, or lend them its vector.
- **Same date, same result** (EI-6), and the 0020 migration over existing rows.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import profile as profiles
from earbrief.cluster import cluster
from earbrief.eligibility import partition
from earbrief.listeners import PRIMARY, create
from earbrief.llm import FakeLLMClient, TokenBudget
from earbrief.script import load_candidates, load_stories, prompt_payload, script
from earbrief.web.app import WebConfig, admin_context
from test_multi_listener import (
    ENV_TOKEN,
    add_listener,
    client,
    listener_id,
    service_env,
    web_config,
)
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY, NOON, Items, answer
from test_web import published

__all__ = ["service_env", "web_config"]

FEED_TITLE = "Feed headline on the quake"
LETTER_TITLE = "Paid newsletter scoop on the quake"


def make(
    conn: Connection, new_source: NewSource, *, feed_trust: float = 0.9, letter_trust: float = 0.95
) -> tuple[Items, Items]:
    """A feed source and a newsletter source, each with items of their own."""
    feed = new_source("Wire Feed", source_class="outlet", trust_score=feed_trust)
    letter = new_source(
        "Capital Briefing", kind="email", source_class="newsletter", url=None,
        trust_score=letter_trust,
    )  # fmt: skip
    return Items(conn, feed), Items(conn, letter)


def forwarded(conn: Connection) -> None:
    """Mark every item of an email source as the primary's, as ``email_in.store`` does."""
    conn.execute(
        text("""
            UPDATE raw_items SET listener_id = :l
            WHERE source_id IN (SELECT id FROM sources WHERE kind = 'email')
        """),
        {"l": PRIMARY},
    )
    conn.execute(text("UPDATE raw_items SET url = 'https://example.invalid/raw/' || id"))


def story_with_newsletter(conn: Connection, new_source: NewSource, **kwargs: float) -> int:
    """One story: a feed item and a newsletter on one event; the newsletter is canonical."""
    feed, letter = make(conn, new_source, **kwargs)
    feed.add(FEED_TITLE, axis=1)
    letter.add(LETTER_TITLE, axis=1)
    forwarded(conn)
    cluster(conn, episode_date=DAY)
    return conn.execute(text("SELECT id FROM stories")).scalar_one()


def test_a_feed_and_a_newsletter_corroborate_for_the_primary_only(
    conn: Connection, new_source: NewSource
) -> None:
    story = story_with_newsletter(conn, new_source, feed_trust=0.7, letter_trust=0.8)
    guest = create(conn, "guest").id

    (mine,) = load_candidates(conn, DAY)
    (theirs,) = load_candidates(conn, DAY, listener_id=guest)
    kept_mine, _ = partition([mine], DAY)
    kept_theirs, why = partition([theirs], DAY)

    assert (mine.independent_source_count, float(mine.max_trust)) == (2, 0.8)
    assert kept_mine == [mine]
    assert (theirs.independent_source_count, float(theirs.max_trust)) == (1, 0.7)
    assert kept_theirs == [] and why == {story: "single_source"}


def test_a_story_only_a_newsletter_backs_is_not_another_listeners_candidate(
    conn: Connection, new_source: NewSource
) -> None:
    _, letter = make(conn, new_source)
    letter.add(LETTER_TITLE, axis=1)
    forwarded(conn)
    cluster(conn, episode_date=DAY)
    story = conn.execute(text("SELECT id FROM stories")).scalar_one()
    guest = create(conn, "guest").id

    assert [p.story_id for p in load_candidates(conn, DAY)] == [story]
    assert load_candidates(conn, DAY, listener_id=guest) == []
    assert load_stories(conn, {story}, DAY, listener_id=guest) == []


def test_another_listener_reads_the_story_from_the_best_visible_item(
    conn: Connection, new_source: NewSource
) -> None:
    story_with_newsletter(conn, new_source)
    conn.execute(text("UPDATE items SET summary = 'From the ' || title"))
    guest = create(conn, "guest").id
    feed_item = conn.execute(
        text("SELECT i.id FROM items i WHERE i.title = :t"), {"t": FEED_TITLE}
    ).scalar_one()
    letter_item = conn.execute(
        text("SELECT i.id FROM items i WHERE i.title = :t"), {"t": LETTER_TITLE}
    ).scalar_one()

    (mine,) = load_candidates(conn, DAY)
    (theirs,) = load_candidates(conn, DAY, listener_id=guest)

    assert (mine.item_id, mine.title) == (letter_item, LETTER_TITLE)
    assert mine.source == "Capital Briefing"
    assert (theirs.item_id, theirs.title, theirs.source) == (feed_item, FEED_TITLE, "Wire Feed")
    assert theirs.summary == f"From the {FEED_TITLE}"
    assert mine.summary == f"From the {LETTER_TITLE}"
    assert theirs.independent_source_count == 1 and float(theirs.max_trust) == 0.9


@pytest.mark.parametrize("with_email", [True, False])
def test_the_primarys_candidates_equal_the_stored_columns(
    conn: Connection, new_source: NewSource, with_email: bool
) -> None:
    feed, letter = make(conn, new_source)
    for n in range(1, 5):
        feed.add(f"Feed {n}", axis=n, importance=1 + n % 3)
    feed.add("Feed corroborated", axis=9, importance=5)
    if with_email:
        letter.add("Letter corroborating", axis=9, importance=2)
        letter.add("Letter alone", axis=10, importance=4)
    forwarded(conn)
    cluster(conn, episode_date=DAY)

    def stored() -> list[tuple]:
        return [
            tuple(r)
            for r in conn.execute(
                text("""
                    SELECT st.id, i.id, i.title, i.summary, i.claim_type, i.cites_source,
                           i.importance, s.name, st.independent_source_count, st.max_trust
                    FROM stories st
                    JOIN items i ON i.id = st.canonical_item_id
                    JOIN raw_items r ON r.id = i.raw_item_id
                    JOIN sources s ON s.id = r.source_id
                    ORDER BY i.importance DESC, st.last_seen_at DESC, st.id DESC
                """)
            )
        ]

    def loaded() -> list[tuple]:
        return [
            (p.story_id, p.item_id, p.title, p.summary, p.claim_type, p.cites_source,
             p.importance, p.source, p.independent_source_count, p.max_trust)
            for p in load_candidates(conn, DAY)
        ]  # fmt: skip

    assert loaded() == stored()
    assert len(loaded()) == (6 if with_email else 5)


@pytest.mark.anyio
async def test_a_run_writes_the_representative_item_on_each_segment(
    conn: Connection, new_source: NewSource
) -> None:
    story_with_newsletter(conn, new_source)
    guest = create(conn, "guest").id
    for listener in (PRIMARY, guest):
        await script(
            conn,
            FakeLLMClient([answer()]),
            episode_date=DAY,
            config=SCRIPT_CONFIG,
            budget=TokenBudget(limit=10**7),
            listener_id=listener,
        )

    aired = dict(
        conn.execute(
            text("""
                SELECT e.listener_id, i.title
                FROM segments s
                JOIN episodes e ON e.id = s.episode_id
                JOIN items i ON i.id = s.item_id
                WHERE s.kind = 'story'
            """)
        ).all()
    )
    assert aired == {PRIMARY: LETTER_TITLE, guest: FEED_TITLE}
    others = text("SELECT count(*) FROM segments WHERE kind <> 'story' AND item_id IS NOT NULL")
    assert conn.execute(others).scalar_one() == 0


@pytest.mark.anyio
async def test_the_guests_pages_show_the_feed_item_never_the_newsletter(
    conn: Connection,
    new_source: NewSource,
    capsys: pytest.CaptureFixture[str],
    web_config: WebConfig,
) -> None:
    story_with_newsletter(conn, new_source)
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    client_llm = FakeLLMClient([answer()])
    await script(
        conn,
        client_llm,
        episode_date=DAY,
        config=SCRIPT_CONFIG,
        budget=TokenBudget(limit=10**7),
        listener_id=guest,
    )
    assert [s["title"] for s in prompt_payload(client_llm.requests[0])["stories"]] == [FEED_TITLE]
    episode_id = conn.execute(
        text("SELECT id FROM episodes WHERE listener_id = :l"), {"l": guest}
    ).scalar_one()
    conn.execute(
        text("UPDATE segments SET start_ms = position * 1000, end_ms = position * 1000 + 900 "
             "WHERE episode_id = :e"),
        {"e": episode_id},
    )  # fmt: skip
    published(conn, web_config, DAY, episode_id=episode_id)
    url_of = text("SELECT r.url FROM raw_items r JOIN items i ON i.raw_item_id = r.id "
                  "WHERE i.title = :t")  # fmt: skip
    feed_url = conn.execute(url_of, {"t": FEED_TITLE}).scalar_one()
    letter_url = conn.execute(url_of, {"t": LETTER_TITLE}).scalar_one()

    with client(conn, web_config) as http:
        feed = http.get("/feed.xml", params={"t": token}).text
        feedback = http.get("/feedback", params={"e": episode_id, "t": token}).text
        listen = http.get(f"/listen/{episode_id}", params={"t": token}).text
        chapters = http.get(f"/chapters/{episode_id}.json").text

    for body in (feed, feedback, listen, chapters):
        assert LETTER_TITLE not in body
        assert letter_url not in body
        assert FEED_TITLE in body
    assert feed_url in feed and feed_url in feedback
    assert FEED_TITLE in [c["title"] for c in json.loads(chapters)["chapters"]]


def old_primary_episode(conn: Connection, story: int) -> int:
    """A published primary episode written before ``item_id`` existed."""
    episode = conn.execute(
        text("""
            INSERT INTO episodes (episode_date, status) VALUES (:d, 'scripted') RETURNING id
        """),
        {"d": DAY},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text,
                                  start_ms, end_ms)
            VALUES (:e, :s, 'story', 1, 'old', 1000, 2000)
        """),
        {"e": episode, "s": story},
    )
    return episode


def test_old_segments_without_an_item_show_the_canonical_item_everywhere(
    conn: Connection,
    new_source: NewSource,
    capsys: pytest.CaptureFixture[str],
    web_config: WebConfig,
) -> None:
    story = story_with_newsletter(conn, new_source)
    episode = published(conn, web_config, DAY, episode_id=old_primary_episode(conn, story))
    assert (
        conn.execute(
            text("SELECT item_id FROM segments WHERE episode_id = :e"), {"e": episode}
        ).scalar_one()
        is None
    )

    with client(conn, web_config) as http:
        feed = http.get("/feed.xml", params={"t": ENV_TOKEN}).text
        feedback = http.get("/feedback", params={"e": episode, "t": ENV_TOKEN}).text
        listen = http.get(f"/listen/{episode}", params={"t": ENV_TOKEN}).text
        chapters = http.get(f"/chapters/{episode}.json").text

    for body in (feed, feedback, listen, chapters):
        assert LETTER_TITLE in body
    assert [s["title"] for s in admin_context(conn, DAY)["stories"]] == [LETTER_TITLE]
    conn.execute(
        text("""
            INSERT INTO segment_ratings (segment_id, rating)
            SELECT id, 1 FROM segments WHERE episode_id = :e
        """),
        {"e": episode},
    )
    (rating,) = profiles.ratings(conn)
    assert rating.topic == "general"


@pytest.mark.anyio
async def test_the_same_date_gives_the_same_representatives_and_counts(
    conn: Connection, new_source: NewSource
) -> None:
    story_with_newsletter(conn, new_source)
    guest = create(conn, "guest").id

    first = [dataclasses.asdict(p) for p in load_candidates(conn, DAY, listener_id=guest)]
    second = [dataclasses.asdict(p) for p in load_candidates(conn, DAY, listener_id=guest)]

    assert first == second and len(first) == 1


# ── Migration 0020 ─────────────────────────────────────────────────────────


def test_migration_0020_backfills_email_rows_and_downgrades(
    conn: Connection, new_source: NewSource
) -> None:
    feed, letter = make(conn, new_source)
    feed_item = feed.add("Feed", axis=1)
    letter.add("Letter", axis=2)
    cluster(conn, episode_date=DAY)
    story = conn.execute(
        text("SELECT story_id FROM story_items WHERE item_id = :i"), {"i": feed_item}
    ).scalar_one()
    old_primary_episode(conn, story)
    path = Path(__file__).resolve().parents[1] / "migrations/versions/0020_private_items.py"
    spec = importlib.util.spec_from_file_location("migration_0020", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def columns(table: str) -> set[str]:
        return {
            r[0]
            for r in conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
                {"t": table},
            )
        }

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert "listener_id" not in columns("raw_items")
        assert "item_id" not in columns("segments")
        migration.upgrade()

    owners = dict(
        conn.execute(
            text("""
                SELECT s.kind, r.listener_id FROM raw_items r JOIN sources s ON s.id = r.source_id
            """)
        ).all()
    )
    assert owners == {"rss": None, "email": 1}
    assert conn.execute(text("SELECT item_id FROM segments")).scalar_one() is None


# ── Added by the tester ────────────────────────────────────────────────────


def test_a_visible_canonical_item_stays_the_representative(
    conn: Connection, new_source: NewSource
) -> None:
    """Spec: "the canonical item if visible to L". A source's trust moving after clustering
    must not change which visible item stands for the story for another listener."""
    feed, letter = make(conn, new_source, feed_trust=0.9, letter_trust=0.7)
    other = Items(conn, new_source("Other Wire", source_class="outlet", trust_score=0.8))
    canonical_item = feed.add(FEED_TITLE, axis=1)
    other.add("Other wire on the quake", axis=1)
    letter.add(LETTER_TITLE, axis=1)
    forwarded(conn)
    cluster(conn, episode_date=DAY)
    stored = conn.execute(text("SELECT canonical_item_id FROM stories")).scalar_one()
    assert stored == canonical_item
    conn.execute(text("UPDATE sources SET trust_score = 0.95 WHERE name = 'Other Wire'"))
    guest = create(conn, "guest").id

    (mine,) = load_candidates(conn, DAY)
    (theirs,) = load_candidates(conn, DAY, listener_id=guest)

    assert mine.item_id == canonical_item
    assert (theirs.item_id, theirs.title) == (canonical_item, FEED_TITLE)


def test_load_stories_gives_another_listener_the_visible_representative(
    conn: Connection, new_source: NewSource
) -> None:
    story = story_with_newsletter(conn, new_source, feed_trust=0.7, letter_trust=0.8)
    guest = create(conn, "guest").id

    (mine,) = load_stories(conn, {story}, DAY)
    (theirs,) = load_stories(conn, {story}, DAY, listener_id=guest)

    assert (mine.title, mine.independent_source_count, float(mine.max_trust)) == (
        LETTER_TITLE, 2, 0.8,
    )  # fmt: skip
    assert (theirs.title, theirs.independent_source_count, float(theirs.max_trust)) == (
        FEED_TITLE, 1, 0.7,
    )  # fmt: skip


@pytest.mark.anyio
async def test_another_listeners_ratings_learn_from_the_item_they_heard(
    conn: Connection, new_source: NewSource
) -> None:
    """profile._RATINGS reads the segment's item: the guest's topic is the feed item's."""
    feed, letter = make(conn, new_source)
    feed.add(FEED_TITLE, axis=1, topic="science")
    letter.add(LETTER_TITLE, axis=1, topic="politics")
    forwarded(conn)
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    for listener in (PRIMARY, guest):
        await script(
            conn,
            FakeLLMClient([answer()]),
            episode_date=DAY,
            config=SCRIPT_CONFIG,
            budget=TokenBudget(limit=10**7),
            listener_id=listener,
        )
    conn.execute(
        text("INSERT INTO segment_ratings (segment_id, rating) "
             "SELECT id, 1 FROM segments WHERE kind = 'story'")
    )  # fmt: skip

    assert [r.topic for r in profiles.ratings(conn, listener_id=guest)] == ["science"]
    assert [r.topic for r in profiles.ratings(conn)] == ["politics"]


@pytest.mark.anyio
async def test_running_another_listeners_date_twice_writes_the_same_items(
    conn: Connection, new_source: NewSource
) -> None:
    """EI-6 through the run itself: same date twice, same segment items and no extra rows."""
    story_with_newsletter(conn, new_source)
    guest = create(conn, "guest").id

    def written() -> list[tuple]:
        return [
            tuple(r)
            for r in conn.execute(
                text("""
                    SELECT s.kind, s.story_id, s.item_id FROM segments s
                    JOIN episodes e ON e.id = s.episode_id
                    WHERE e.listener_id = :l ORDER BY s.position
                """),
                {"l": guest},
            )
        ]

    results = []
    for _ in range(2):
        await script(
            conn,
            FakeLLMClient([answer()]),
            episode_date=DAY,
            config=SCRIPT_CONFIG,
            budget=TokenBudget(limit=10**7),
            listener_id=guest,
        )
        results.append(written())

    feed_item = conn.execute(
        text("SELECT id FROM items WHERE title = :t"), {"t": FEED_TITLE}
    ).scalar_one()
    assert results[0] == results[1]
    assert [r[2] for r in results[0] if r[0] == "story"] == [feed_item]


# ── Recency and vector from visible items (EAR-50b) ─────────────────────────


def feed_item_published(conn: Connection, published_at: dt.datetime) -> None:
    """Move the feed item's time, leaving the stored story's ``last_seen_at`` as clustered."""
    conn.execute(
        text("""
            UPDATE raw_items SET published_at = :t
            WHERE source_id IN (SELECT id FROM sources WHERE kind <> 'email')
        """),
        {"t": published_at},
    )


def test_a_newsletter_does_not_keep_an_old_story_in_another_listeners_window(
    conn: Connection, new_source: NewSource
) -> None:
    story = story_with_newsletter(conn, new_source)
    feed_item_published(conn, NOON - dt.timedelta(days=3))
    guest = create(conn, "guest").id

    assert [p.story_id for p in load_candidates(conn, DAY)] == [story]
    assert load_candidates(conn, DAY, listener_id=guest) == []
    # load_stories does not filter by window, but it reports the visible recency.
    (theirs,) = load_stories(conn, {story}, DAY, listener_id=guest)
    assert theirs.last_seen_at == NOON - dt.timedelta(days=3)
    (mine,) = load_stories(conn, {story}, DAY)
    assert mine.last_seen_at == NOON


def test_a_newsletter_only_update_does_not_bring_back_a_follow_up_they_heard(
    conn: Connection, new_source: NewSource
) -> None:
    story = story_with_newsletter(conn, new_source)
    # Only that it has a parent matters to eligibility: a follow-up.
    conn.execute(text("UPDATE stories SET parent_story_id = id WHERE id = :s"), {"s": story})
    yesterday = DAY - dt.timedelta(days=1)
    feed_item_published(conn, NOON - dt.timedelta(days=1))
    guest = create(conn, "guest").id
    heard = conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:l, :d, 'published') RETURNING id
        """),
        {"l": guest, "d": yesterday},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text)
            VALUES (:e, :s, 'story', 1, 'heard')
        """),
        {"e": heard, "s": story},
    )
    primary_heard = conn.execute(
        text("INSERT INTO episodes (episode_date, status) VALUES (:d, 'published') RETURNING id"),
        {"d": yesterday},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text)
            VALUES (:e, :s, 'story', 1, 'heard')
        """),
        {"e": primary_heard, "s": story},
    )

    (mine,) = [p for p in load_candidates(conn, DAY) if p.story_id == story]
    (theirs,) = [p for p in load_candidates(conn, DAY, listener_id=guest) if p.story_id == story]
    _, mine_why = partition([mine], DAY)
    _, theirs_why = partition([theirs], DAY)

    # The primary's newsletter is new reporting after the episode: an update, so it may air.
    assert mine.last_seen_at == NOON and mine_why == {}
    # The guest sees only yesterday's feed item: no new reporting, so it was recently aired.
    assert theirs.last_seen_at == NOON - dt.timedelta(days=1)
    assert theirs_why == {story: "recently_aired"}


def test_another_listener_gets_the_visible_representatives_embedding(
    conn: Connection, new_source: NewSource
) -> None:
    story = story_with_newsletter(conn, new_source)
    conn.execute(
        text("""
            UPDATE items SET embedding = (SELECT array_agg(CASE WHEN g = 3 THEN 1.0 ELSE 0.0 END
                                                           ORDER BY g)::real[]::vector
                                          FROM generate_series(1, 1536) g)
            WHERE title = :t
        """),
        {"t": FEED_TITLE},
    )
    guest = create(conn, "guest").id  # the feed item's vector now differs from the story's
    feed_vector = conn.execute(
        text("SELECT embedding::real[] FROM items WHERE title = :t"), {"t": FEED_TITLE}
    ).scalar_one()
    stored = conn.execute(
        text("SELECT embedding::real[] FROM stories WHERE id = :s"), {"s": story}
    ).scalar_one()

    (mine,) = load_candidates(conn, DAY)
    (theirs,) = load_candidates(conn, DAY, listener_id=guest)
    (theirs_by_id,) = load_stories(conn, {story}, DAY, listener_id=guest)

    assert list(theirs.embedding) == list(feed_vector) == list(theirs_by_id.embedding)
    assert list(mine.embedding) == list(stored)
    assert list(theirs.embedding) != list(mine.embedding)


# ── EAR-50b, tester's additions ─────────────────────────────────────────────


def test_the_primarys_recency_and_vector_equal_the_stored_columns(
    conn: Connection, new_source: NewSource
) -> None:
    """With email items in the pool, the primary keeps every story's stored values, and so does a
    guest for each story with nothing hidden from them."""
    feed, letter = make(conn, new_source)
    feed.add("Feed alone", axis=1, published_at=NOON - dt.timedelta(hours=20))
    feed.add("Feed corroborated", axis=9, published_at=NOON - dt.timedelta(days=3))
    letter.add("Letter corroborating", axis=9)
    letter.add("Letter alone", axis=10)
    forwarded(conn)
    cluster(conn, episode_date=DAY)
    # Age the corroborated story's feed item after clustering, as in the window test.
    conn.execute(
        text("UPDATE raw_items r SET published_at = :t FROM items i "
             "WHERE i.raw_item_id = r.id AND i.title = 'Feed corroborated'"),
        {"t": NOON - dt.timedelta(days=3)},
    )  # fmt: skip
    guest = create(conn, "guest").id
    stored = {
        r[0]: (r[1], list(r[2]))
        for r in conn.execute(text("SELECT id, last_seen_at, embedding::real[] FROM stories"))
    }
    feed_only = conn.execute(
        text("SELECT si.story_id FROM story_items si JOIN items i ON i.id = si.item_id "
             "WHERE i.title = 'Feed alone'")
    ).scalar_one()  # fmt: skip

    mine = {p.story_id: (p.last_seen_at, list(p.embedding)) for p in load_candidates(conn, DAY)}
    theirs = {
        p.story_id: (p.last_seen_at, list(p.embedding))
        for p in load_candidates(conn, DAY, listener_id=guest)
    }

    assert mine == stored and len(mine) == 3
    # The guest has only the feed-only story: one story is newsletter-only, one is out of window.
    assert theirs == {feed_only: stored[feed_only]}


@pytest.mark.parametrize(
    ("offset", "kept"),
    [(dt.timedelta(), True), (-dt.timedelta(microseconds=1), False)],
)
def test_a_story_whose_visible_recency_is_the_window_start_stays_in(
    conn: Connection, new_source: NewSource, offset: dt.timedelta, kept: bool
) -> None:
    story = story_with_newsletter(conn, new_source)
    start = dt.datetime.combine(DAY - dt.timedelta(days=1), dt.time(), dt.UTC)
    feed_item_published(conn, start + offset)
    guest = create(conn, "guest").id

    theirs = load_candidates(conn, DAY, listener_id=guest)

    assert [p.story_id for p in theirs] == ([story] if kept else [])
    if kept:
        assert theirs[0].last_seen_at == start


def test_another_listeners_candidates_only_drop_out_and_never_get_newer(
    conn: Connection, new_source: NewSource
) -> None:
    """EI-1: over a mixed pool, the guest's stories are a subset of the primary's, and each one's
    recency is never later than the primary's; the same date twice gives the same (EI-6)."""
    feed, letter = make(conn, new_source)
    ages = [dt.timedelta(hours=h) for h in (0, 6, 20, 30, 40, 50, 80)]
    for n, age in enumerate(ages, start=1):
        feed.add(f"Feed {n}", axis=n, published_at=NOON - age, importance=1 + n % 4)
        if n % 2:
            letter.add(f"Letter {n}", axis=n, importance=5)
    forwarded(conn)
    cluster(conn, episode_date=DAY)
    conn.execute(
        text("UPDATE raw_items r SET published_at = :t FROM sources s "
             "WHERE s.id = r.source_id AND s.kind <> 'email' AND r.published_at = :was"),
        {"t": NOON - dt.timedelta(days=4), "was": NOON - dt.timedelta(hours=6)},
    )  # fmt: skip
    guest = create(conn, "guest").id

    mine = {p.story_id: p for p in load_candidates(conn, DAY)}
    theirs = load_candidates(conn, DAY, listener_id=guest)

    assert {p.story_id for p in theirs} < set(mine)
    for p in theirs:
        assert p.last_seen_at <= mine[p.story_id].last_seen_at
        assert p.last_seen_at >= dt.datetime.combine(DAY - dt.timedelta(days=1), dt.time(), dt.UTC)
    assert load_candidates(conn, DAY, listener_id=guest) == theirs
