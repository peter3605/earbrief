# EAR-50b test report

Status: PASS
Suite: scripts/test.sh, 1272 passed, 0 skipped, 0 failed (27 deselected as usual; ruff, format, alembic, email Worker 15/15 all pass)

Done when:
- 3-day-old feed item plus today's newsletter: candidate for the primary, not listener 2: proven by test_a_newsletter_does_not_keep_an_old_story_in_another_listeners_window (asserts guest `== []`; without the window check the guest would get the story at its stored NOON recency)
- Follow-up heard yesterday, newsletter-only new member: proven by test_a_newsletter_only_update_does_not_bring_back_a_follow_up_they_heard (guest: last_seen_at = yesterday's feed time, excluded `recently_aired`; primary: last_seen_at NOON, no exclusion, an update). Would fail with the stored all-member last_seen_at
- Listener 2's embedding is the visible representative's: proven by test_another_listener_gets_the_visible_representatives_embedding (feed vector moved to a different axis; guest == feed item vector via load_candidates and load_stories; primary == stored; the two differ)
- Primary's candidates unchanged with email items: test_the_primarys_candidates_equal_the_stored_columns is unchanged and passes. It does not compare last_seen_at or embedding, so I added test_the_primarys_recency_and_vector_equal_the_stored_columns
- Existing tests pass with no expected value changed: the diff to tests/test_private_items.py is additions only (one import, NOON import, docstring bullet, new tests); scripts/test.sh passes

Tests added:
- tests/test_private_items.py, test_the_primarys_recency_and_vector_equal_the_stored_columns: on a pool with email items, the primary's last_seen_at and embedding equal the stored columns for every story; a guest keeps the stored values for a story with nothing hidden, loses the newsletter-only story and the out-of-window one
- tests/test_private_items.py, test_a_story_whose_visible_recency_is_the_window_start_stays_in (2 cases): visible last_seen_at exactly at the window start is kept (spec: "before the window's start"), 1 microsecond earlier is dropped
- tests/test_private_items.py, test_another_listeners_candidates_only_drop_out_and_never_get_newer: EI-1 over a mixed 7-story pool: the guest's stories are a strict subset of the primary's, each guest last_seen_at <= the primary's and >= the window start; loading twice gives equal results (EI-6)

Failures: none

Beyond the brief: none found. Checked that the stored last_seen_at (cluster._refresh) uses the same COALESCE(published_at, fetched_at) as _VISIBLE_MEMBERS, so "stored is never lower" holds; the stored embedding is the canonical item's, matching "the representative item's vector".
Notes: I ran the four new tests once with `uv run pytest` before the full scripts/test.sh run; the final numbers above are from scripts/test.sh. One ruff-format fix to my own test before the final run. Suite takes about 5 minutes.
