"""topic changes after sign-up, and the catalog topics' vectors

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-28

``docs/specs/topic-changes.md`` (EAR-B55, decision 0035). ``topic_changes`` is what a started
listener turned on or off since sign-up, one row per topic; the ``prev_`` columns hold what the
row was before its last flip, so that undoing the flip restores it. ``topic_vectors`` is the
embedding of each catalog topic's name and description, shared by all listeners and holding catalog
text only.
No backfill: a listener with no row is left as they are.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE topic_changes (
            listener_id bigint NOT NULL REFERENCES listeners(id),
            topic_key text NOT NULL REFERENCES topics(key),
            change text NOT NULL CHECK (change IN ('added', 'removed')),
            changed_at timestamptz NOT NULL,
            rated_at_change integer NOT NULL,
            prev_changed_at timestamptz,
            prev_rated_at_change integer,
            PRIMARY KEY (listener_id, topic_key),
            CHECK ((prev_changed_at IS NULL) = (prev_rated_at_change IS NULL))
        )
    """)
    op.execute("""
        CREATE TABLE topic_vectors (
            topic_key text PRIMARY KEY REFERENCES topics(key),
            embed_model text NOT NULL,
            source_text text NOT NULL,
            embedding vector(1536) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE topic_vectors")
    op.execute("DROP TABLE topic_changes")
