"""The automated judge's verdict on each episode's script (design sections 7 and 10).

- **``judge_score``** is design section 10's live metric: the mean of the four
  criteria, 1.0-5.0 to one decimal. NULL means the script was not judged (no
  judge configured, or no usable verdict), never "scored zero".
- **``judge_detail``** holds what the score was made of: the four criteria and
  the judge's notes, so a low score can be read back rather than taken on trust.

Both describe the script that is in ``segments``: a rewrite replaces them along
with the segments.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE episodes
          ADD COLUMN judge_score numeric(2, 1)
            CHECK (judge_score BETWEEN 1 AND 5),
          ADD COLUMN judge_detail jsonb
            CHECK (jsonb_typeof(judge_detail) = 'object'),
          ADD CONSTRAINT episodes_judge_detail_with_score
            CHECK ((judge_score IS NULL) = (judge_detail IS NULL))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE episodes
          DROP CONSTRAINT episodes_judge_detail_with_score,
          DROP COLUMN judge_detail,
          DROP COLUMN judge_score
    """)
