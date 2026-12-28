"""EAR-B55: topics turned on or off after sign-up (docs/specs/topic-changes.md, decision 0035).

Covers: recording a diff (both save paths, sign-up, the primary, flips with and without ratings,
catalog-dropped topics, two saves at once); the nudge and its effect on real selections (frozen
stories and the script stage); listeners with no changes, who get exactly today's scores; what is
never written; the vectors (one call, reused, stale, usage, caps, failures, the run's
transaction); the exploration arms of removed topics; isolation; migration 0034; and the logs
(EI-8). Vectors are fixed by the test with moderate cosines, as real embeddings have.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import itertools
import json
import logging
import math
import threading
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import anyio
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from earbrief import account, accounts, bandit, listeners, onboarding, preferences, topic_mix
from earbrief import profile as profiles
from earbrief.cluster import cluster
from earbrief.guards import SpendConfig
from earbrief.llm import (
    EMBEDDING_DIMS,
    Embeddings,
    FakeLLMClient,
    OfflineLLMClient,
    TokenBudget,
    fake_embedding,
)
from earbrief.rank import Candidate, load_config, select_with_reasons
from earbrief.run import RESPONDERS
from earbrief.script import script
from earbrief.tts import CharacterBudget, FakeTTSClient
from earbrief.worker import PipelineConfig, run_pipeline
from test_account_pages import Env
from test_account_pages import env as env
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_api_listener import World
from test_api_listener import world as world
from test_onboarding import seed_catalog
from test_run import SOURCE as SOURCE_SPEC
from test_run import Checkpoints, Feed, rss
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_script import CONFIG, DAY, Items, answer

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 11, 8, 9, tzinfo=dt.UTC)
MODEL = "embed"
#: The offered topics of ``seed_catalog``, each on its own axis. Axis 0 is the profile's own.
AXES = {"world": 3, "tech": 1, "ai": 2, "dc_local": 4}
NAMES = {
    "world": "World news",
    "tech": "Technology",
    "ai": "Artificial intelligence",
    "dc_local": "DC local news",
}


def vec(**parts: float) -> list[float]:
    """A vector with ``a<n>=weight`` on axis n."""
    out = [0.0] * EMBEDDING_DIMS
    for name, weight in parts.items():
        out[int(name[1:])] = weight
    return out


def story_vec(axis: int, **parts: float) -> list[float]:
    """A unit vector with the given cosines, the rest on the story's own axis."""
    out = vec(**parts)
    out[axis] = math.sqrt(1 - sum(x * x for x in out))
    return out


#: The profile: an axis for each of the listener's own interests, and a lean to world news.
PROFILE = profiles.normalize(vec(**{f"a{100 + i}": 1.0 for i in range(6)}, a3=2.0))
#: Five stories the listener likes, a weaker spare, one about world news and one about
#: technology. Six slots. Every cosine is moderate, as real embeddings' are.
STORIES = {
    **{f"base{i}": story_vec(200 + i, **{f"a{100 + i}": 0.6}) for i in range(5)},
    "spare": story_vec(205, a105=0.4),
    "world": story_vec(206, a3=0.4),
    "tech": story_vec(207, a1=0.6),
}


class Embedder(FakeLLMClient):
    """Gives each catalog topic its axis, so a test knows where a topic points."""

    def __init__(self, replies=()) -> None:  # type: ignore[no-untyped-def]
        super().__init__(replies)
        self.models: list[str] = []

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        self.embed_requests.append(list(texts))
        self.models.append(model)
        axes = {NAMES[k]: a for k, a in AXES.items()}
        vectors = [
            vec(**{f"a{axes[t.split(':')[0]]}": 1.0})
            if t.split(":")[0] in axes
            else fake_embedding(t)
            for t in texts
        ]
        return Embeddings(vectors=vectors, input_tokens=10 * len(texts))


def add_listener(conn: Connection, name: str = "cy", chosen: Sequence[str] = ("world",)) -> int:
    """A started listener with a profile, and ``chosen`` saved at sign-up."""
    listener = listeners.create(conn, name).id
    conn.execute(
        text("UPDATE listeners SET started_at = :now WHERE id = :l"), {"now": NOW, "l": listener}
    )
    set_profile(conn, listener)
    for key in chosen:
        conn.execute(
            text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, :k)"),
            {"l": listener, "k": key},
        )
    return listener


def set_profile(conn: Connection, listener: int, vector: Sequence[float] = PROFILE) -> None:
    conn.execute(
        text("""
            INSERT INTO profile (listener_id, embedding, seed_embedding, interests, seeded_at)
            VALUES (:l, CAST(:v AS vector), CAST(:v AS vector), ARRAY['A Show'], :now)
            ON CONFLICT (listener_id) DO UPDATE SET
              embedding = EXCLUDED.embedding, seed_embedding = EXCLUDED.seed_embedding,
              interests = EXCLUDED.interests, seeded_at = EXCLUDED.seeded_at
        """),
        {"l": listener, "v": profiles._vector_literal(vector), "now": NOW},
    )


def save(conn: Connection, listener: int, *keys: str) -> None:
    onboarding.save_topics(conn, listener, list(keys), now=NOW)


def changes(conn: Connection, listener: int) -> dict[str, tuple[str, int]]:
    rows = conn.execute(
        text("""
            SELECT topic_key, change, rated_at_change FROM topic_changes WHERE listener_id = :l
        """),
        {"l": listener},
    )
    return {r.topic_key: (r.change, r.rated_at_change) for r in rows}


