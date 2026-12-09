"""Each listener's time zone (EAR-B32a).

Revision ID: 0028
Revises: 0027

``listeners.time_zone`` is an IANA name, default ``America/New_York``, so every existing
listener (the primary included) keeps today's schedule. Nothing reads it for scheduling until
EAR-B32b (``docs/specs/time-zone-delivery.md``). Purely additive (EI-10); the downgrade drops
the column.
"""

from __future__ import annotations

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE listeners ADD COLUMN time_zone text NOT NULL DEFAULT 'America/New_York'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE listeners DROP COLUMN time_zone")
