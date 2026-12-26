"""The voice cache deletion queue (EAR-B40, decision 0029).

Revision ID: 0033
Revises: 0032

``cache_deletions`` queues the voice-cache keys of a deleted account's segments, which the worker
removes from ``AUDIO_DIR/cache``. It holds hashes, never text, and no listener or user column
(``docs/specs/account-deletion.md``).

Purely additive (EI-10). The downgrade drops the table.
"""

from __future__ import annotations

from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE cache_deletions (
            cache_key  text PRIMARY KEY,
            queued_at  timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE cache_deletions")
