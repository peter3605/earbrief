"""One row per segment that a request for ``/audio/<id>.mp3`` overlapped.

v1's listen tracking (design section 8) cannot see a player, only the byte
ranges podcast apps ask for. The audio route logs what it served here, raw;
the nightly sessionizer turns those rows into ``start``/``complete``/``skip``
events later, against real request patterns rather than guessed ones.

A request becomes one row per segment its range overlaps, all sharing a
``request_id``. Apps ask for large chunks that span several segments, so
"the segment a request belongs to" is not one segment. A range that overlaps
no segment (the ID3 tag, the silence between segments, an episode published
before segment byte offsets existed) still gets a row, with ``segment_id``
NULL, so the request is not lost.

``range_start``/``range_end`` are the bytes actually served, ``range_end``
exclusive like ``segments.end_byte``. ``range_header`` is the header as sent,
NULL for a request for the whole file. ``position_ms`` is where in the episode
the overlap with the segment starts.

Section 6 has ``event`` for the derived events. Raw rows are ``range``.

IP and user agent are HMACs under a per-install salt (section 12). The raw IP
is never stored.

``segment_id`` is SET NULL on delete: re-scripting an episode replaces its
segments, and that must not fail, nor take the raw requests with it.

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE listen_events (
          id            bigserial PRIMARY KEY,
          request_id    uuid NOT NULL,
          segment_id    bigint REFERENCES segments(id) ON DELETE SET NULL,
          episode_id    bigint NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
          event         text NOT NULL
            CHECK (event IN ('range','start','progress','complete','skip')),
          position_ms   int CHECK (position_ms >= 0),
          range_header  text,
          range_start   bigint,
          range_end     bigint,
          ua_hash       text,
          ip_hash       text,
          created_at    timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT listen_events_range
            CHECK ((range_start IS NULL AND range_end IS NULL)
                   OR (range_start >= 0 AND range_end > range_start))
        )
    """)
    # The sessionizer groups an episode's requests by listener in time order.
    op.execute("""
        CREATE INDEX listen_events_episode_time
          ON listen_events (episode_id, created_at)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE listen_events")
