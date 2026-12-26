# EAR-B44 test report

Status: PASS
Suite: narrowed `scripts/test.sh` (the brief's list plus test_shards), 7 separate runs: 677 passed, 0 skipped, 0 failed; last line of each `== all checks passed`. Full suite not run (rule 14: CI on the pushed commit).

Done when (tests in test_onboarding.py; P = test_onboarding_probes.py):
- Step 1 matches spec and picture: P test_every_real_topic_has_a_card..., test_the_ready_time_line...; own Chrome screenshots at 1280 and 375, compared with Topics.png
- Preview fills, empties, starts right: my own headless Chrome probe (load / click / untick all, nothing and one topic pre-checked, 1280 and a 375 frame). No automated test runs the script (Playwright is not a dependency); P test_the_preview_has_a_hidden_block_per_offered_topic... pins the markup
- Without script: test_without_a_script_nothing_dead_or_empty_shows, finish_flow (plain POST); screenshot of step 1 with scripts stripped
- One POST does it all: test_one_post_does_the_whole_of_step_one, P test_a_model_failure_with_jobs_on...
- Refusals: test_a_refusal_keeps_the_input_and_writes_nothing (3), test_more_than_five_submits..., P test_refusals_come_in_the_specified_order...
- Double submit: test_a_double_submit_of_step_one..., ..._past_the_started_check... (the race is simulated by patching is_started, not two connections)
- /onboarding/about: test_the_about_address_redirects..., test_redirects_between..., ROUTES 404 tests
- Step 2 states, progress, no-store: test_every_response_that_shows_a_token..., test_a_later_visit..., test_with_the_feed_off..., test_jobs*.py, P test_step_two_has_whole_row_app_links...
- API tests unchanged: 205 passed, no test_api* file differs from HEAD
- Catalog fields: P test_every_real_topic..., test_topics.py loader cases (4), P test_one_topic_without_its_display_fields..., test_cards_show...
- Banned words: test_no_sign_up_page_or_message_says..., P test_every_real_topic... (whole real catalog)
- Layout: pages are in test_web_layout*.py lists; focus and reduced motion by its CSS tests. Chrome: no control under 44px, app rows 66px, scroll width = 375 on all six renders, dark and light looked at
- Narrowed suite: above

Tests added:
- tests/test_onboarding_probes.py: 8 cases (7 tests): refusal order and no try spent; real-catalog cards; per-topic fallback; preview blocks; ready-time line and poller with jobs on/off; step 2 rows, zone, Done; model failure with jobs on

Failures: none

Beyond the brief:
- Low: with links switched off, a later `GET /onboarding/subscribe` says the link "was shown once" and offers "Get a new link", though none was shown. By reading; the same branch existed before this story.
- Low: a bad `about`/`section` fails the whole catalog load, so `run.py` (load_best_effort) would also run that morning without a catalog, and `sources sync` would refuse the file. The spec asks the loader to validate, and the real-catalog tests catch it before merge.
Notes:
- Discarded runs: the jobs batch passed 180 s, was moved to the background by the tool, and my next batches overlapped it on the shared database (deadlocks, "busy" locks: 11 failed + 1 error, and 7 failed + 8 errors). Every batch was then repeated alone and passed; the counts above are only those.
- test_jobs.py and test_jobs_more.py need splitting to finish in the foreground (about 180 s each).
- A mistyped render command left a `--help/` folder in the repo root; I removed it. No other non-test file changed.

## Fix round 1

Status: PASS
Suite: narrowed `scripts/test.sh`, one batch at a time, 0 skipped, 0 failed; every batch ended `== all checks passed`: onboarding + its probes + topics 130 (before my 6 new cases), probes + web_layout + its probes 108 (with them), topics + time zones 96, jobs 36, jobs_more 24, account_pages + site claims + API onboarding 126. Some files are in two batches. Full suite not run (rule 14).

Look items (own render; measured in headless Chrome at 1280 and a 375 frame, all six pages; scroll width = window width on each):
- 1 h1: 48px / 36px on both steps. 2 tick boxes: 24px ring when off, dark disc and drawn tick when on. 3 at 375 the name-to-text gap is 8px on every card
- 4 blocks: 1 topic 96px, 2 topics 96 each, 3 and 4 share 256px; no empty space in the stack. 5 zone label spans the column (one line at 1280; two at 375, where it needs them). 6 legend to cards 11px
- 7 Copy to Done 16px, Done to the line 16px. 8 "New York": test_step_two_names_the_place_of_the_zone. 9 test_job_messages_use_the_curly_apostrophe
- The CSS tests in test_web_layout.py pin rules, not pixels; the pixels above are from my one-off probe.
Review items:
- Refused zone: test_a_refusal_keeps_the_input..., and my resend test. Links off, later visit: test_with_the_feed_off_a_later_visit_offers_no_link (jobs on and off)
- Unreadable sections.yaml: test_an_unreadable_sections_file_is_a_one_line_refusal, and mine with malformed documents. Template comment: read, correct

Tests added: tests/test_onboarding_probes.py, 6 cases (2 tests): a page refused for its zone selects only Eastern and can be sent again; a malformed sections file is a one-line TopicsError, step 1 shows plain cards and sign-up finishes.
Failures: none
Beyond the brief: none
Notes: forced colours not seen in a browser, only the CSS rule and its test. The render uses the four-topic demo catalog, so long lists were not photographed. My first run of the new probes stopped at ruff on one long line of mine; fixed and rerun.
