"""The normalize cache, keyed by content hash and model version.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-08

Design section 7, stage 2: results are cached by ``content_hash`` +
``model_version`` so a re-run costs nothing. ``items`` cannot be that cache on
its own, for two reasons:

- The same text arrives under more than one ``raw_items`` row (a syndicated
  story in two feeds, a feed re-issuing a guid). The cache answers by text,
  ``items`` by row.
- An entry the model gets wrong twice is dropped (max one retry). Remembering
  that verdict is what keeps a re-run at zero calls instead of re-asking every
  night. Those rows have a NULL ``extraction`` and ``embedding``.

``model_version`` names the extraction model, the embedding model and the prompt
version together, so changing any of them misses the cache on purpose.
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE normalize_cache (
          content_hash  text NOT NULL,
          model_version text NOT NULL,
          extraction    jsonb,
          embedding     vector(1536),
          created_at    timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (content_hash, model_version),
          CHECK ((extraction IS NULL) = (embedding IS NULL))
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS normalize_cache")
