"""``primary_only`` sources are heard by the primary listener alone (EAR-70, decision 0025).

Spec: ``docs/specs/private-items.md``. Covers:

- **Never a candidate, never counted**: for another listener, a story only such a source backs is
  not there, and a shared story's outlet count, trust, recency and vector leave it out.
- **Never cited**: the prompt, the segment's item, show notes, chapters, feedback, ``/listen`` and
  the sources view name only the public outlet.
- **The primary is unchanged**, and with nothing marked so is everyone else (EI-11).
- The file's flag and its sync, and migration 0032 over existing rows.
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
from earbrief.cluster import cluster
from earbrief.eligibility import partition
from earbrief.listeners import PRIMARY, create
from earbrief.llm import FakeLLMClient, TokenBudget
from earbrief.script import load_candidates, load_stories, prompt_payload, script
from earbrief.sources import SourceConfigError, load_sources, parse_sources, sync_sources
from earbrief.web.app import WebConfig
from earbrief.why import segment_why
from test_multi_listener import add_listener, client, listener_id, service_env, web_config
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY, NOON, Items, answer
from test_sources import document, entry
from test_web import published

__all__ = ["service_env", "web_config"]

PUBLIC_TITLE = "Agency statement on rates"
PERSONAL_TITLE = "Personal-use report on rates"


def mark(conn: Connection, name: str = "Personal Wire") -> None:
    conn.execute(text("UPDATE sources SET primary_only = true WHERE name = :n"), {"n": name})


def pair(conn: Connection, new_source: NewSource, *, public_trust: float = 0.9) -> int:
    """One story carried by a public source and a more trusted one that is not marked yet."""
    public = new_source("Public Agency", source_class="primary", trust_score=public_trust)
    personal = new_source("Personal Wire", source_class="outlet", trust_score=0.95)
    Items(conn, public).add(PUBLIC_TITLE, axis=1)
    Items(conn, personal).add(PERSONAL_TITLE, axis=1)
    conn.execute(text("UPDATE raw_items SET url = 'https://example.invalid/raw/' || id"))
    cluster(conn, episode_date=DAY)
    return conn.execute(text("SELECT id FROM stories")).scalar_one()


def test_an_unmarked_source_is_seen_by_everyone_as_before(
    conn: Connection, new_source: NewSource
) -> None:
    pair(conn, new_source)
    guest = create(conn, "guest").id

    assert load_candidates(conn, DAY, listener_id=guest) == load_candidates(conn, DAY)


def test_marking_a_source_changes_nothing_for_the_primary(
    conn: Connection, new_source: NewSource
) -> None:
    story = pair(conn, new_source)
    Items(conn, new_source("Personal Two")).add("Personal alone", axis=2)
    cluster(conn, episode_date=DAY)
    before = load_candidates(conn, DAY)
    by_id = load_stories(conn, {story}, DAY)

    mark(conn)
    mark(conn, "Personal Two")

    assert load_candidates(conn, DAY) == before and len(before) == 2
    assert load_stories(conn, {story}, DAY) == by_id


def test_a_story_only_a_primary_only_source_backs_is_not_a_candidate(
    conn: Connection, new_source: NewSource
) -> None:
    Items(conn, new_source("Personal Wire")).add(PERSONAL_TITLE, axis=1)
    cluster(conn, episode_date=DAY)
    story = conn.execute(text("SELECT id FROM stories")).scalar_one()
    mark(conn)
    guest = create(conn, "guest").id

    assert [p.story_id for p in load_candidates(conn, DAY)] == [story]
    assert load_candidates(conn, DAY, listener_id=guest) == []
    assert load_stories(conn, {story}, DAY, listener_id=guest) == []


def test_it_does_not_corroborate_or_lend_trust_to_another_listeners_story(
    conn: Connection, new_source: NewSource
) -> None:
    story = pair(conn, new_source, public_trust=0.8)
    mark(conn)
    guest = create(conn, "guest").id

    (mine,) = load_candidates(conn, DAY)
    (theirs,) = load_candidates(conn, DAY, listener_id=guest)

    assert (mine.independent_source_count, float(mine.max_trust)) == (2, 0.95)
    assert partition([mine], DAY) == ([mine], {})
    assert (theirs.independent_source_count, float(theirs.max_trust)) == (1, 0.8)
    assert (theirs.title, theirs.source) == (PUBLIC_TITLE, "Public Agency")
    assert partition([theirs], DAY) == ([], {story: "single_source"})


def test_another_listeners_recency_and_vector_come_from_the_public_item(
    conn: Connection, new_source: NewSource
) -> None:
    story = pair(conn, new_source)
    mark(conn)
    guest = create(conn, "guest").id
    earlier = NOON - dt.timedelta(hours=9)
    age = text("""
        UPDATE raw_items r SET published_at = :t FROM sources s
        WHERE s.id = r.source_id AND s.name = 'Public Agency'
    """)
    conn.execute(age, {"t": earlier})
    conn.execute(
        text("""
            UPDATE items SET embedding = (
                SELECT array_agg(CASE WHEN g = 3 THEN 1.0 ELSE 0.0 END ORDER BY g)::real[]::vector
                FROM generate_series(1, 1536) g)
            WHERE title = :t
        """),
        {"t": PUBLIC_TITLE},
    )

    (mine,) = load_candidates(conn, DAY)
    (theirs,) = load_candidates(conn, DAY, listener_id=guest)

    assert (mine.last_seen_at, theirs.last_seen_at) == (NOON, earlier)
    assert theirs.embedding[2] == 1.0 and mine.embedding[2] == 0.0
    # Out of the window on the public item alone: gone for them, there for the primary.
    conn.execute(age, {"t": NOON - dt.timedelta(days=3)})
    assert load_candidates(conn, DAY, listener_id=guest) == []
    assert [p.story_id for p in load_candidates(conn, DAY)] == [story]


@pytest.mark.anyio
async def test_another_listeners_episode_never_names_it_anywhere(
    conn: Connection,
    new_source: NewSource,
    capsys: pytest.CaptureFixture[str],
    web_config: WebConfig,
) -> None:
    pair(conn, new_source)
    mark(conn)
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    prompts: dict[int, FakeLLMClient] = {}
    for listener in (PRIMARY, guest):
        prompts[listener] = FakeLLMClient([answer()])
        await script(
            conn,
            prompts[listener],
            episode_date=DAY,
            config=SCRIPT_CONFIG,
            budget=TokenBudget(limit=10**7),
            listener_id=listener,
        )
    episodes = dict(conn.execute(text("SELECT listener_id, id FROM episodes")).tuples().all())
    titles = {
        who: [s["title"] for s in prompt_payload(llm.requests[0])["stories"]]
        for who, llm in prompts.items()
    }
    assert titles == {PRIMARY: [PERSONAL_TITLE], guest: [PUBLIC_TITLE]}
    assert "Personal Wire" not in json.dumps(prompt_payload(prompts[guest].requests[0]))

    def outlets(listener: int) -> tuple[set[str], int]:
        found = segment_why(conn, listener_id=listener, episode_id=episodes[listener])
        (why,) = found.values()
        return {o.name for o in why.outlets}, why.independent_sources

    assert outlets(guest) == ({"Public Agency"}, 1)
    assert outlets(PRIMARY) == ({"Public Agency", "Personal Wire"}, 2)

    episode = episodes[guest]
    conn.execute(
        text("UPDATE segments SET start_ms = position * 1000, end_ms = position * 1000 + 900 "
             "WHERE episode_id = :e"),
        {"e": episode},
    )  # fmt: skip
    published(conn, web_config, DAY, episode_id=episode)
    personal_url = conn.execute(
        text("SELECT r.url FROM raw_items r JOIN items i ON i.raw_item_id = r.id "
             "WHERE i.title = :t"),
        {"t": PERSONAL_TITLE},
    ).scalar_one()  # fmt: skip
    with client(conn, web_config) as http:
        pages = [
            http.get("/feed.xml", params={"t": token}).text,
            http.get("/feedback", params={"e": episode, "t": token}).text,
            http.get(f"/listen/{episode}", params={"t": token}).text,
            http.get(f"/chapters/{episode}.json").text,
        ]
    for body in pages:
        assert PUBLIC_TITLE in body
        assert PERSONAL_TITLE not in body and personal_url not in body
        assert "Personal Wire" not in body


# ── The file and the table ──────────────────────────────────────────────────


def stored_marks(conn: Connection) -> dict[str, bool]:
    return dict(conn.execute(text("SELECT name, primary_only FROM sources")).tuples().all())


def test_the_mark_is_read_and_synced_and_defaults_to_false(conn: Connection) -> None:
    (plain,) = parse_sources(document(entry()))
    (marked,) = parse_sources(document(entry(primary_only=True)))
    assert plain.primary_only is False and marked == dataclasses.replace(plain, primary_only=True)

    sync_sources(conn, [plain])
    assert stored_marks(conn) == {plain.name: False}
    assert sync_sources(conn, [marked]).updated == (plain.name,)
    assert stored_marks(conn) == {plain.name: True}
    assert sync_sources(conn, [marked]).changed == 0
    sync_sources(conn, [plain])
    assert stored_marks(conn) == {plain.name: False}


def test_a_mark_that_is_not_true_or_false_is_refused() -> None:
    with pytest.raises(SourceConfigError, match="primary_only must be true or false"):
        parse_sources(document(entry(primary_only="yes")))


def test_migration_0032_marks_the_files_sources_and_downgrades(conn: Connection) -> None:
    sync_sources(conn, load_sources())
    path = Path(__file__).resolve().parents[1] / "migrations/versions/0032_primary_only_sources.py"
    spec = importlib.util.spec_from_file_location("migration_0032", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    names = set(stored_marks(conn))

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        columns = text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'sources'"
        )
        assert "primary_only" not in set(conn.execute(columns).scalars())
        migration.upgrade()

    # MARKED is frozen and the file is not, so a source may since have left the file.
    marks = stored_marks(conn)
    assert set(marks) == names
    assert {name for name, on in marks.items() if on} == set(migration.MARKED) & names
    assert len(migration.MARKED) == 32
