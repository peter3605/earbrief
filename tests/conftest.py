"""Shared fixtures.

The database fixtures live here rather than in one test module because more than
one module needs them, and the rule they encode — skip without a database
locally, fail in CI — has to be stated once. Two copies of it would eventually
disagree, and the copy that quietly skipped would be the one running in CI.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief.db import database_url


class NewSource(Protocol):
    """Inserts a ``sources`` row and returns its id."""

    def __call__(
        self,
        name: str = ...,
        *,
        kind: str = ...,
        source_class: str = ...,
        url: str | None = ...,
        trust_score: float = ...,
        enabled: bool = ...,
        etag: str | None = ...,
        last_modified: str | None = ...,
        fail_count: int = ...,
    ) -> int: ...


@pytest.fixture
def anyio_backend() -> str:
    # One backend is enough; the app only ever runs on asyncio.
    return "asyncio"


@pytest.fixture(scope="session")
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


def clear_other_listeners(connection: Connection) -> None:
    """Delete every listener but 1, and the rows that would block deleting them.

    A run stopped part-way (a timeout, a kill) leaves committed rows behind, among
    them rows in tables whose foreign key has no ON DELETE CASCADE
    (``listener_topics``, ``jobs`` and others). The tables are read from the
    catalog, so a table added later is covered too. The walk is bounded on purpose:

    1. rows in tables with a single-column foreign key to ``listeners`` whose
       column is not 1 are deleted;
    2. before the ``users`` rows go, the rows with a foreign key to those users
       (``sessions``, ``signin_links``) go, for users of a leftover listener only;
    3. the listeners go.

    Foreign keys with ON DELETE CASCADE or SET NULL are left to the database. The
    walk does not go further (not through raw_items, items or stories): those rows
    can be shared with listener 1, and a leftover this does not cover raises, which
    is better than deleting rows that are not a leftover listener's.
    """
    for table, column in _fk_columns(connection, "listeners"):
        if table == "users":
            for child, child_column in _fk_columns(connection, "users"):
                connection.execute(
                    text(
                        f'DELETE FROM {child} WHERE "{child_column}" IN '
                        f'(SELECT id FROM users WHERE "{column}" <> 1)'
                    )
                )
        connection.execute(text(f'DELETE FROM {table} WHERE "{column}" <> 1'))
    connection.execute(text("DELETE FROM listeners WHERE id <> 1"))


def _fk_columns(connection: Connection, referenced: str) -> list[tuple[str, str]]:
    """(table, column) for each single-column foreign key to ``referenced`` that the
    database does not handle itself (no ON DELETE CASCADE or SET NULL)."""
    return [
        (row[0], row[1])
        for row in connection.execute(
            text("""
                SELECT c.conrelid::regclass::text, a.attname
                FROM pg_constraint c
                JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
                WHERE c.contype = 'f' AND c.confrelid = CAST(:t AS regclass)
                  AND c.confdeltype NOT IN ('c', 'n') AND array_length(c.conkey, 1) = 1
                ORDER BY 1, 2
            """),
            {"t": referenced},
        )
    ]


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    """A connection whose work is always rolled back.

    Every test that uses this writes, so each gets the schema back in the state
    the migration left it, and the order tests run in cannot matter.

    It also starts from that state. The dev database holds whatever
    ``sources sync`` and real runs have put there, and tests that assert
    "ingest loaded exactly these sources" would otherwise see them too.
    TRUNCATE is transactional in Postgres, so the rollback puts it all back.
    CASCADE reaches every table that hangs off ``sources``. ``normalize_cache``,
    ``episodes``, ``daily_spend``, ``preferences`` and ``pipeline_runs`` hang
    off nothing (a preference outlives its episode), so they are named. A cached
    extraction from a local run must not turn a test's expected model call into
    a cache hit, a local episode must not collide with a test's episode date,
    and a rule typed into the local feedback page, or a profile seeded by the
    local setup page, must not reshape a test's selection. A feed token rotated
    against the local database must not turn the tests' token into a stale one,
    and a local run's ``pipeline_runs`` row must not show up in a test's metrics.
    """
    connection = engine.connect()
    transaction = connection.begin()
    connection.execute(
        text(
            "TRUNCATE sources, normalize_cache, episodes, daily_spend, preferences, "
            "profile, bandit_arms, feed_tokens, pipeline_runs, jobs, morning_runs, "
            "shared_stage_runs, topic_vectors CASCADE"
        )
    )
    # Listener 1 is the migration's and every test's default; a listener added
    # against the local database must not get an episode in a test's run.
    clear_other_listeners(connection)
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


@pytest.fixture
def new_source(conn: Connection) -> NewSource:
    """Insert a source row and return its id.

    Ingest and the schema tests both need sources to exist before they can do
    anything, and both care about different columns, so the defaults here are
    the boring ones and every field is overridable.
    """

    def _new_source(
        name: str = "Reuters",
        *,
        kind: str = "rss",
        source_class: str = "wire",
        url: str | None = "https://example.invalid/feed",
        trust_score: float = 0.95,
        enabled: bool = True,
        etag: str | None = None,
        last_modified: str | None = None,
        fail_count: int = 0,
    ) -> int:
        return conn.execute(
            text("""
                INSERT INTO sources
                    (name, kind, class, url, trust_score, enabled, etag, last_modified,
                     fail_count)
                VALUES
                    (:name, :kind, :source_class, :url, :trust_score, :enabled, :etag,
                     :last_modified, :fail_count)
                RETURNING id
            """),
            {
                "name": name,
                "kind": kind,
                "source_class": source_class,
                "url": url,
                "trust_score": trust_score,
                "enabled": enabled,
                "etag": etag,
                "last_modified": last_modified,
                "fail_count": fail_count,
            },
        ).scalar_one()

    return _new_source


# Recording per-file durations (EAR-69). Inert unless EARBRIEF_DURATIONS_OUT names a file;
# scripts/test.sh sets it when RECORD_DURATIONS=1. Merges into the file, keeping other files.
_file_seconds: dict[str, float] = {}


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if os.environ.get("EARBRIEF_DURATIONS_OUT"):
        path = report.nodeid.split("::")[0]
        _file_seconds[path] = _file_seconds.get(path, 0.0) + report.duration


def pytest_sessionfinish(session: pytest.Session) -> None:
    out = os.environ.get("EARBRIEF_DURATIONS_OUT")
    if not out or not _file_seconds:
        return
    target = Path(out)
    try:
        merged = json.loads(target.read_text())
    except (OSError, ValueError):
        merged = {}
    merged.update({k: round(v, 1) for k, v in _file_seconds.items()})
    target.write_text(json.dumps(dict(sorted(merged.items())), indent=2) + "\n")