def rate(conn: Connection, listener: int, n: int, story: int | None = None) -> None:
    """``n`` rated story segments for ``listener``, in an old episode."""
    if story is None:
        story = conn.execute(text("SELECT id FROM stories LIMIT 1")).scalar_one()
    episode = conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:l, DATE '2020-01-01' + (SELECT count(*)::int FROM episodes), 'published')
            RETURNING id
        """),
        {"l": listener},
    ).scalar_one()
    for position in range(n):
        segment = conn.execute(
            text("""
                INSERT INTO segments (episode_id, story_id, position, kind, script_text)
                VALUES (:e, :s, :p, 'story', 'x') RETURNING id
            """),
            {"e": episode, "s": story, "p": position},
        ).scalar_one()
        conn.execute(
            text("INSERT INTO segment_ratings (segment_id, rating) VALUES (:s, 1)"), {"s": segment}
        )


@pytest.fixture
def stories(conn: Connection, new_source) -> dict[str, int]:  # type: ignore[no-untyped-def]
    """``STORIES`` as today's clustered stories: name to item id."""
    seed_catalog(conn)
    items = Items(
        conn,
        *(
            new_source(name, source_class="outlet", trust_score=0.9)
            for name in ("Guardian", "BBC", "NPR", "PBS")
        ),
    )
    ids = {}
    for name, vector in STORIES.items():
        ids[name] = items.add(f"Headline {name}")
        conn.execute(
            text("UPDATE items SET embedding = CAST(:v AS vector) WHERE id = :i"),
            {"v": profiles._vector_literal(vector), "i": ids[name]},
        )
    cluster(conn, episode_date=DAY)
    return ids


async def ensure(
    conn: Connection,
    listener: int,
    llm: FakeLLMClient,
    *,
    model: str = MODEL,
    fits: bool = True,
    budget: TokenBudget | None = None,
    saved: list[int] | None = None,
) -> None:
    budget = budget or TokenBudget(limit=10_000_000)
    await topic_mix.ensure_vectors(
        conn,
        llm,
        listener_id=listener,
        model=model,
        budget=budget,
        fits=lambda n: fits,
        save=lambda: saved.append(budget.used) if saved is not None else None,
    )


async def episode(
    conn: Connection, listener: int, llm: Embedder | None = None
) -> list[tuple[int, float]]:
    """Write the listener's script; (item id, score) of each story, in order."""
    llm = llm or Embedder([answer()])
    await script(
        conn,
        llm,
        episode_date=DAY,
        config=CONFIG,
        budget=TokenBudget(limit=10_000_000),
        listener_id=listener,
        embed_model=MODEL,
    )
    rows = conn.execute(
        text("""
            SELECT st.canonical_item_id, g.predicted_score
            FROM segments g JOIN stories st ON st.id = g.story_id
              JOIN episodes e ON e.id = g.episode_id
            WHERE e.listener_id = :l AND e.episode_date = :d AND g.kind = 'story'
            ORDER BY g.position
        """),
        {"l": listener, "d": DAY},
    )
    return [(item, float(score)) for item, score in rows]


async def morning(conn: Connection, listener: int) -> list[tuple[int, float]]:
    """What the worker does for the script stage: the vectors, then the script."""
    llm = Embedder([answer()])
    await ensure(conn, listener, llm)
    return await episode(conn, listener, llm)


def names(picks: list[tuple[int, float]], ids: dict[str, int]) -> set[str]:
    by_id = {v: k for k, v in ids.items()}
    return {by_id[item] for item, _ in picks}


# ── The nudge ──────────────────────────────────────────────────────────────


def test_nothing_changed_returns_the_input_itself() -> None:
    assert topic_mix.adjusted(PROFILE, [], []) is PROFILE
    assert topic_mix.adjusted(None, [], []) is None
    # A faded addition and a removal the profile never leaned toward move nothing.
    assert topic_mix.adjusted(PROFILE, [(vec(a1=1.0), 0.0)], [vec(a2=1.0)]) is PROFILE


def test_the_nudge_takes_back_and_adds() -> None:
    removed = topic_mix.adjusted(PROFILE, [], [vec(a3=1.0)])
    assert removed is not None
    left = list(PROFILE)
    left[3] -= 0.35
    assert removed == pytest.approx(profiles.normalize(left))
    # Removal never turns the vector against the topic.
    assert topic_mix.adjusted(vec(a0=1.0), [], [vec(a1=-1.0)]) == vec(a0=1.0)
    added = topic_mix.adjusted(None, [(vec(a1=1.0), 0.5)], [])
    assert added == vec(a1=1.0)
    # All the additions together move it at most MAX_ADDED.
    many = topic_mix.adjusted(vec(a0=1.0), [(vec(a1=1.0), 1.0)] * 9, [])
    assert many is not None and many[0] == pytest.approx(1 / math.sqrt(2))
    # Everything cancelled out leaves the input.
    assert topic_mix.adjusted(None, [], [vec(a1=1.0)]) is None


def frozen_candidates() -> tuple[list[Candidate], int, int]:
    """The frozen stories with fixed vectors; the world story's id and the tech story's.

    Eight of them take the vectors of ``STORIES``; the rest point nowhere the profile does.
    """
    raw = [
        s
        for path in sorted((ROOT / "tests/fixtures/frozen").glob("*.json"))
        for s in json.loads(path.read_text())["stories"]
    ]
    reported = [i for i, s in enumerate(raw) if s["claim_type"] == "reported_fact"]
    vectors = dict(zip(reported, STORIES.values(), strict=False))
    assert len(vectors) == len(STORIES)
    out = [
        Candidate(
            story_id=i,
            claim_type=s["claim_type"],
            independent_source_count=s["independent_source_count"],
            max_trust=Decimal("0.9"),
            parent_story_id=None,
            last_seen_at=NOW,
            last_aired_on=None,
            importance=3,
            embedding=vectors.get(i, story_vec(300 + i)),
            topics=["general"],
            entities=s["entities"],
            source=f"{s['source']} {i}",
        )
        for i, s in enumerate(raw)
    ]
    ids = dict(zip(STORIES, reported, strict=False))
    return out, ids["world"], ids["tech"]


