"""When a bandit arm graduated (EAR-B1, design section 9).

An arm graduates once it has 8 or more rated exploration trials and a
posterior mean above the median topic weight. It then joins ``topic_weights``
and is never explored again. That has to be recorded, not recomputed:
graduating is a promotion, and an arm whose mean later slipped under a rising
median would otherwise drop back into exploration and take a slot from an arm
that has not proved itself yet. Null means not graduated.

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE bandit_arms ADD COLUMN graduated_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE bandit_arms DROP COLUMN graduated_at")
