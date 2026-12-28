# EAR-B56 test report

Status: PASS
Suite: narrowed `scripts/test.sh` runs (rule 14), 752 passed, 0 skipped, 0 failed; last line of the final run and of every completed run: `== all checks passed`.
The full suite was not run; CI on the pushed commit stands in for it. iOS: `scripts/ios-test.sh`, last line `== ios checks passed`.

Files run: delivery_words, your_mix (+probes), account_pages, api, api_listener, api_onboarding (+probes), time_zones (+probes),
remaining_pages (+probes), public_site, public_site_claims, shards, jobs, delivery_tick (+probes, probes_more), onboarding (+probes).

Done when (tests in tests/test_delivery_words.py unless named):
- Flag off, all listed places, three zones: proven by test_sign_up_and_the_subscribe_page, test_today_and_your_mix, test_the_api, plus the added "later" and refused-form tests (default zone)
- "5am New York time" tied to the constant, no date dependence: proven by test_new_york_time_comes_from_the_constant_and_no_date_goes_in, test_the_words_are_the_same_while_uk_and_us_clocks_are_out_of_step
- Flag on: proven by the same page and API tests with on=True. The first-episode sentence reads "usually by 6am in your time zone", as the spec has it; the brief says "usually ready by 6am"
- No time written elsewhere: proven by test_only_delivery_words_writes_a_delivery_time (exact-text, counted allow list) and the planted-string tests
- One DeliveryConfig; unset, `0`, nonsense off: proven by test_the_web_config_reads_the_flag_as_the_worker_does
- No outgoing email mentions a time: proven by the search test and the added test on mail really sent
- Select label, hint, no JavaScript: proven by test_the_select_keeps_its_label_and_is_described_by_the_hint and test_time_zones.py; it is still a native select and the hint is server-rendered. Keyboard use was not driven in a browser
- Schedule unchanged: the diff to delivery.py is one constant that only delivery_words reads; jobs.py changes only messages; delivery_tick tests pass
- Old sentences re-pinned: read each changed assertion, none weaker. README updated: read, not tested
- iOS unit tests: passed

Tests added (tests/test_delivery_words.py):
- Today and the API in state "later" after a failed job, both flags; the other listener's state is unaffected (EI-4)
- Your mix re-rendered after a refused zone or topics form keeps the hint, both flags
- The sign-in and invite emails actually sent, both flags
- The search reads f-strings and skips comments and docstrings

Failures: none

Beyond the brief (all minor):
- The home page's "tomorrow's episode learns from it" and how-it-works' "each morning" stay on the allow list. Neither is in the spec's "Left as they are" list, so the orchestrator may want to add them.
- onboarding_subscribe.html line 26 has a stale Jinja comment ("no morning to promise"); not visible to anyone.
Notes:
- My first run of jobs + your_mix + account_pages passed the 600 s limit and was moved to the background. It was still progressing, so I stopped it (rule 13) and reran the files in smaller foreground runs, starting with FRESH_DB=1. All passed; jobs alone took 132 s. Cause of the slow run not found.
- The delivery_words entry in durations.json (4.1 s) predates my added tests; I did not re-measure it.
