"""Private items: forwarded newsletters belong to one listener (EAR-50, docs/decisions/0004).

Revision ID: 0020
Revises: 0019

``raw_items.listener_id`` marks an item only that listener may hear or have counted;
NULL is a shared item, as every feed item is. Every existing email item becomes the
primary listener's (listener 1), since only Peter's address can forward mail.

``segments.item_id`` is the item a story segment was written from. Existing rows stay
NULL, which means "the story's canonical item": every existing segment is listener 1's,
so that is exactly what they show today.

Purely additive; the downgrade drops both columns.
"""

from __future__ import annotations

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE raw_items ADD COLUMN listener_id bigint REFERENCES listeners(id)")
    op.execute("""
        UPDATE raw_items SET listener_id = 1
        WHERE source_id IN (SELECT id FROM sources WHERE kind = 'email')
    """)
    op.execute(
        "CREATE INDEX raw_items_listener_idx ON raw_items (listener_id) "
        "WHERE listener_id IS NOT NULL"
    )
    op.execute("ALTER TABLE segments ADD COLUMN item_id bigint REFERENCES items(id)")


def downgrade() -> None:
    op.execute("ALTER TABLE segments DROP COLUMN item_id")
    op.execute("DROP INDEX raw_items_listener_idx")
    op.execute("ALTER TABLE raw_items DROP COLUMN listener_id")
