"""Design section 6, checked against a real Postgres.

These run against the compose database rather than SQLite, because the things
worth asserting here do not exist off Postgres: the ``vector(1536)`` columns,
the ``ivfflat`` indexes, and constraint behaviour under a real transaction.

A constraint is asserted by watching it reject a row, not by reading it out of
the catalog. The catalog only proves the DDL was written as intended; an insert
proves the database enforces it, which is what the pipeline is relying on.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from conftest import NewSource, clear_other_listeners

# The v0 tables, plus section 6's learning tables, each added by the story that
# first reads it: listen_events (EAR-24); preferences and segment_ratings
# (EAR-28); profile and bandit_arms (EAR-29).
V0_TABLES = frozenset(
    {
        "sources",
        "raw_items",
        "items",
        "stories",
        "story_items",
        "episodes",
        "segments",
        "daily_spend",
        "listen_events",
        "preferences",
        "segment_ratings",
        "profile",
        "bandit_arms",
    }
)


def _table_names(conn: Connection) -> set[str]:
    rows = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
    return {row[0] for row in rows}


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


def test_raw_items_rejects_the_same_external_id_from_one_source(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """UNIQUE (source_id, external_id) is what makes re-ingesting a feed idempotent."""
    source_id = new_source()
    _insert_raw_item(conn, source_id, "guid-1")

    with pytest.raises(IntegrityError), conn.begin_nested():
        _insert_raw_item(conn, source_id, "guid-1")


def test_raw_items_allows_the_same_external_id_from_a_different_source(
    conn: Connection,
    new_source: NewSource,
) -> None:
    """The constraint is on the pair. Two feeds can legitimately reuse a guid."""
    first = new_source("Reuters")
    second = new_source("AP")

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
    """listener_id defaults to 1; a second listener (0017) is a row in ``listeners``."""
    second = conn.execute(
        text("INSERT INTO listeners (name) VALUES ('second') RETURNING id")
    ).scalar_one()
    _insert_episode(conn, listener_id=1, episode_date="2026-09-20")
    _insert_episode(conn, listener_id=second, episode_date="2026-09-20")

    count = conn.execute(
        text("SELECT count(*) FROM episodes WHERE episode_date = '2026-09-20'")
    ).scalar_one()
    assert count == 2


def test_profile_and_seed_vectors_are_1536_dimensional(conn: Connection) -> None:
    types = dict(
        conn.execute(
            text("""
                SELECT a.attname, format_type(a.atttypid, a.atttypmod)
                FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
                WHERE c.relname = 'profile' AND a.attname LIKE '%embedding'
            """)
        ).all()
    )

    assert types == {
        "embedding": "vector(1536)",
        "seed_embedding": "vector(1536)",
        "learned_embedding": "vector(1536)",
    }


@pytest.mark.parametrize(
    "values",
    [
        "('Not Snake', 1, 1, 'other')",
        "('topic', 0, 1, 'other')",
        "('topic', 1, -1, 'other')",
        "('topic', 1, 1, 'favourite')",
    ],
    ids=["topic-not-snake-case", "alpha-zero", "beta-negative", "unknown-prior"],
)
def test_bandit_arms_refuse_impossible_rows(conn: Connection, values: str) -> None:
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(text(f"INSERT INTO bandit_arms (topic, alpha, beta, prior) VALUES {values}"))


@pytest.mark.parametrize("seconds", [44, 96])
def test_profile_length_budget_stays_in_the_designed_clamp(conn: Connection, seconds: int) -> None:
    with pytest.raises(IntegrityError), conn.begin_nested():
        conn.execute(
            text("INSERT INTO profile (listener_id, length_budget_s) VALUES (1, :s)"),
            {"s": seconds},
        )


# ── candidate_outcomes (0018, EAR-39) ──────────────────────────────────────


def _insert_outcome(conn: Connection, story_id: int, outcome: str = "picked") -> None:
    conn.execute(
        text("""
            INSERT INTO candidate_outcomes (listener_id, episode_date, story_id, outcome)
            VALUES (1, '2026-09-20', :story_id, :outcome)
        """),
        {"story_id": story_id, "outcome": outcome},
    )


def _insert_story(conn: Connection, new_source: NewSource) -> int:
    source_id = new_source()
    _insert_raw_item(conn, source_id, "guid-outcome")
    item_id = conn.execute(
        text("""
            INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                               claim_type, importance, embedding, model_version)
            SELECT id, 't', 's', ARRAY['x'], '[]', 'news', 'reported_fact', 3,
                   (SELECT array_agg(0.0 ORDER BY g)::real[]::vector
                    FROM generate_series(1, 1536) g), 'test'
            FROM raw_items WHERE external_id = 'guid-outcome'
            RETURNING id
        """)
    ).scalar_one()
    return conn.execute(
        text("""
            INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at, max_trust,
                                 embedding)
            SELECT :item, now(), now(), 0.9, embedding FROM items WHERE id = :item
            RETURNING id
        """),
        {"item": item_id},
    ).scalar_one()


def test_candidate_outcomes_refuses_an_unknown_outcome_and_a_duplicate_row(
    conn: Connection, new_source: NewSource
) -> None:
    story_id = _insert_story(conn, new_source)

    with pytest.raises(IntegrityError), conn.begin_nested():
        _insert_outcome(conn, story_id, "mystery")
    _insert_outcome(conn, story_id)
    with pytest.raises(IntegrityError), conn.begin_nested():
        _insert_outcome(conn, story_id)


def test_migration_0018_downgrades_and_upgrades_again_over_existing_rows(
    conn: Connection, new_source: NewSource
) -> None:
    """DDL is transactional in Postgres, so the migration runs here and rolls back."""
    story_id = _insert_story(conn, new_source)
    _insert_outcome(conn, story_id)
    path = Path(__file__).resolve().parents[1] / "migrations/versions/0018_candidate_outcomes.py"
    spec = importlib.util.spec_from_file_location("migration_0018", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert "candidate_outcomes" not in _table_names(conn)
        migration.upgrade()

    assert "candidate_outcomes" in _table_names(conn)
    assert conn.execute(text("SELECT count(*) FROM candidate_outcomes")).scalar_one() == 0


def _column_names(conn: Connection, table: str) -> set[str]:
    rows = conn.execute(
        text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = :table
        """),
        {"table": table},
    )
    return {row[0] for row in rows}


