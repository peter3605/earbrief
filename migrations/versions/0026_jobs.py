"""First-episode jobs and the morning run's marker (EAR-59, docs/specs/first-episode-jobs.md).

Revision ID: 0026
Revises: 0025

``jobs`` queues work for a once-a-minute runner; the only kind is ``first_episode``, one per
listener (the UNIQUE key makes "one per account" a database rule). ``morning_runs`` records, per
episode date, when the morning run started, when the day's stories were built and when it
finished, so a job knows which date to build and when to keep out of the run's way
(decision 0011).

Purely additive (EI-10); the downgrade drops both tables.
"""

from __future__ import annotations

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE jobs (
            id           bigserial PRIMARY KEY,
            listener_id  bigint NOT NULL REFERENCES listeners(id),
            kind         text NOT NULL CHECK (kind IN ('first_episode')),
            status       text NOT NULL DEFAULT 'queued'
                         CHECK (status IN ('queued', 'running', 'published', 'failed', 'skipped')),
            episode_date date,
            outcome      text,
            created_at   timestamptz NOT NULL DEFAULT now(),
            started_at   timestamptz,
            finished_at  timestamptz,
            UNIQUE (listener_id, kind)
        )
    """)
    op.execute("""
        CREATE TABLE morning_runs (
            episode_date      date PRIMARY KEY,
            started_at        timestamptz NOT NULL,
            stories_built_at  timestamptz,
            finished_at       timestamptz
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE morning_runs")
    op.execute("DROP TABLE jobs")
