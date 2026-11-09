"""Usage per listener and episode date, so the daily spend cap survives re-runs.

The in-memory budgets reset with each process, and the episode row does not
exist until the script stage, so neither can hold a day's spend. Usage is stored
rather than cents so the figure stays auditable when the rates change.

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE daily_spend (
          listener_id     bigint NOT NULL DEFAULT 1,
          episode_date    date NOT NULL,
          tokens          bigint NOT NULL DEFAULT 0 CHECK (tokens >= 0),
          tts_characters  bigint NOT NULL DEFAULT 0 CHECK (tts_characters >= 0),
          PRIMARY KEY (listener_id, episode_date)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE daily_spend")
