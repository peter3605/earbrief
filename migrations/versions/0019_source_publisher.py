"""Sources have a publisher (EAR-38, docs/decisions/0001).

Revision ID: 0019
Revises: 0018

Independence is counted by publisher, not by feed: one outlet with several feed
rows (ESPN NFL and ESPN NBA) is one originating outlet (DESIGN section 3 rule 5,
section 7). ``publisher`` is nullable; NULL means the source's own name, so a
single-feed outlet needs nothing and existing rows stay valid. ``sources sync``
fills it from ``config/sources.yaml``.

Purely additive; the downgrade drops the column.
"""

from __future__ import annotations

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sources ADD COLUMN publisher text")


def downgrade() -> None:
    op.execute("ALTER TABLE sources DROP COLUMN publisher")