def chosen(candidates: list[Candidate], profile: Sequence[float] | None) -> set[int]:
    selection = select_with_reasons(
        candidates, DAY, target_seconds=420, limit=6, config=load_config(), profile=profile
    )
    return {c.story.story_id for c in selection.picks}


def test_frozen_stories_gain_an_added_topic_and_lose_a_removed_one() -> None:
    candidates, world_story, tech_story = frozen_candidates()
    before = chosen(candidates, PROFILE)
    assert world_story in before and tech_story not in before

    added = chosen(candidates, topic_mix.adjusted(PROFILE, [(vec(a1=1.0), 1.0)], []))
    assert tech_story in added

    removed = chosen(candidates, topic_mix.adjusted(PROFILE, [], [vec(a3=1.0)]))
    assert world_story not in removed


async def test_frozen_stories_at_sixty_ratings_where_the_seed_is_gone(
    conn: Connection, new_source
) -> None:
    candidates, world_story, tech_story = frozen_candidates()
    seed_catalog(conn)
    listener = add_listener(conn)
    story = Items(conn, new_source("Wire")).add()
    conn.execute(
        text("""
            INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at, max_trust,
                                 embedding)
            SELECT id, now(), now(), 0.9, embedding FROM items WHERE id = :i
        """),
        {"i": story},
    )
    rate(conn, listener, 60)
    # The seed is gone: the profile is what was learned, here the world-leaning vector.
    conn.execute(text("UPDATE profile SET learned_embedding = embedding, seed_embedding = NULL"))

    async def mix(*keys: str) -> set[int]:
        save(conn, listener, *keys)
        await ensure(conn, listener, Embedder())
        loaded = profiles.load(conn, listener_id=listener)
        assert loaded is not None
        profile, _ = topic_mix.apply(conn, loaded.embedding, listener_id=listener, model=MODEL)
        return chosen(candidates, profile)

    assert tech_story in await mix("world", "tech")
    assert changes(conn, listener) == {"tech": ("added", 60)}
    assert world_story not in await mix("tech")


# ── The script stage, and both ways of saving ───────────────────────────────


async def test_the_next_episode_reflects_an_added_and_a_removed_topic(
    conn: Connection, stories: dict[str, int]
) -> None:
    listener = add_listener(conn)
    first = await morning(conn, listener)
    assert "world" in names(first, stories) and "tech" not in names(first, stories)

    save(conn, listener, "tech")
    after = names(await morning(conn, listener), stories)

    assert "tech" in after and "world" not in after


async def test_topics_saved_on_the_web_shape_the_next_episode(
    env: Env, new_source, conn: Connection
) -> None:
    listener = env.me
    conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'world')"),
        {"l": listener},
    )
    set_profile(conn, listener)
    add_stories(conn, new_source)

    r = env.client.post("/account/topics", data={"topics": ["tech"]}, follow_redirects=False)

    assert r.status_code == 303
    assert changes(conn, listener) == {"tech": ("added", 0), "world": ("removed", 0)}
    picks = await morning(conn, listener)
    assert titles(conn, picks) >= {"Headline tech"}
    assert "Headline world" not in titles(conn, picks)


async def test_topics_saved_through_the_api_shape_the_next_episode(
    world: World, new_source, conn: Connection
) -> None:
    listener = world.ada
    set_profile(conn, listener)
    conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": listener})
    conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'world')"),
        {"l": listener},
    )
    add_stories(conn, new_source)

    r = world.client.put("/api/v1/topics", json={"keys": ["tech"]}, headers=world.hdr())

    assert r.status_code == 200
    assert changes(conn, listener) == {"tech": ("added", 0), "world": ("removed", 0)}
    picks = await morning(conn, listener)
    assert titles(conn, picks) >= {"Headline tech"}
    assert "Headline world" not in titles(conn, picks)


def add_stories(conn: Connection, new_source) -> None:  # type: ignore[no-untyped-def]
    items = Items(
        conn,
        *(new_source(f"N{n}", source_class="outlet", trust_score=0.9) for n in range(4)),
    )
    for name, vector in STORIES.items():
        item = items.add(f"Headline {name}")
        conn.execute(
            text("UPDATE items SET embedding = CAST(:v AS vector) WHERE id = :i"),
            {"v": profiles._vector_literal(vector), "i": item},
        )
    cluster(conn, episode_date=DAY)


def titles(conn: Connection, picks: list[tuple[int, float]]) -> set[str]:
    return set(
        conn.execute(
            text("SELECT title FROM items WHERE id = ANY(:ids)"), {"ids": [i for i, _ in picks]}
        ).scalars()
    )


# ── Everyone else gets exactly what they got ────────────────────────────────


@pytest.mark.parametrize("case", ["no-changes", "differs-from-sign-up", "reordered"])
async def test_without_a_change_picks_order_and_scores_are_equal(
    conn: Connection, stories: dict[str, int], case: str
) -> None:
    listener = add_listener(conn, chosen=("world", "tech"))
    before = await morning(conn, listener)
    if case == "differs-from-sign-up":
        conn.execute(
            text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'ai')"),
            {"l": listener},
        )
    if case == "reordered":
        save(conn, listener, "tech", "world", "tech", "not-a-topic")
    llm = Embedder([answer()])
    await ensure(conn, listener, llm)

    assert await episode(conn, listener, llm) == before
    assert llm.embed_requests == []
    assert changes(conn, listener) == {}


