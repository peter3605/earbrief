"""Where each segment's audio starts and ends in the published episode file.

v1's listen tracking (design section 8) sees byte ranges in requests for
``/audio/<id>.mp3`` and needs to know which segment those bytes belong to.
Publish fills these in from the encoded file itself: ``start_byte`` is where
the MPEG frame holding ``start_ms`` begins, ``end_byte`` (exclusive) where the
frame holding ``end_ms`` begins. Both count from the start of the file, ID3 tag
included, so they compare directly with a ``Range`` header.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE segments
          ADD COLUMN start_byte bigint,
          ADD COLUMN end_byte   bigint,
          ADD CONSTRAINT segments_byte_range
            CHECK ((start_byte IS NULL AND end_byte IS NULL)
                   OR (start_byte >= 0 AND end_byte >= start_byte))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE segments
          DROP CONSTRAINT segments_byte_range,
          DROP COLUMN end_byte,
          DROP COLUMN start_byte
    """)
