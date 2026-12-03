"""Account deletion: retired spend and the audio deletion queue (EAR-60b).

Revision ID: 0027
Revises: 0026

``retired_spend`` keeps a deleted listener's usage per date, so the day's global spend never
drops because someone deleted their account (design 18.9). ``audio_deletions`` queues the
episode ids whose files the worker must remove: the web container's audio mount is read-only, and
the episode rows are already gone, so there is no foreign key
(``docs/specs/account-deletion.md``, decision 0013).

Purely additive (EI-10); neither table has a listener or user column. The downgrade drops both.
"""

from __future__ import annotations

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE retired_spend (
            episode_date    date PRIMARY KEY,
            tokens          bigint NOT NULL DEFAULT 0,
            tts_characters  bigint NOT NULL DEFAULT 0
        )
    """)
    op.execute("""
        CREATE TABLE audio_deletions (
            episode_id  bigint PRIMARY KEY,
            queued_at   timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE audio_deletions")
    op.execute("DROP TABLE retired_spend")