async def test_the_primary_listener_is_left_out(conn: Connection, stories: dict[str, int]) -> None:
    conn.execute(
        text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": listeners.PRIMARY}
    )
    set_profile(conn, listeners.PRIMARY)
    before = await morning(conn, listeners.PRIMARY)

    save(conn, listeners.PRIMARY, "world")
    save(conn, listeners.PRIMARY, "tech", "ai")
    llm = Embedder([answer()])
    await ensure(conn, listeners.PRIMARY, llm)

    assert changes(conn, listeners.PRIMARY) == {}
    assert await episode(conn, listeners.PRIMARY, llm) == before
    assert llm.embed_requests == []


def test_sign_up_saves_record_nothing(conn: Connection) -> None:
    seed_catalog(conn)
    listener = listeners.create(conn, "new").id
    conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": listener})
    save(conn, listener, "world")
    save(conn, listener, "tech")
    assert changes(conn, listener) == {}


def snapshot(conn: Connection, listener: int) -> list[list[tuple]]:
    out = []
    for query in (
        "SELECT embedding::text, seed_embedding::text, learned_embedding::text, interests, "
        "seeded_at, topic_weights::text, updated_at FROM profile WHERE listener_id = :l",
        "SELECT text_raw, parsed_rules::text, kind FROM preferences WHERE listener_id = :l",
        "SELECT topic, alpha, beta, trials, prior, disabled, graduated_at FROM bandit_arms "
        "WHERE listener_id = :l ORDER BY topic",
        "SELECT g.segment_id, g.rating FROM segment_ratings g JOIN segments s "
        "ON s.id = g.segment_id JOIN episodes e ON e.id = s.episode_id "
        "WHERE e.listener_id = :l ORDER BY 1",
        "SELECT id, segment_id, kind, position_ms, occurred_at FROM app_listen_events "
        "WHERE listener_id = :l ORDER BY id",
    ):
        out.append([tuple(r) for r in conn.execute(text(query), {"l": listener})])
    return out


async def test_a_change_and_an_episode_write_nothing_the_listener_taught(
    conn: Connection, stories: dict[str, int]
) -> None:
    changed, unchanged = add_listener(conn, "a"), add_listener(conn, "b")
    for listener in (changed, unchanged):
        preferences.store(conn, "I want football", [], episode_id=None, setup=True,
                          listener_id=listener)  # fmt: skip
        await morning(conn, listener)
    before = snapshot(conn, changed), snapshot(conn, unchanged)

    save(conn, changed, "tech")
    await morning(conn, changed)
    await morning(conn, unchanged)

    assert (snapshot(conn, changed), snapshot(conn, unchanged)) == before


# ── Recording ───────────────────────────────────────────────────────────────


async def test_off_and_on_again_restores_the_mix_exactly(
    conn: Connection, stories: dict[str, int]
) -> None:
    listener = add_listener(conn)
    before = await morning(conn, listener)

    save(conn, listener, "tech")
    save(conn, listener, "world")

    assert changes(conn, listener) == {}
    assert await morning(conn, listener) == before


def test_with_ratings_in_between_the_row_flips(conn: Connection, stories: dict[str, int]) -> None:
    listener = add_listener(conn, chosen=("world", "tech"))
    save(conn, listener, "world")
    save(conn, listener, "world", "ai")
    assert changes(conn, listener) == {"tech": ("removed", 0), "ai": ("added", 0)}

    rate(conn, listener, 3)
    save(conn, listener, "world", "tech")

    assert changes(conn, listener) == {"tech": ("added", 3), "ai": ("removed", 3)}


def test_undoing_a_flip_restores_the_older_change(
    conn: Connection, stories: dict[str, int]
) -> None:
    """The restored row has its own time and count; the next toggle can flip it again."""
    listener = add_listener(conn, chosen=("world",))

    def at(day: int, *keys: str) -> None:
        onboarding.save_topics(conn, listener, list(keys), now=NOW + dt.timedelta(days=day))

    def row() -> tuple:
        return conn.execute(
            text("""
                SELECT change, changed_at, rated_at_change, prev_changed_at, prev_rated_at_change
                FROM topic_changes WHERE listener_id = :l AND topic_key = 'tech'
            """),
            {"l": listener},
        ).one()

    first, second = NOW + dt.timedelta(days=1), NOW + dt.timedelta(days=2)
    at(1, "world", "tech")
    rate(conn, listener, 3)
    at(2, "world")
    assert tuple(row()) == ("removed", second, 3, first, 0)

    at(3, "world", "tech")
    assert tuple(row()) == ("added", first, 0, None, None)

    at(4, "world")
    assert tuple(row()) == ("removed", NOW + dt.timedelta(days=4), 3, first, 0)


def test_a_topic_the_catalog_stopped_offering_makes_no_row(conn: Connection) -> None:
    seed_catalog(conn)
    listener = add_listener(conn, chosen=("world", "tech"))
    conn.execute(text("UPDATE topics SET enabled = false WHERE key = 'tech'"))
    save(conn, listener, "world")
    assert changes(conn, listener) == {}


