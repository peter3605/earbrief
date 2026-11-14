"""Feed tokens that can be rotated with a grace period (design section 12).

The feed token lives in ``FEED_TOKEN``, which the running container cannot have
changed under it. Rotation therefore keeps the tokens here, read per request:

- **``token_hash``** is SHA-256 of the token, never the token itself, so a
  leaked dump does not hand out the feed.
- **``expires_at``** NULL marks the current token, of which there is at most
  one. A retired token keeps working until its ``expires_at``.

While the table is empty nothing has been rotated and ``FEED_TOKEN`` alone is
the token.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE feed_tokens (
          id bigserial PRIMARY KEY,
          token_hash bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
          created_at timestamptz NOT NULL DEFAULT now(),
          expires_at timestamptz,
          CHECK (expires_at IS NULL OR expires_at > created_at)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX feed_tokens_one_current
          ON feed_tokens ((expires_at IS NULL)) WHERE expires_at IS NULL
    """)


def downgrade() -> None:
    op.execute("DROP TABLE feed_tokens")
