"""The topic catalog: ``topics`` and ``topic_sources`` (EAR-51, docs/specs/topic-catalog.md).

Revision ID: 0021
Revises: 0020

``topics`` holds the catalog loaded from ``config/topics.yaml`` by ``sources sync``; its key
matches the bandit's arm pattern so a later story can seed a listener's arms from chosen keys.
``topic_sources`` says which sources serve each topic. Both are shared config, with nothing
listener-specific. Rows are never deleted by the sync (a dropped topic is disabled), because
listener_topics will reference them.

Purely additive; the downgrade drops both tables.
"""

from __future__ import annotations

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE topics (
          key         text PRIMARY KEY CHECK (key ~ '^[a-z0-9]+(_[a-z0-9]+)*$'),
          name        text NOT NULL UNIQUE,
          description text NOT NULL,
          region      text,
          beta        boolean NOT NULL DEFAULT false,
          local       boolean NOT NULL DEFAULT false,
          position    integer NOT NULL,
          enabled     boolean NOT NULL DEFAULT true
        )
    """)
    op.execute("""
        CREATE TABLE topic_sources (
          topic_key text   NOT NULL REFERENCES topics(key) ON DELETE CASCADE,
          source_id bigint NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
          PRIMARY KEY (topic_key, source_id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE topic_sources")
    op.execute("DROP TABLE topics")
