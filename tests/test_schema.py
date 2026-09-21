"""Design section 6, checked against a real Postgres.

These run against the compose database rather than SQLite, because the things
worth asserting here do not exist off Postgres: the ``vector(1536)`` columns,
the ``ivfflat`` indexes, and constraint behaviour under a real transaction.

A constraint is asserted by watching it reject a row, not by reading it out of
the catalog. The catalog only proves the DDL was written as intended; an insert
proves the database enforces it, which is what the pipeline is relying on.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url

# The v0 tables. Section 6 also specifies the learning tables, which arrive
# with the stories that read them — see test_learning_tables_are_not_here_yet.
V0_TABLES = frozenset(
    {
        "sources",
        "raw_items",
        "items",
        "stories",
        "story_items",
        "episodes",
        "segments",
    }
)

LEARNING_TABLES = frozenset({"listen_events", "preferences", "profile", "bandit_arms"})


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        engine.connect().close()
    except OperationalError as exc:
        # Skipping locally is a convenience for a machine without Docker. In CI
        # it would be a lie: a vacuous pass would report the schema as verified
        # when nothing ran. There, an unreachable database is a failure.
        if os.environ.get("CI"):
            pytest.fail(f"CI must test against a real Postgres. {database_url()} failed: {exc}")
        pytest.skip("no database. Run: docker compose up -d db && uv run alembic upgrade head")
    yield engine
    engine.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    """A connection whose work is always rolled back.

    Every test writes, so each gets the schema back in the state the migration
    left it, and the order tests run in cannot matter.
    """
    connection = engine.connect()
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


def _table_names(conn: Connection) -> set[str]:
    rows = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
    return {row[0] for row in rows}


def _new_source(conn: Connection, name: str = "Reuters") -> int:
    return conn.execute(
        text("""
            INSERT INTO sources (name, kind, class, url, trust_score)
            VALUES (:name, 'rss', 'wire', 'https://example.invalid/feed', 0.95)
            RETURNING id
        """),
        {"name": name},
    ).scalar_one()


def _insert_raw_item(conn: Connection, source_id: int, external_id: str) -> None:
    conn.execute(
        text("""
            INSERT INTO raw_items (source_id, external_id, url, raw_title, content_hash)
            VALUES (:source_id, :external_id, 'https://example.invalid/a', 'A title', 'deadbeef')
        """),
        {"source_id": source_id, "external_id": external_id},
    )


def _insert_episode(conn: Connection, listener_id: int, episode_date: str) -> None:
    conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:listener_id, :episode_date, 'pending')
        """),
        {"listener_id": listener_id, "episode_date": episode_date},
    )


def test_migration_creates_the_v0_tables(conn: Connection) -> None:
    assert _table_names(conn) >= V0_TABLES


def test_learning_tables_are_not_here_yet(conn: Connection) -> None:
    """They are specified in section 6 but deferred to the stories that use them.

    A table nobody reads is a guess about a schema nobody has tried.
    """
    assert LEARNING_TABLES.isdisjoint(_table_names(conn))


def test_embeddings_are_1536_dimensional_vectors(conn: Connection) -> None:
    types = dict(
        conn.execute(
            text("""
                SELECT c.relname, format_type(a.atttypid, a.atttypmod)
                FROM pg_attribute a
                JOIN pg_class c ON c.oid = a.attrelid
                WHERE a.attname = 'embedding' AND c.relname IN ('items', 'stories')
            """)
        ).all()
    )

    assert types == {"items": "vector(1536)", "stories": "vector(1536)"}


def test_embeddings_have_cosine_ivfflat_indexes(conn: Connection) -> None:
    indexes = {
        row[0]
        for row in conn.execute(
            text("""
                SELECT indexname FROM pg_indexes
                WHERE schemaname = 'public'
                  AND indexdef LIKE '%ivfflat%'
                  AND indexdef LIKE '%vector_cosine_ops%'
            """)
        )
    }

    assert indexes == {"items_embedding_idx", "stories_embedding_idx"}


def test_raw_items_rejects_the_same_external_id_from_one_source(conn: Connection) -> None:
    """UNIQUE (source_id, external_id) is what makes re-ingesting a feed idempotent."""
    source_id = _new_source(conn)
    _insert_raw_item(conn, source_id, "guid-1")

    with pytest.raises(IntegrityError), conn.begin_nested():
        _insert_raw_item(conn, source_id, "guid-1")


def test_raw_items_allows_the_same_external_id_from_a_different_source(
    conn: Connection,
) -> None:
    """The constraint is on the pair. Two feeds can legitimately reuse a guid."""
    first = _new_source(conn, "Reuters")
    second = _new_source(conn, "AP")

    _insert_raw_item(conn, first, "guid-1")
    _insert_raw_item(conn, second, "guid-1")

    count = conn.execute(
        text("SELECT count(*) FROM raw_items WHERE external_id = 'guid-1'")
    ).scalar_one()
    assert count == 2


def test_episodes_rejects_a_second_episode_for_one_listener_and_date(
    conn: Connection,
) -> None:
    """UNIQUE (listener_id, episode_date) is what stops a re-run double-publishing."""
    _insert_episode(conn, listener_id=1, episode_date="2026-09-20")

    with pytest.raises(IntegrityError), conn.begin_nested():
        _insert_episode(conn, listener_id=1, episode_date="2026-09-20")


def test_episodes_allows_the_same_date_for_a_different_listener(conn: Connection) -> None:
    """listener_id defaults to 1; multi-listener is a later migration, not a rewrite."""
    _insert_episode(conn, listener_id=1, episode_date="2026-09-20")
    _insert_episode(conn, listener_id=2, episode_date="2026-09-20")

    count = conn.execute(
        text("SELECT count(*) FROM episodes WHERE episode_date = '2026-09-20'")
    ).scalar_one()
    assert count == 2