def test_two_saves_at_once_leave_the_list_and_rows_agreeing(engine: Engine) -> None:
    keys = ["tm_a", "tm_b", "tm_c"]
    with engine.begin() as setup:
        for n, key in enumerate(keys):
            setup.execute(
                text("""
                    INSERT INTO topics (key, name, description, position, enabled)
                    VALUES (:k, :k, :k, :p, true)
                """),
                {"k": key, "p": 900 + n},
            )
        listener = add_listener(setup, "concurrent-topics", chosen=("tm_a",))
    try:
        with engine.connect() as first, engine.connect() as second:
            first.begin()
            save(first, listener, "tm_a", "tm_b")

            def other() -> None:
                with second.begin():
                    save(second, listener, "tm_a", "tm_c")

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(0.5)
            assert thread.is_alive()  # waiting on the listener's row
            first.commit()
            thread.join(10)
            assert not thread.is_alive()
        with engine.connect() as check:
            assert sorted(onboarding.saved_keys(check, listener)) == ["tm_a", "tm_c"]
            assert changes(check, listener) == {"tm_c": ("added", 0)}
    finally:
        with engine.begin() as clean:
            for table in ("topic_changes", "listener_topics", "profile"):
                clean.execute(text(f"DELETE FROM {table} WHERE listener_id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM listeners WHERE id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM topics WHERE key = ANY(:k)"), {"k": keys})


def test_a_save_does_not_wait_for_a_script_being_written(engine: Engine) -> None:
    """The worker's uncommitted ``episodes`` row locks the listener's row by foreign key."""
    key = "tm_lock"
    with engine.begin() as setup:
        setup.execute(
            text("""
                INSERT INTO topics (key, name, description, position, enabled)
                VALUES (:k, :k, :k, 903, true)
            """),
            {"k": key},
        )
        listener = add_listener(setup, "save-during-script", chosen=())
    try:
        with engine.connect() as worker, engine.connect() as web:
            worker.begin()
            worker.execute(
                text("""
                    INSERT INTO episodes (listener_id, episode_date, status)
                    VALUES (:l, :d, 'pending')
                """),
                {"l": listener, "d": DAY},
            )
            with web.begin():
                web.execute(text("SET LOCAL lock_timeout = '2s'"))
                save(web, listener, key)
            worker.rollback()
        with engine.connect() as check:
            assert onboarding.saved_keys(check, listener) == [key]
    finally:
        with engine.begin() as clean:
            for table in ("topic_changes", "listener_topics", "profile"):
                clean.execute(text(f"DELETE FROM {table} WHERE listener_id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM listeners WHERE id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM topics WHERE key = :k"), {"k": key})


@pytest.mark.parametrize("first_to_lock", ["save", "deletion"])
def test_a_save_and_an_account_deletion_wait_for_each_other(
    engine: Engine, first_to_lock: str
) -> None:
    """Whichever locks the listener first, the other waits and nothing of the listener is left."""
    key = "tm_delete"
    with engine.begin() as setup:
        setup.execute(
            text("""
                INSERT INTO topics (key, name, description, position, enabled)
                VALUES (:k, :k, :k, 904, true)
            """),
            {"k": key},
        )
        listener = add_listener(setup, "save-and-delete", chosen=())
        user = accounts.add_user(
            setup, "save-and-delete@example.test", status="active", listener_id=listener, now=NOW
        )
    errors: list[BaseException] = []

    def act(conn: Connection, what: str) -> None:
        if what == "save":
            save(conn, listener, key)
        else:
            account.delete_account(conn, user, now=NOW)

    try:
        with engine.connect() as first, engine.connect() as second:
            first.begin()
            act(first, first_to_lock)

            def other() -> None:
                try:
                    with second.begin():
                        act(second, "deletion" if first_to_lock == "save" else "save")
                except BaseException as exc:  # checked below, not swallowed
                    errors.append(exc)

            thread = threading.Thread(target=other)
            thread.start()
            thread.join(0.5)
            blocked = thread.is_alive()
            first.commit()
            thread.join(10)
            assert not thread.is_alive()
        assert blocked
        if first_to_lock == "save":
            assert errors == []
        else:  # there is no listener left to save for, and the foreign key says so
            assert [type(e) for e in errors] == [IntegrityError]
        with engine.connect() as check:
            for table in ("topic_changes", "listener_topics", "profile"):
                rows = text(f"SELECT count(*) FROM {table} WHERE listener_id = :l")
                assert check.execute(rows, {"l": listener}).scalar_one() == 0, table
            gone = text("SELECT count(*) FROM listeners WHERE id = :l")
            assert check.execute(gone, {"l": listener}).scalar_one() == 0
    finally:
        with engine.begin() as clean:
            clean.execute(text("DELETE FROM users WHERE id = :u"), {"u": user})
            for table in ("topic_changes", "listener_topics", "profile"):
                clean.execute(text(f"DELETE FROM {table} WHERE listener_id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM listeners WHERE id = :l"), {"l": listener})
            clean.execute(text("DELETE FROM topics WHERE key = :k"), {"k": key})


def test_another_listeners_changes_never_affect_this_mix(conn: Connection) -> None:
    seed_catalog(conn)
    mine, theirs = add_listener(conn, "a"), add_listener(conn, "b")
    save(conn, theirs, "tech")
    profile, adjustment = topic_mix.apply(conn, PROFILE, listener_id=mine, model=MODEL)
    assert profile is PROFILE and adjustment is None


# ── Vectors and their cost ──────────────────────────────────────────────────


