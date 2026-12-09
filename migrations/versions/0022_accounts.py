"""Accounts, sign-in links, sessions and rate-limit events (EAR-54, docs/specs/accounts.md).

Revision ID: 0022
Revises: 0021

``users`` is DESIGN section 18.2's table: one row per person, optionally tied to a listener. The
email check keeps every address stored lower-case and trimmed, so the unique index means what it
says. ``signin_links`` and ``sessions`` hold only SHA-256 hashes of their tokens (EI-8). The
``invite`` purpose and ``api`` kind are allowed now so EAR-55 and EAR-B26 need no constraint
change. ``rate_events`` counts attempts per keyed hash, in Postgres so a restart does not reset it.

Purely additive; the downgrade drops the four tables.
"""

from __future__ import annotations

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
          id               bigserial PRIMARY KEY,
          email            text NOT NULL UNIQUE CHECK (email = lower(btrim(email))),
          status           text NOT NULL
                           CHECK (status IN ('waitlisted','invited','active','deleted')),
          listener_id      bigint UNIQUE REFERENCES listeners(id),
          is_admin         boolean NOT NULL DEFAULT false,
          requested_topics text[] NOT NULL DEFAULT '{}',
          created_at       timestamptz NOT NULL DEFAULT now(),
          invited_at       timestamptz,
          activated_at     timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE signin_links (
          token_hash bytea PRIMARY KEY,
          user_id    bigint NOT NULL REFERENCES users(id),
          purpose    text NOT NULL CHECK (purpose IN ('signin','invite')),
          expires_at timestamptz NOT NULL,
          used_at    timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
          token_hash   bytea PRIMARY KEY,
          user_id      bigint NOT NULL REFERENCES users(id),
          kind         text NOT NULL CHECK (kind IN ('web','api')),
          created_at   timestamptz NOT NULL,
          expires_at   timestamptz NOT NULL,
          last_seen_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE rate_events (
          scope    text NOT NULL,
          key_hash text NOT NULL,
          at       timestamptz NOT NULL
        )
    """)
    op.execute("CREATE INDEX rate_events_key ON rate_events (scope, key_hash, at)")
    op.execute("CREATE INDEX signin_links_user ON signin_links (user_id)")
    op.execute("CREATE INDEX sessions_user ON sessions (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE rate_events")
    op.execute("DROP TABLE sessions")
    op.execute("DROP TABLE signin_links")
    op.execute("DROP TABLE users")
