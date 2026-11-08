"""Segments for the open and sign-off, and each segment's estimated length.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-08

Design section 4 gives an episode an open, 5-7 story segments and a sign-off,
each its own audio file. Section 6 has every segment point at a story, but the
open and the sign-off are about no story. Pointing them at a made-up one would
put a fake row in ``stories`` that clustering and the replay harness then have
to know to skip.

So a segment now has a ``kind``, and ``story_id`` is required exactly when the
kind is ``story``. The CHECK keeps that in the database, not only in the
script stage.

``est_seconds`` is the script's estimate of each segment's spoken length
(section 7, stage 5). The model gives it for story segments, and grounding
validation will check it against the length budget. Without a column it would
exist only in a log line.
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE segments
          ADD COLUMN kind text NOT NULL DEFAULT 'story'
            CHECK (kind IN ('open','story','signoff')),
          ADD COLUMN est_seconds int CHECK (est_seconds > 0),
          ALTER COLUMN story_id DROP NOT NULL,
          ADD CONSTRAINT segments_story_iff_kind_story
            CHECK ((kind = 'story') = (story_id IS NOT NULL))
    """)


def downgrade() -> None:
    # An open or sign-off row cannot satisfy the old NOT NULL, so they go.
    op.execute("DELETE FROM segments WHERE kind <> 'story'")
    op.execute("""
        ALTER TABLE segments
          DROP CONSTRAINT segments_story_iff_kind_story,
          ALTER COLUMN story_id SET NOT NULL,
          DROP COLUMN est_seconds,
          DROP COLUMN kind
    """)