async def test_ten_saves_cost_one_call_and_others_reuse_it(conn: Connection) -> None:
    seed_catalog(conn)
    listener, other = add_listener(conn, "a"), add_listener(conn, "b")
    for n in range(10):
        save(conn, listener, "world", "tech" if n % 2 else "ai")
    llm = Embedder()
    await ensure(conn, listener, llm)
    await ensure(conn, listener, llm)
    save(conn, other, "tech")
    await ensure(conn, other, llm)

    assert len(llm.embed_requests) == 1
    # Offered topics all, with the name and description; never beta, local or disabled ones.
    assert sorted(llm.embed_requests[0]) == sorted(f"{n}: About {n}" for n in NAMES.values())

    conn.execute(text("UPDATE topics SET description = 'New words' WHERE key = 'tech'"))
    await ensure(conn, listener, llm)
    assert llm.embed_requests[-1] == ["Technology: New words"]

    await ensure(conn, listener, llm, model="other-model")
    assert len(llm.embed_requests) == 3 and llm.models[-1] == "other-model"


async def test_no_call_without_room_or_budget(conn: Connection) -> None:
    seed_catalog(conn)
    listener = add_listener(conn)
    save(conn, listener, "tech")
    llm = Embedder()

    await ensure(conn, listener, llm, fits=False)
    await ensure(conn, listener, llm, budget=TokenBudget(limit=5, used=5))

    assert llm.embed_requests == []


class Broken(Embedder):
    def __init__(self, how: str) -> None:
        super().__init__()
        self.how = how

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        if self.how == "error":
            raise RuntimeError("provider says: secret-provider-message")
        if self.how == "timeout":
            await anyio.sleep(5)
        reply = await super().embed(texts, model=model)
        if self.how == "count":
            return Embeddings(reply.vectors[:-1], reply.input_tokens)
        if self.how == "width":
            return Embeddings([v[:-1] for v in reply.vectors], reply.input_tokens)
        return reply


@pytest.mark.parametrize("how", ["error", "timeout", "count", "width", "load", "store"])
async def test_a_failure_means_the_old_mix_and_a_retry_next_run(
    conn: Connection,
    stories: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    how: str,
) -> None:
    listener = add_listener(conn)
    before = await morning(conn, listener)
    save(conn, listener, "tech")
    caplog.set_level(logging.DEBUG)
    saved: list[int] = []
    with monkeypatch.context() as patch:
        patch.setattr(topic_mix, "EMBED_TIMEOUT_S", 0.01)
        if how == "load":
            patch.setattr(topic_mix, "_FRESH", text("SELECT nothing FROM nowhere"))
        if how == "store":
            patch.setattr(topic_mix, "_UPSERT_VECTOR", text("INSERT INTO nowhere VALUES (:key)"))
        llm = Broken(how)
        llm._replies = [answer()]
        await ensure(conn, listener, llm, saved=saved)
        assert await episode(conn, listener, llm) == before

    # Whatever was charged is recorded, and the transaction is still usable.
    assert saved == ([] if how in ("error", "timeout", "load") else [40])
    assert changes(conn, listener) == {"tech": ("added", 0), "world": ("removed", 0)}
    assert onboarding.saved_keys(conn, listener) == ["tech"]
    assert "secret-provider-message" not in caplog.text
    for typed in ("Technology", "World news", "tech", "world"):
        assert not any(
            typed in r.getMessage() for r in caplog.records if r.name == "earbrief.topic_mix"
        )

    after = names(await morning(conn, listener), stories)
    assert "tech" in after and "world" not in after


# ── Exploration ─────────────────────────────────────────────────────────────


async def arm_set(
    conn: Connection, listener: int, *, typed: str = "football tactics"
) -> tuple[list[Candidate], topic_mix.Adjustment]:
    profiles.save_priors(
        conn,
        {
            "robotics": profiles.PRIORS["stated"],
            "gadgets": profiles.PRIORS["adjacent"],
            "football": profiles.PRIORS["stated"],
            "gardening": profiles.PRIORS["stated"],
        },
        listener_id=listener,
    )
    conn.execute(
        text("""
            UPDATE bandit_arms SET alpha = alpha + 2, beta = beta + 1, trials = 3
            WHERE listener_id = :l
        """),
        {"l": listener},
    )
    preferences.store(
        conn,
        onboarding.seed_text(
            [onboarding.OfferedTopic("tech", "Technology", "About Technology", None)], typed, ""
        ),
        [],
        episode_id=None,
        setup=True,
        listener_id=listener,
    )
    save(conn, listener, "world")
    await ensure(conn, listener, Embedder())
    _, adjustment = topic_mix.apply(conn, PROFILE, listener_id=listener, model=MODEL)
    assert adjustment is not None
    candidates, _, _ = frozen_candidates()
    labelled = [
        ("robotics", vec(a1=0.9, a300=0.4)),  # nearest tech, the removed topic
        ("gadgets", vec(a1=0.9, a301=0.4)),
        ("football", vec(a1=0.9, a302=0.4)),  # nearest tech, but typed at sign-up
        ("gardening", vec(a3=0.9, a303=0.4)),  # nearest world, which was kept
    ]
    return [
        Candidate(**{**vars(c), "topics": [label], "embedding": vector})
        for c, (label, vector) in zip(candidates, labelled, strict=False)
    ], adjustment


async def test_a_removed_topics_arm_is_sampled_as_everything_else(conn: Connection) -> None:
    seed_catalog(conn)
    listener = add_listener(conn, chosen=("world", "tech"))
    candidates, adjustment = await arm_set(conn, listener)
    stored = profiles.load_arms(conn, listener_id=listener)

    sampled = {
        a.topic: a
        for a in topic_mix.demote(conn, stored, candidates, adjustment, listener_id=listener)
    }

    by_topic = {a.topic: a for a in stored}
    for topic in ("robotics", "gadgets"):
        arm = sampled[topic]
        assert (arm.alpha, arm.beta, arm.trials) == (1 + 2, 3 + 1, 3)  # ratings kept
    assert sampled["football"] == by_topic["football"]
    assert sampled["gardening"] == by_topic["gardening"]
    assert profiles.load_arms(conn, listener_id=listener) == stored