def test_migration_0019_downgrades_and_upgrades_again_over_existing_rows(
    conn: Connection, new_source: NewSource
) -> None:
    """EAR-38: the publisher column drops and comes back without touching source rows."""
    with_publisher = new_source("ESPN NFL", source_class="outlet", trust_score=0.80)
    without = new_source("The Guardian World", source_class="outlet", trust_score=0.85)
    conn.execute(
        text("UPDATE sources SET publisher = 'ESPN' WHERE id = :id"), {"id": with_publisher}
    )
    _insert_raw_item(conn, with_publisher, "kept-1")
    path = Path(__file__).resolve().parents[1] / "migrations/versions/0019_source_publisher.py"
    spec = importlib.util.spec_from_file_location("migration_0019", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert "publisher" not in _column_names(conn, "sources")
        assert (
            conn.execute(
                text("SELECT count(*) FROM sources WHERE id IN (:a, :b)"),
                {"a": with_publisher, "b": without},
            ).scalar_one()
            == 2
        )
        migration.upgrade()

    assert "publisher" in _column_names(conn, "sources")
    rows = conn.execute(
        text("SELECT id, name, publisher FROM sources WHERE id IN (:a, :b) ORDER BY id"),
        {"a": with_publisher, "b": without},
    ).all()
    # Upgrading over existing rows leaves them valid with no publisher until the next sync.
    assert [(r.name, r.publisher) for r in rows] == [
        ("ESPN NFL", None),
        ("The Guardian World", None),
    ]
    assert (
        conn.execute(
            text("SELECT count(*) FROM raw_items WHERE source_id = :id"), {"id": with_publisher}
        ).scalar_one()
        == 1
    )


def test_conn_cleanup_removes_listeners_that_have_referencing_rows(conn: Connection) -> None:
    """A stopped run leaves listener_topics rows; the fixture's cleanup must clear them."""
    listener_id = conn.execute(
        text("INSERT INTO listeners (name) VALUES ('leftover') RETURNING id")
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO topics (key, name, description, position)
            VALUES ('cleanup_probe', 'Cleanup probe', 'd', 900) ON CONFLICT (key) DO NOTHING
        """)
    )
    conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'cleanup_probe')"),
        {"l": listener_id},
    )

    clear_other_listeners(conn)

    other = "SELECT count(*) FROM {} WHERE {} <> 1"
    assert conn.execute(text(other.format("listeners", "id"))).scalar_one() == 0
    assert conn.execute(text(other.format("listener_topics", "listener_id"))).scalar_one() == 0
    assert conn.execute(text("SELECT count(*) FROM listeners WHERE id = 1")).scalar_one() == 1


def test_conn_cleanup_removes_a_leftover_listener_whose_user_has_a_session_and_link(
    conn: Connection,
) -> None:
    """A user row holds sessions and signin_links; the cleanup must clear them first."""
    listener_id = conn.execute(
        text("INSERT INTO listeners (name) VALUES ('leftover-user') RETURNING id")
    ).scalar_one()
    user_id = conn.execute(
        text(
            "INSERT INTO users (email, status, listener_id) "
            "VALUES ('cleanup-probe@example.test', 'active', :l) RETURNING id"
        ),
        {"l": listener_id},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO sessions (token_hash, user_id, kind, created_at, expires_at, last_seen_at)
            VALUES ('\\x01', :u, 'web', now(), now() + interval '1 day', now())
        """),
        {"u": user_id},
    )
    conn.execute(
        text("""
            INSERT INTO signin_links (token_hash, user_id, purpose, expires_at)
            VALUES ('\\x02', :u, 'signin', now() + interval '1 day')
        """),
        {"u": user_id},
    )

    clear_other_listeners(conn)

    for table, column in (("listeners", "id"), ("users", "listener_id")):
        sql = f"SELECT count(*) FROM {table} WHERE {column} <> 1"
        assert conn.execute(text(sql)).scalar_one() == 0
    for table in ("sessions", "signin_links"):
        sql = f"SELECT count(*) FROM {table} WHERE user_id = :u"
        assert conn.execute(text(sql), {"u": user_id}).scalar_one() == 0
    assert conn.execute(text("SELECT count(*) FROM listeners WHERE id = 1")).scalar_one() == 1


