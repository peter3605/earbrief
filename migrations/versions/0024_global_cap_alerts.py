"""The global spend cap alerts once per episode date (EAR-56, docs/specs/run-concurrency.md).

Revision ID: 0024
Revises: 0023

``global_cap_alerts`` holds one row per episode date for which the "global spend cap reached"
notification has been sent. The morning run inserts the date with ON CONFLICT DO NOTHING and
alerts only when the insert returned a row, so a rerun of the date, or a later first-episode job
(EAR-59), cannot alert twice (decision 0008).

Purely additive (EI-10); the downgrade drops the table.
"""

from __future__ import annotations

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE global_cap_alerts (
            episode_date date PRIMARY KEY,
            sent_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE global_cap_alerts")
