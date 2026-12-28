# EAR-B46 test report

Status: PASS (round 3, at the end). Round 1 was FAIL; its findings are condensed below.
Suite: scripts/test.sh, narrowed runs over 13 files: 587 passed, 0 skipped, 3 failed. Last line of the final run that
holds the failures: `3 failed, 130 passed` (stopped at the pytest step). The other runs, and the last one
(tests/test_shards.py), ended `== all checks passed`. The full suite was not run (rule 14).

Done when (last item, the narrowed suite passes: NO, the 3 failures below):
- Page, 375px, targets, focus, dark: test_web_layout*.py (structure, contrast, target sizes, focus ring, CSS budget),
  and by eye: I rendered the page and looked at it in dark at 1280 and 375. Light and the focus ring not seen by eye.
- Works without JavaScript: test_forms_need_no_script; test_the_switch_works_as_rendered (new) posts the rendered form
- Old addresses redirect: test_old_addresses_redirect_without_the_query; test_account_pages GETS (no session, unstarted)
- Every POST, no session / wrong origin / other listener: test_no_session_is_404, test_the_time_zone_needs_a_session,
  test_same_origin, test_a_form_writes_only_to_the_session_listener, test_upload_touches_only_the_session_listener,
  test_another_listeners_preference_is_404
- import_shows: NOT MET for "bad file" (see Failures). The other cases: test_import_adds_shows_and_leaves_everything_else,
  test_a_repeated_import_makes_no_model_call, test_a_failed_import_stores_nothing, test_the_cap_keeps_the_oldest,
  test_upload_is_limited
- Rule.plain: test_rule_plain (every action and scope kind)
- Plain wording, no ISO date, listener's zone: test_the_page_speaks_plainly; new: every message and error state, zone days
- Hostile text inert, aria-labels included: test_typed_words_notes_and_entities_are_inert
- Nothing typed or titled in a log: the import tests; test_the_routes_log_no_typed_words_or_titles (new)

Tests added:
- tests/test_your_mix_probes.py: unreadable encodings; upload over the cap through the route; wording of all messages and
  errors; the switch as rendered; what an error keeps; import limit apart from the words limit; zone days; route logs.
  Its time is in tests/durations.json

Failures (round 1):
- test_an_export_in_an_unreadable_encoding_is_a_bad_file [no-such-encoding, shift_jis, gbk]: expected 400 "That file
  isn't a podcast list we can read", got a 500: opml.parse let LookupError and ValueError through.
Beyond the brief: /setup and sign-up share opml.parse, so had the same gap by reading (low).
Notes: "Too long: keep it under N characters" shows a number, as before; I read "no number" as rule amounts.
  Outside test.sh I ran render-pages.py (loop DB, rolled back), headless Chrome and a small `opml.parse` script.

## Round 2

Status: PASS
Suite: scripts/test.sh, narrowed, 9 files in 3 runs: 223 passed, 0 skipped, 0 failed; each ended `== all checks passed`.
The other files from round 1 were not rerun: the fix touches only opml.py and test_opml.py. Full suite not run (rule 14).
- Fixed: `parse` turns LookupError and ValueError into OPMLError. My 3 failing tests pass unchanged, and so does
  test_opml's new /setup case. "Bad file" is now proven, so every "Done when" item is met.
- Files: test_your_mix_probes, test_opml, test_your_mix; test_onboarding, _probes, test_api_onboarding;
  test_api_onboarding_probes, test_same_origin, test_cold_start.
- Beyond the brief: none. Note: the implementer saw a 3-file run with test_cold_start hang; mine took 6.6 s. Cause unknown.

## Round 3

Status: PASS
Suite: scripts/test.sh, narrowed, 12 files in 4 runs: 340 passed, 0 skipped, 0 failed; each ended `== all checks passed`.
Full suite not run (rule 14); the web layout, account page, API and time-zone files were not rerun since round 1.
- Import keeps `seeded_at`: test_an_import_keeps_the_setup_date; test_an_import_does_not_restart_exploration (new: two
  uploads through the route, same number of exploration slots). A NULL date is set: test_an_import_sets_a_missing_setup_date.
- Without the fix (a scratch pytest plugin forced `keep_seeded_at=False`; no source edited) 3 tests fail: those first two
  and test_import_adds_shows_and_leaves_everything_else. The NULL test passes either way, since the old code always set it.
- Others still set the date: /setup, test_answering_setup_again_moves_the_date (new); sign-up,
  test_finishing_sign_up_sets_the_date (new, through `onboarding.complete`); add-listener, test_multi_listener's
  test_add_listener_seeds_their_own_profile_and_rules_from_an_interests_file. Forcing `True` everywhere fails the two new
  ones and test_setting_up_again_still_moves_the_setup_date.
- Beyond the brief: none. Note: one chained call of mine passed the shell's foreground limit and finished in the background.
  Two of my new tests failed in it through their own setup; I fixed those and reran each step alone in the foreground.