# ── EAR-69c tester probes: what the recursive cleanup must keep, and a cycle ──


def _session_and_link(conn: Connection, user_id: int, tag: int) -> None:
    conn.execute(
        text("""
            INSERT INTO sessions (token_hash, user_id, kind, created_at, expires_at, last_seen_at)
            VALUES (:h, :u, 'web', now(), now() + interval '1 day', now())
        """),
        {"h": bytes([0xA0, tag]), "u": user_id},
    )
    conn.execute(
        text("""
            INSERT INTO signin_links (token_hash, user_id, purpose, expires_at)
            VALUES (:h, :u, 'signin', now() + interval '1 day')
        """),
        {"h": bytes([0xB0, tag]), "u": user_id},
    )


def test_conn_cleanup_keeps_listener_1s_user_its_rows_and_unattached_users(
    conn: Connection,
) -> None:
    conn.execute(
        text("""
            INSERT INTO users (email, status, listener_id)
            VALUES ('probe-one@example.test', 'active', 1) ON CONFLICT (listener_id) DO NOTHING
        """)
    )
    one = conn.execute(text("SELECT id FROM users WHERE listener_id = 1")).scalar_one()
    waiting = conn.execute(
        text(
            "INSERT INTO users (email, status) VALUES ('probe-wait@example.test', 'waitlisted') "
            "RETURNING id"
        )
    ).scalar_one()
    leftover = conn.execute(
        text("INSERT INTO listeners (name) VALUES ('leftover-2') RETURNING id")
    ).scalar_one()
    gone = conn.execute(
        text(
            "INSERT INTO users (email, status, listener_id) "
            "VALUES ('probe-gone@example.test', 'active', :l) RETURNING id"
        ),
        {"l": leftover},
    ).scalar_one()
    for tag, user in enumerate((one, waiting, gone)):
        _session_and_link(conn, user, tag)

    clear_other_listeners(conn)

    users = set(conn.execute(text("SELECT id FROM users")).scalars())
    assert {one, waiting} <= users
    assert gone not in users
    for table in ("sessions", "signin_links"):
        kept = set(conn.execute(text(f"SELECT user_id FROM {table}")).scalars())
        assert {one, waiting} <= kept
        assert gone not in kept
    assert conn.execute(text("SELECT count(*) FROM listeners WHERE id = 1")).scalar_one() == 1


def _probe_item(conn: Connection, source_id: int, ext: str, listener: int | None) -> int:
    return conn.execute(
        text("""
            WITH r AS (
                INSERT INTO raw_items (source_id, external_id, url, raw_title, content_hash,
                                       listener_id)
                VALUES (:s, :ext, 'https://example.invalid/a', 't', 'h', :l)
                RETURNING id
            )
            INSERT INTO items (raw_item_id, title, summary, topics, entities, event_type,
                               claim_type, importance, embedding, model_version)
            SELECT r.id, 't', 's', ARRAY['x'], '[]', 'news', 'reported_fact', 3,
                   (SELECT array_agg(0.0 ORDER BY g)::real[]::vector
                    FROM generate_series(1, 1536) g), 'test'
            FROM r
            RETURNING id
        """),
        {"s": source_id, "ext": ext, "l": listener},
    ).scalar_one()


