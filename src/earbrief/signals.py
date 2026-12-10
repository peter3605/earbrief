"""One learning signal per (listener, story segment): a thumb, else the app player's last verdict.

Why: since EAR-B29 the nightly profile update, the exploration bandit and ``follow_up_bonus``
learn from thumbs and from the app's listening events at the same weight (decision 0019, spec
``docs/specs/app-signals.md``, DESIGN section 9). All three read this one definition, so they can
never disagree about what a segment's signal is.

A thumb (``segment_ratings`` 1 or -1) wins. Otherwise the latest ``complete`` (+1) or ``skip``
(-1) in ``app_listen_events`` by ``occurred_at`` then ``id``. ``start`` and ``stop`` give nothing,
and neither do events with no segment or on a non-story segment. Everything is filtered by the
listener (EI-4). With no events every signal is a thumb, so outputs equal the thumbs-only ones
(EI-11).

Bound parameters the fragment needs: ``:listener`` and ``:rated_before`` (a timestamptz or NULL).
With a cutoff, thumbs count by ``updated_at`` and events by the server's ``received_at``.
"""

from __future__ import annotations

#: Prepend to a query (it starts with ``WITH``) and read ``signals`` in it.
SIGNALS_CTE = """
    WITH signal_thumbs AS (
        SELECT g.segment_id, g.rating AS value, g.updated_at AS at
        FROM segment_ratings g
        JOIN segments s ON s.id = g.segment_id AND s.kind = 'story'
        JOIN episodes e ON e.id = s.episode_id AND e.listener_id = :listener
        WHERE g.rating IN (1, -1)
          AND (CAST(:rated_before AS timestamptz) IS NULL OR g.updated_at < :rated_before)
    ),
    signal_events AS (
        SELECT DISTINCT ON (v.segment_id)
               v.segment_id,
               CASE v.kind WHEN 'complete' THEN 1 ELSE -1 END AS value,
               v.occurred_at AS at
        FROM app_listen_events v
        JOIN segments s ON s.id = v.segment_id AND s.kind = 'story'
        JOIN episodes e ON e.id = s.episode_id AND e.listener_id = :listener
        WHERE v.listener_id = :listener
          AND v.kind IN ('complete', 'skip')
          AND (CAST(:rated_before AS timestamptz) IS NULL OR v.received_at < :rated_before)
        ORDER BY v.segment_id, v.occurred_at DESC, v.id DESC
    ),
    signals AS (
        SELECT segment_id, value, at, 'thumb' AS source FROM signal_thumbs
        UNION ALL
        SELECT segment_id, value, at, 'app' AS source FROM signal_events ev
        WHERE NOT EXISTS (SELECT 1 FROM signal_thumbs t WHERE t.segment_id = ev.segment_id)
    )
"""
