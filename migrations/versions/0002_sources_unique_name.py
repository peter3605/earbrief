"""One row per source name.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-29

``python -m earbrief.sources sync`` upserts ``config/sources.yaml`` into
``sources`` and needs a key to ``ON CONFLICT`` against. The key is the name, not
the url: a publisher moving its feed is an edit to the same source, and keying
on url would orphan that source's ``raw_items`` history under a dead row.
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sources ADD CONSTRAINT sources_name_key UNIQUE (name)")


def downgrade() -> None:
    op.execute("ALTER TABLE sources DROP CONSTRAINT sources_name_key")