def test_conn_cleanup_never_deletes_listener_1s_rows_through_a_shared_story(
    conn: Connection, new_source: NewSource
) -> None:
    """A story can hold a leftover listener's private item (its canonical one) and a public
    item listener 1 heard. Clearing the leftover listener must not take listener 1's
    candidate_outcomes or story_items with it: either it keeps them or it refuses."""
    leftover = conn.execute(
        text("INSERT INTO listeners (name) VALUES ('leftover-3') RETURNING id")
    ).scalar_one()
    source_id = new_source()
    private = _probe_item(conn, source_id, "probe-private", leftover)
    public = _probe_item(conn, source_id, "probe-public", None)
    story = conn.execute(
        text("""
            INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at, max_trust,
                                 embedding)
            SELECT id, now(), now(), 0.9, embedding FROM items WHERE id = :i
            RETURNING id
        """),
        {"i": private},
    ).scalar_one()
    for item in (private, public):
        conn.execute(
            text("INSERT INTO story_items (story_id, item_id) VALUES (:s, :i)"),
            {"s": story, "i": item},
        )
    _insert_outcome(conn, story)

    try:
        with conn.begin_nested():
            clear_other_listeners(conn)
    except DBAPIError:
        pass  # refusing is acceptable; deleting listener 1's rows is not

    outcomes = "SELECT count(*) FROM candidate_outcomes WHERE listener_id = 1 AND story_id = :s"
    assert conn.execute(text(outcomes), {"s": story}).scalar_one() == 1
    members = "SELECT count(*) FROM story_items WHERE item_id = :i"
    assert conn.execute(text(members), {"i": public}).scalar_one() == 1


def test_conn_cleanup_ends_on_a_reference_cycle(conn: Connection) -> None:
    """Tables that reference each other or themselves (rolled back with the test): the
    cleanup refuses on a row it does not reach, and otherwise ends and clears the rest."""
    conn.execute(
        text("""
            CREATE TABLE probe_cycle_a (id bigint PRIMARY KEY,
                                        listener_id bigint REFERENCES listeners(id),
                                        b_id bigint);
            CREATE TABLE probe_cycle_b (id bigint PRIMARY KEY,
                                        a_id bigint REFERENCES probe_cycle_a(id));
            ALTER TABLE probe_cycle_a ADD FOREIGN KEY (b_id) REFERENCES probe_cycle_b(id);
            CREATE TABLE probe_cycle_self (id bigint PRIMARY KEY,
                                           listener_id bigint REFERENCES listeners(id),
                                           parent bigint REFERENCES probe_cycle_self(id));
        """)
    )
    leftover = conn.execute(
        text("INSERT INTO listeners (name) VALUES ('leftover-4') RETURNING id")
    ).scalar_one()
    for sql in (
        "INSERT INTO probe_cycle_a VALUES (1, :l, NULL), (2, 1, NULL)",
        "INSERT INTO probe_cycle_b VALUES (10, 1), (20, 2)",
        "INSERT INTO probe_cycle_self VALUES (1, :l, NULL), (2, 1, NULL)",
    ):
        conn.execute(text(sql), {"l": leftover})

    # The cleanup walks no further than the listener-referencing tables, so a row of
    # probe_cycle_b that references a leftover probe_cycle_a row makes it refuse.
    with pytest.raises(IntegrityError, match="probe_cycle_b_a_id_fkey"), conn.begin_nested():
        clear_other_listeners(conn)
    assert conn.execute(text("SELECT count(*) FROM probe_cycle_b")).scalar_one() == 2

    # With the blocker gone it ends (no recursion on the cycle or the self-reference)
    # and removes only the leftover listener's rows.
    conn.execute(text("DELETE FROM probe_cycle_b WHERE id = 10"))
    clear_other_listeners(conn)

    assert conn.execute(text("SELECT array_agg(id) FROM probe_cycle_a")).scalar_one() == [2]
    assert conn.execute(text("SELECT array_agg(id) FROM probe_cycle_b")).scalar_one() == [20]
    assert conn.execute(text("SELECT array_agg(id) FROM probe_cycle_self")).scalar_one() == [2]
