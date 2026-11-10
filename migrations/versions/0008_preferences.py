"""Typed preferences and per-segment thumbs, from the feedback page.

``preferences`` is design section 6's table with two deliberate differences:

- **``active`` lives on each rule, not the row.** Section 8 says parsed rules
  "can be toggled off individually", and one sentence ("less transfer rumors,
  more tactics") can parse into several. So ``parsed_rules`` is a JSON array of
  rule objects, each with its own ``"active"``; a row-level flag would be a
  second switch with no meaning of its own.
- **``episode_id``** records which episode's feedback page the text came from.
  Nullable: the setup conversation (section 9.0) writes rows that belong to no
  episode. SET NULL on delete, because the preference outlives the episode.

``text_raw`` is what was typed, verbatim, and is never rewritten: the rules are
derived from it and can be re-derived.

``segment_ratings`` holds the thumbs up/down. Section 6 has no table for them;
they are one row per story segment, the latest press winning, because a rating
is a state the listener sets, not an event stream. CASCADE with the segment: a
segment is only deleted when an unpublished episode is re-scripted, and a thumb
on a script that no longer exists rates nothing.

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE preferences (
          id           bigserial PRIMARY KEY,
          listener_id  bigint NOT NULL DEFAULT 1,
          episode_id   bigint REFERENCES episodes(id) ON DELETE SET NULL,
          text_raw     text NOT NULL CHECK (length(btrim(text_raw)) > 0),
          parsed_rules jsonb NOT NULL DEFAULT '[]'
            CHECK (jsonb_typeof(parsed_rules) = 'array'),
          created_at   timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE segment_ratings (
          segment_id  bigint PRIMARY KEY REFERENCES segments(id) ON DELETE CASCADE,
          rating      smallint NOT NULL CHECK (rating IN (-1, 1)),
          updated_at  timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE segment_ratings")
    op.execute("DROP TABLE preferences")
