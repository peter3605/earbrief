# EAR-B26c test report

Status: PASS
Suite: scripts/test.sh, 2253 passed, 0 skipped, 0 failed (27 deselected by the script; Worker 15/15). Last line: `== all checks passed`

Done when:
- Web onboarding tests unchanged, app.py lacks `_interpret_setup` and the about sequence: tests/test_onboarding.py and test_jobs.py are not in the diff and pass; grep finds no `_interpret_setup` in app.py, and the about route calls `onboarding.submit_about`
- submit_about errors write nothing; model failure finishes: test_submit_about_raises_each_error_and_writes_nothing (time-zone, opml x2, no-topics; checks for no zone, setup row, job or token), test_submit_about_with_no_model_still_finishes_with_the_text_and_no_rules (no client, raises)
- About route, every code: test_api_onboarding.py happy path (feed URL serves, started, zone saved), jobs on/off, already_started, topics_needed, bad zone with `rate_events` = 0, bad OPML with no model call, sixth submit 429 with `llm.calls == 0` after five OPML failures, over-long fields (characters and UTF-8 bytes), feed off gives null, no-store. Added: ten bad zones still leave five tries
- Two concurrent submits give one setup row and one job: the implementer's test only patches `is_started` and runs the two submits one after the other. That proves `complete`'s already-started branch but not serialization, because it would still pass with no lock. Added test_two_real_concurrent_submits_are_serialized_and_write_one_setup_and_one_job: two connections and a thread. It asserts the second submit is still blocked until the first commits, then one setup row, one job and two distinct tokens. It fails if the listener row lock is removed.
- First-episode, own listener only (EI-4): test_first_episode_answers_the_state_and_message_for_the_bearers_own_listener (Ada running, Bea published, each sees only their own), plus 404 tests for a bad or absent credential and for no listener
- JSON true rating gives 422: the implementer's test hits a segment that does not exist (still 422 from the body, so it is valid). Added a test against a real segment: true, false, 1.0, -1.0, "1", "-1", 0, [1], {} all give 422, nothing is stored, and 1 still gives 200
- EI-8 markers: test_no_token_typed_text_or_opml_is_logged covers the bearer, the feed token, typed text and the OPML marker, on the bad-OPML and model-failure paths. Added the same check on a working parse (the model ran)
- Schema holds B26a/b/c paths and equals the committed file: test_the_schema_holds_every_b26a_b_and_c_path, test_the_committed_schema_equals_the_served_one. The two changed path-set tests only add `B26C_PATHS` to an exact-equality check; nothing was weakened
- README updated: JSON API section (no "not yet"), routes table, Onboarding bullet names `submit_about`
- scripts/test.sh passes: yes

Tests added:
- tests/test_api_onboarding_probes.py: a real two-connection race on `submit_about` (cleans up its committed rows); strict ratings on a real segment; bad zones use no tries; EI-8 on a working parse

Failures: none

Beyond the brief:
- Low: in a race, the second submit's `set_time_zone` runs before `complete`, so its zone overwrites the first's. Per spec order and the same as the old web flow.
- Low: the losing racer still makes one model call before it finds the listener started (it is inside the rate limit).
- Note: `set_time_zone`'s UPDATE takes the listener row lock before `complete`'s `FOR UPDATE`. Either one serializes the race; the new test fails only if both are gone.

Notes: the full run took about 25 minutes (pytest 1480 s) and was moved to the background; nothing was flaky.
