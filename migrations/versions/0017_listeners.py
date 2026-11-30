"""Listeners: a second listener with their own feed token, profile and arms (EAR-B11).

Revision ID: 0017
Revises: 0016

0001 put ``listener_id`` (default 1) on every per-listener table so that a
second listener would be a migration, not a rewrite. This is that migration:

- ``listeners`` names them. Listener 1 is ``primary``, the one every existing
  row already belongs to; ``python -m earbrief.admin add-listener`` adds more.
- ``episodes``, ``daily_spend``, ``preferences``, ``profile`` and
  ``pipeline_runs`` already carry ``listener_id``; it now references
  ``listeners``.
- ``feed_tokens`` and ``bandit_arms`` were global and get the column. A feed
  token now says whose feed it opens, and "one current token" is per listener.
  An arm's posterior is one listener's thumbs, so the key is
  ``(listener_id, topic)``.

``segments``, ``segment_ratings`` and ``listen_events`` hang off an episode,
which already says whose it is. Stories, items and sources are shared: every
listener's episode is picked from the same day's stories.

The ``DEFAULT 1`` stays on every column so an operator's hand-written insert
keeps meaning the primary listener; the code passes ``listener_id`` explicitly.
"""

from __future__ import annotations

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

#: Tables that already had ``listener_id`` and now reference ``listeners``.
_REFERENCING = ("episodes", "daily_spend", "preferences", "profile", "pipeline_runs")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE listeners (
          id          bigserial PRIMARY KEY,
          name        text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9][a-z0-9_-]{0,39}$'),
          created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("INSERT INTO listeners (id, name) VALUES (1, 'primary')")
    op.execute("SELECT setval(pg_get_serial_sequence('listeners', 'id'), 1)")

    for table in _REFERENCING:
        op.execute(f"""
            ALTER TABLE {table}
              ADD CONSTRAINT {table}_listener_fk
              FOREIGN KEY (listener_id) REFERENCES listeners(id)
        """)

    op.execute("""
        ALTER TABLE feed_tokens
          ADD COLUMN listener_id bigint NOT NULL DEFAULT 1 REFERENCES listeners(id)
    """)
    op.execute("DROP INDEX feed_tokens_one_current")
    op.execute("""
        CREATE UNIQUE INDEX feed_tokens_one_current
          ON feed_tokens (listener_id) WHERE expires_at IS NULL
    """)

    op.execute("""
        ALTER TABLE bandit_arms
          ADD COLUMN listener_id bigint NOT NULL DEFAULT 1 REFERENCES listeners(id)
    """)
    op.execute("ALTER TABLE bandit_arms DROP CONSTRAINT bandit_arms_pkey")
    op.execute("ALTER TABLE bandit_arms ADD PRIMARY KEY (listener_id, topic)")


def downgrade() -> None:
    # Only the primary listener survives a downgrade: the old schema has room
    # for one feed token and one set of arms.
    op.execute("DELETE FROM bandit_arms WHERE listener_id <> 1")
    op.execute("ALTER TABLE bandit_arms DROP CONSTRAINT bandit_arms_pkey")
    op.execute("ALTER TABLE bandit_arms DROP COLUMN listener_id")
    op.execute("ALTER TABLE bandit_arms ADD PRIMARY KEY (topic)")

    op.execute("DELETE FROM feed_tokens WHERE listener_id <> 1")
    op.execute("DROP INDEX feed_tokens_one_current")
    op.execute("ALTER TABLE feed_tokens DROP COLUMN listener_id")
    op.execute("""
        CREATE UNIQUE INDEX feed_tokens_one_current
          ON feed_tokens ((expires_at IS NULL)) WHERE expires_at IS NULL
    """)

    for table in _REFERENCING:
        op.execute(f"DELETE FROM {table} WHERE listener_id <> 1")
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {table}_listener_fk")
    op.execute("DROP TABLE listeners")
