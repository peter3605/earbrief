"""The topics a listener chose in onboarding (EAR-58, docs/specs/onboarding.md).

Revision ID: 0025
Revises: 0024

``listener_topics`` holds one row per (listener, topic) the listener picked from the catalog.
Onboarding writes it and EAR-60's topics page will read it; the ranking does not read it yet
(decision 0010).

Purely additive (EI-10); the downgrade drops the table.
"""

from __future__ import annotations

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE listener_topics (
            listener_id bigint NOT NULL REFERENCES listeners(id),
            topic_key   text   NOT NULL REFERENCES topics(key),
            chosen_at   timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (listener_id, topic_key)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE listener_topics")