async def test_the_script_explores_with_the_demoted_arms(
    conn: Connection, stories: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    listener = add_listener(conn, chosen=("world", "tech"))
    preferences.store(conn, "football", [], episode_id=None, setup=True, listener_id=listener)
    profiles.save_priors(conn, {"general": profiles.PRIORS["stated"]}, listener_id=listener)
    save(conn, listener, "world")
    await ensure(conn, listener, Embedder())
    # The day's stories of label "general" are made to be nearest the removed topic.
    monkeypatch.setattr(topic_mix, "_nearest_topic", lambda vectors, mean: "tech")
    seen: list[list[bandit.Arm]] = []
    order = bandit.thompson_order
    monkeypatch.setattr(
        bandit, "thompson_order", lambda arms, rng: seen.append(arms) or order(arms, rng)
    )

    await episode(conn, listener)

    [arm] = [a for a in seen[0] if a.topic == "general"]
    assert (arm.alpha, arm.beta) == (1.0, 3.0)
    [kept] = profiles.load_arms(conn, listener_id=listener)
    assert (kept.alpha, kept.beta) == (3.0, 1.0)


# ── The pipeline ────────────────────────────────────────────────────────────


class Offline(OfflineLLMClient):
    """The offline client, counting the calls that embed catalog topics."""

    topic_calls = 0
    fail = False

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        if any(t.endswith(tuple(f": About {n}" for n in NAMES.values())) for t in texts):
            self.topic_calls += 1
            if self.fail:
                raise RuntimeError("down")
        return await super().embed(texts, model=model)


@pytest.mark.parametrize("case", ["ok", "provider-down", "no-room"])
async def test_the_pipeline_makes_the_vectors_and_counts_them(
    conn: Connection, config: PipelineConfig, case: str
) -> None:
    seed_catalog(conn)
    listener = add_listener(conn)
    save(conn, listener, "tech")
    spend = SpendConfig(cap_cents=1_000)
    if case == "no-room":
        # Room for the script stage's own estimate, but not for it on top of the reserve.
        spend = SpendConfig(cap_cents=30)
    config = PipelineConfig(**{**vars(config), "spend": spend})
    llm = Offline(RESPONDERS)
    llm.fail = case == "provider-down"
    tokens = TokenBudget(limit=10_000_000)
    async with Feed(rss(6)).client() as http:
        await run_pipeline(
            conn,
            episode_date=DAY,
            llm=llm,
            tts_client=FakeTTSClient(),
            http=http,
            sources=[SOURCE_SPEC],
            config=config,
            tokens=tokens,
            characters=CharacterBudget(limit=100_000),
            checkpoint=Checkpoints(conn),
            listener_id=listener,
        )

    assert llm.topic_calls == (0 if case == "no-room" else 1)
    recorded = conn.execute(
        text("SELECT coalesce(sum(tokens), 0) FROM daily_spend WHERE listener_id = :l"),
        {"l": listener},
    ).scalar_one()
    assert recorded == tokens.used > 0
    assert (
        conn.execute(
            text("SELECT status FROM episodes WHERE listener_id = :l"), {"l": listener}
        ).scalar_one()
        == "published"
    )
    vectors = conn.execute(text("SELECT count(*) FROM topic_vectors")).scalar_one()
    assert vectors == (4 if case == "ok" else 0)


# ── Migration 0034 ──────────────────────────────────────────────────────────


async def test_migration_0034_down_and_up_over_listeners_and_topics(conn: Connection) -> None:
    spec = importlib.util.spec_from_file_location(
        "migration_0034", ROOT / "migrations/versions/0034_topic_changes.py"
    )
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    seed_catalog(conn)
    listener = add_listener(conn)
    save(conn, listener, "tech")
    await ensure(conn, listener, Embedder())

    def tables() -> int:
        return conn.execute(
            text(
                "SELECT count(*) FROM pg_tables "
                "WHERE tablename IN ('topic_changes', 'topic_vectors')"
            )
        ).scalar_one()

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert tables() == 0
        migration.upgrade()
    assert tables() == 2
    assert onboarding.saved_keys(conn, listener) == ["tech"]
    assert changes(conn, listener) == {}


# ── Added by the tester ─────────────────────────────────────────────────────


async def test_off_and_on_without_ratings_keeps_the_nudge_of_an_earlier_change(
    conn: Connection, stories: dict[str, int]
) -> None:
    """Technology was added after sign-up and rated since; off and on again changes nothing."""
    listener = add_listener(conn)
    save(conn, listener, "world", "tech")
    rate(conn, listener, 3)
    before = await morning(conn, listener)
    assert "tech" in names(before, stories)

    save(conn, listener, "world")
    save(conn, listener, "world", "tech")

    assert "tech" in names(await morning(conn, listener), stories)


async def test_on_and_off_without_ratings_keeps_an_earlier_removal(
    conn: Connection, stories: dict[str, int]
) -> None:
    """World news was removed after sign-up and rated since; on and off again leaves it off."""
    listener = add_listener(conn, chosen=("world", "ai"))
    save(conn, listener, "ai")
    rate(conn, listener, 3)
    assert "world" not in names(await morning(conn, listener), stories)

    save(conn, listener, "world", "ai")
    save(conn, listener, "ai")

    assert onboarding.saved_keys(conn, listener) == ["ai"]
    assert "world" not in names(await morning(conn, listener), stories)


async def test_a_change_and_an_episode_leave_stored_arms_and_ratings_alone(
    conn: Connection, stories: dict[str, int]
) -> None:
    listener = add_listener(conn, chosen=("world", "tech"))
    profiles.save_priors(
        conn,
        {"general": profiles.PRIORS["stated"], "gadgets": profiles.PRIORS["adjacent"]},
        listener_id=listener,
    )
    rate(conn, listener, 3)
    conn.execute(
        text("""
            INSERT INTO app_listen_events (listener_id, episode_id, chapter_index, segment_id, kind,
                                           position_ms, client_event_id, occurred_at, received_at)
            SELECT :l, g.episode_id, g.position, g.id, 'complete', 0,
                   gen_random_uuid(), now(), now()
            FROM segments g JOIN episodes e ON e.id = g.episode_id WHERE e.listener_id = :l
        """),
        {"l": listener},
    )
    await morning(conn, listener)
    before = snapshot(conn, listener)
    assert [len(rows) for rows in before[2:]] == [2, 3, 3]

    save(conn, listener, "world", "ai")
    await morning(conn, listener)

    assert snapshot(conn, listener) == before


@pytest.mark.parametrize("how", ["timeout", "count", "width", "load", "store"])
async def test_the_pipeline_still_publishes_when_topic_vectors_fail(
    conn: Connection, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    class Failing(Offline):
        async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
            calls = self.topic_calls
            reply = await super().embed(texts, model=model)
            if self.topic_calls == calls:
                return reply
            if how == "timeout":
                await anyio.sleep(5)
            if how == "count":
                return Embeddings(reply.vectors[:-1], reply.input_tokens)
            if how == "width":
                return Embeddings([v[:-1] for v in reply.vectors], reply.input_tokens)
            return reply

    seed_catalog(conn)
    listener = add_listener(conn)
    save(conn, listener, "tech")
    monkeypatch.setattr(topic_mix, "EMBED_TIMEOUT_S", 0.05)
    if how == "load":
        monkeypatch.setattr(topic_mix, "_FRESH", text("SELECT nothing FROM nowhere"))
    if how == "store":
        monkeypatch.setattr(topic_mix, "_UPSERT_VECTOR", text("INSERT INTO nowhere VALUES (:key)"))
    llm = Failing(RESPONDERS)
    tokens = TokenBudget(limit=10_000_000)
    async with Feed(rss(6)).client() as http:
        await run_pipeline(
            conn,
            episode_date=DAY,
            llm=llm,
            tts_client=FakeTTSClient(),
            http=http,
            sources=[SOURCE_SPEC],
            config=PipelineConfig(**{**vars(config), "spend": SpendConfig(cap_cents=1_000)}),
            tokens=tokens,
            characters=CharacterBudget(limit=100_000),
            checkpoint=Checkpoints(conn),
            listener_id=listener,
        )

    assert llm.topic_calls == (0 if how == "load" else 1)
    row = conn.execute(
        text("SELECT status FROM episodes WHERE listener_id = :l"), {"l": listener}
    ).scalar_one()
    assert row == "published"
    recorded = conn.execute(
        text("SELECT coalesce(sum(tokens), 0) FROM daily_spend WHERE listener_id = :l"),
        {"l": listener},
    ).scalar_one()
    assert recorded == tokens.used > 0
    assert changes(conn, listener) == {"tech": ("added", 0), "world": ("removed", 0)}
    assert conn.execute(text("SELECT count(*) FROM topic_vectors")).scalar_one() == 0


async def test_toggling_twice_without_ratings_restores_the_mix_after_any_history(
    conn: Connection, stories: dict[str, int]
) -> None:
    """Every history of four steps, each rating something or not and then toggling or not."""
    await ensure_all_vectors(conn)
    histories = list(itertools.product([(0, True), (2, True), (2, False)], repeat=4))
    for number, history in enumerate(histories):
        for start_on in (False, True):
            savepoint = conn.begin_nested()
            on = start_on
            listener = add_listener(
                conn, f"h{number}-{int(start_on)}", chosen=("ai", "world") if on else ("ai",)
            )

            def toggle(on: bool, listener: int = listener) -> bool:
                save(conn, listener, *(("ai",) if on else ("ai", "world")))
                return not on

            for rated, toggles in history:
                if rated:
                    rate(conn, listener, rated)
                if toggles:
                    on = toggle(on)
            rows = changes(conn, listener)
            mix, _ = topic_mix.apply(conn, PROFILE, listener_id=listener, model=MODEL)
            assert not rows or rows["world"][0] == ("added" if on else "removed")

            for _ in range(2):
                on = toggle(toggle(on))
                again, _ = topic_mix.apply(conn, PROFILE, listener_id=listener, model=MODEL)
                assert changes(conn, listener) == rows, (start_on, history)
                assert again == mix, (start_on, history)
            savepoint.rollback()


async def ensure_all_vectors(conn: Connection) -> None:
    """A vector for every offered topic, made through another listener's change."""
    other = add_listener(conn, "vectors")
    save(conn, other, "tech")
    await ensure(conn, other, Embedder())


@pytest.mark.parametrize("column", ["prev_changed_at", "prev_rated_at_change"])
def test_an_earlier_change_is_stored_whole_or_not_at_all(conn: Connection, column: str) -> None:
    seed_catalog(conn)
    listener = add_listener(conn)
    save(conn, listener, "world", "tech")
    value = "now()" if column == "prev_changed_at" else "0"
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(text(f"UPDATE topic_changes SET {column} = {value}"))
