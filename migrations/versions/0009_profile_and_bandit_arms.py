"""The listener profile and the exploration arms, seeded by setup (design section 9.0).

``profile`` is design section 6's table with four additions, all for cold start:

- **``seed_embedding``** and **``learned_embedding``** are the two vectors
  section 9.0 blends (``seed_weight · seed_vec + (1 - seed_weight) ·
  learned_vec``) into ``embedding``, which ranking reads. With only the blend
  stored, neither could be re-weighted as listening data arrives: setup would
  have to wait for the nightly job, and the nightly job for setup.
- **``interests``** are the statements themselves, as phrases. They are what the
  seed was computed from, and the setup page shows them back.
- **``seeded_at``** says when setup last ran; null means it never has.

``seed_weight`` is not stored: it is a function of completed segments, which
``listen_events`` already holds.

``bandit_arms`` is section 6's table with two additions:

- **``prior``** names which row of the section 9.0 table the arm was seeded
  from (stated interest, adjacent, everything else, excluded), so the priors
  can be inspected and the setup page can say why an arm is where it is.
- **``disabled``**: an explicitly excluded topic is never sampled. A flag rather
  than a deleted row, so a later setup that drops the exclusion re-enables it
  with whatever the arm had learned.

``preferences.kind`` tells the setup answer from typed feedback. A new setup
replaces the last one's rules, so it has to find them, and "no episode" is not
a safe test: a feedback row's episode is SET NULL when the episode is deleted.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE profile (
          listener_id     bigint PRIMARY KEY DEFAULT 1,
          embedding       vector(1536),
          seed_embedding  vector(1536),
          learned_embedding vector(1536),
          interests      text[] NOT NULL DEFAULT '{}',
          topic_weights   jsonb NOT NULL DEFAULT '{}'
            CHECK (jsonb_typeof(topic_weights) = 'object'),
          length_budget_s int NOT NULL DEFAULT 70
            CHECK (length_budget_s BETWEEN 45 AND 95),
          seeded_at       timestamptz,
          updated_at      timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE bandit_arms (
          topic       text PRIMARY KEY CHECK (topic ~ '^[a-z0-9]+(_[a-z0-9]+)*$'),
          alpha       numeric NOT NULL DEFAULT 1 CHECK (alpha > 0),
          beta        numeric NOT NULL DEFAULT 1 CHECK (beta > 0),
          trials      int NOT NULL DEFAULT 0 CHECK (trials >= 0),
          prior       text NOT NULL DEFAULT 'other'
            CHECK (prior IN ('stated', 'adjacent', 'other', 'excluded')),
          disabled    boolean NOT NULL DEFAULT false,
          updated_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        ALTER TABLE preferences ADD COLUMN kind text NOT NULL DEFAULT 'feedback'
          CHECK (kind IN ('feedback', 'setup'))
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN kind")
    op.execute("DROP TABLE bandit_arms")
    op.execute("DROP TABLE profile")
