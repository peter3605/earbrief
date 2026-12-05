"""The iOS player's listening events (EAR-B28a).

Revision ID: 0031
Revises: 0030

``app_listen_events`` holds what the app's player reports per chapter (start, complete, skip, stop;
``docs/specs/listen-events.md``, decision 0018). Keyed by listener and episode, de-duplicated by the
app's own ``client_event_id``, deleted with the listener or the episode. No IP, user agent or device
id (EI-8). EAR-B29 reads it; nothing does yet. Purely additive: an empty new table, so
every existing row stays valid (EI-10); the downgrade drops it.
"""

from __future__ import annotations

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app_listen_events (
          id              bigserial PRIMARY KEY,
          listener_id     bigint NOT NULL REFERENCES listeners(id) ON DELETE CASCADE,
          episode_id      bigint NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
          chapter_index   smallint NOT NULL CHECK (chapter_index >= 0),
          segment_id      bigint REFERENCES segments(id) ON DELETE CASCADE,
          kind            text NOT NULL CHECK (kind IN ('start', 'complete', 'skip', 'stop')),
          position_ms     integer NOT NULL CHECK (position_ms >= 0),
          client_event_id uuid NOT NULL,
          occurred_at     timestamptz NOT NULL,
          received_at     timestamptz NOT NULL,
          UNIQUE (listener_id, client_event_id)
        )
    """)
    op.execute(
        "CREATE INDEX app_listen_events_listener_episode "
        "ON app_listen_events (listener_id, episode_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE app_listen_events")
