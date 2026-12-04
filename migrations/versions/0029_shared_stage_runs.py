"""When the shared stages last finished (EAR-B32b).

Revision ID: 0029
Revises: 0028

With delivery by time zone (``docs/specs/time-zone-delivery.md``) the shared stages (ingest,
normalize, cluster) run in the tick that includes the primary listener, or when the last run is
older than ``SHARED_REFRESH_MINUTES``. ``morning_runs`` cannot hold that: it means "the primary's
morning run" and the jobs' quiet window reads it, so a tick for another zone must not write it.
One row is added each time the shared stages finish. Purely additive (EI-10); the downgrade drops
the table.
"""

from __future__ import annotations

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE shared_stage_runs (
            id           bigserial PRIMARY KEY,
            finished_at  timestamptz NOT NULL,
            episode_date date NOT NULL
        )
    """)
    op.execute("CREATE INDEX shared_stage_runs_finished_at ON shared_stage_runs (finished_at)")


def downgrade() -> None:
    op.execute("DROP TABLE shared_stage_runs")
