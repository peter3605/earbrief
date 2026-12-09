# EAR-50b implementation report

Status: DONE
Summary: For a story with a member hidden from the listener, `last_seen_at` is now the latest visible
member's `seen_at` and `embedding` is the representative item's vector. `load_candidates` drops such a
story when its visible `last_seen_at` is before the window start; `load_stories` applies no window.

Files changed:
- src/earbrief/script.py (changed): `_VISIBLE_MEMBERS` selects the item embedding; `_as_listener_sees` takes `window_start` and recomputes `last_seen_at` and `embedding` for hidden-member stories only
- tests/test_private_items.py (changed): three new tests, docstring entry
- README.md (changed): one sentence in the forwarded-items bullet

Done when:
- 3-day-old feed item plus newsletter today: primary yes, listener 2 no: test_a_newsletter_does_not_keep_an_old_story_in_another_listeners_window
- Follow-up heard yesterday, newsletter-only new reporting: test_a_newsletter_only_update_does_not_bring_back_a_follow_up_they_heard (guest: old last_seen_at, `recently_aired`; primary: update, no exclusion)
- Visible representative's embedding: test_another_listener_gets_the_visible_representatives_embedding
- Primary unchanged: test_the_primarys_candidates_equal_the_stored_columns passes unchanged
- Existing tests pass, no expected value changed: scripts/test.sh

Tests: scripts/test.sh, 1268 passed, 0 skipped, 0 failed (27 deselected as usual)
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none
