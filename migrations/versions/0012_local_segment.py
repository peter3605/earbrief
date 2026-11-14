"""A segment kind for the morning's traffic and weather.

Revision ID: 0012
Revises: 0011

Traffic and weather are live local data, not news (``config/interests.md``):
they never become a story, so they cannot be a ``story`` segment, and pointing
them at a made-up story would feed them through ranking and the listening
loop. ``local`` is their own kind, about no story, like the open and sign-off.
"""

from __future__ import annotations

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE segments
          DROP CONSTRAINT segments_kind_check,
          ADD CONSTRAINT segments_kind_check
            CHECK (kind IN ('open','local','story','signoff'))
    """)


def downgrade() -> None:
    op.execute("DELETE FROM segments WHERE kind = 'local'")
    op.execute("""
        ALTER TABLE segments
          DROP CONSTRAINT segments_kind_check,
          ADD CONSTRAINT segments_kind_check
            CHECK (kind IN ('open','story','signoff'))
    """)
