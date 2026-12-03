"""Listeners can be unstarted (EAR-55, docs/specs/waitlist.md, decision 0007).

Revision ID: 0023
Revises: 0022

``listeners.started_at`` is NULL for a listener made by activation, who gets no episode until
onboarding (EAR-58) starts them. The column's default is ``now()``, so every existing listener,
the primary included, takes the migration's time and is started, and ``listeners.create`` and
``admin add-listener`` need no change.

Purely additive; the downgrade drops the column.
"""

from __future__ import annotations

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE listeners ADD COLUMN started_at timestamptz DEFAULT now()")


def downgrade() -> None:
    op.execute("ALTER TABLE listeners DROP COLUMN started_at")
