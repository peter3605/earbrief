# EAR-B44 implementation report
Status: DONE
Summary: Two-step sign-up is built and the narrowed suite passes. Both earlier questions are closed (brief, "Changes").
Files changed (src/earbrief/ unless shown):
- web/app.py: one POST does step 1; /onboarding/about only redirects. web/templates/: topics rewritten, subscribe, _feed_link; onboarding_about.html deleted
- web/static/earbrief.css, onboarding.py (topic_cards, lock_listener), topics.py (about/section), jobs.py (messages); config/topics.yaml, README.md, scripts/render-pages.py
- tests/: test_onboarding, test_onboarding_probes, test_jobs_more, test_time_zones, test_time_zones_probes, test_topics, test_web_layout, test_web_layout_probes
Done when (tests in test_onboarding.py unless shown):
- Picture, 375px, dark/light: headless Chrome screenshots. Preview script: probe injected into rendered pages clicked boxes (none, pre-checked); count and blocks followed; 375px iframe scroll=375. 44px/focus/reduced motion: test_web_layout*.py
- No script: test_without_a_script_nothing_dead_or_empty_shows. One POST: test_one_post_does_the_whole_of_step_one
- Refusals: test_a_refusal_keeps_the_input_and_writes_nothing, test_more_than_five_submits... Double submit: test_a_double_submit_* (2)
- About redirects: test_the_about_address_redirects... Step 2: test_jobs*.py, test_every_response_that_shows_a_token..., test_a_later_visit..., test_with_the_feed_off...
- API tests unchanged: test_api*.py. Cards: test_cards_show..., test_topics.py::test_a_rule_breaking_topic_fails_the_loader (4 new cases)
- Banned words: test_no_sign_up_page_or_message_says_feed_rss_or_rule, no exception (tech card text reworded)
Tests: scripts/test.sh in batches: 51 (onboarding), 149 (jobs, time zones, topics), 243 (account, layout, listener report, deletion, site claims), 205 (api) passed, 0 failed; last run (onboarding, topics) 104 passed, last line `== all checks passed`
Migrations: none. Paid calls: none.
Tests whose expected result changed (old -> new):
- finish_flow: POST topics 303 + POST about -> one POST topics 200. End to end: "Step 1 of 3"/"Step 3 of 3" -> "of 2"; "This link is yours alone" -> "Anyone who has it can hear your episodes"; OPML upload and dont_want dropped
- model prompt: seed_text(.., "tactics","gossip") -> (.., "tactics",""). beta/local: 303 -> 200. prechecked-on-return: saves via save_topics
- rate limit: five bad-OPML posts -> five tries via accounts.allow; kept boxes/zone and nothing written also asserted
- no-store: GET about -> a 400 refusal of step 1. feed off: "Feeds are switched off right now" -> "Podcast links are switched off right now; yours will appear on your account page."
- escaping: bad-OPML re-render -> refused step 1; hostile OPML title via submit_about then GET subscribe. Probes label "Your private feed link" -> "Your private link"; plain-card description escaping added
- OPML show statements and OPML parse prompt: web POST -> onboarding.submit_about (web takes no OPML)
- test_a_bad_opml_is_a_400_with_the_text_kept...: removed; test_api_onboarding.py::test_a_bad_opml_is_422... is the equal (brief)
- jobs_more: "in your feed" -> "in your podcast app" (2); about page disables Continue -> step 1 disables its button
- time zones: about page/POST about -> step 1; renamed test_step_one_has... Layout tests: page "onboarding_about" and old names -> six new renders
Deviations from the brief: none. docs/specs/first-episode-jobs.md was edited by the orchestrator, not by me.
Questions for the orchestrator: none. Closed: tech `about` is now "The largest tech companies and what they make."; the spec edits are done.
## Fix round 1
Status: DONE. All nine items of `EAR-B44-look.md` and all four "should fix" items of the review.
- Look 1-7 (`earbrief.css`, both onboarding templates): step 2's `h1` size; drawn tick boxes (system box under forced colours and without `:has`); card min-height only side by side; preview blocks capped at 6rem; zone label full width; legend and Done gaps.
- Look 8: step 2 shows the place ("New York"). Look 9: curly apostrophe in `jobs.MESSAGES["queued"]`.
- Review: a refused zone re-selects Eastern (`app.py`); links off, a later visit has no "shown once" or new-link button (`links_on`; with no job it says only "You’re set up." and the switched-off line); an unreadable `sections.yaml` is a one-line `TopicsError` (`topics.py`); `_topic_fieldsets.html` comment. README: one sentence on links off.
Tests added: test_onboarding.py (feed off later visit, place name, apostrophe), test_topics.py (unreadable sections, 3 cases), test_web_layout.py (heading, tick boxes, spacing and sizes; these check CSS rules, not pixels).
Tests whose expected result changed (old -> new): refusal with Mars/Olympus: zone unchecked -> America/New_York selected; probes: "Time zone: <strong>Europe/London</strong>" -> "London".
Looked at: headless Chrome, 1280 and a 375 frame, light and dark: step 1 (one and two picked), step 2 (link, shown before, off), /account/topics (unchanged, native boxes); focus ring on a ticked and unticked card (dark). Forced colours not seen, only the CSS rule. The render's catalog is the small demo one. Server stopped.
Tests: one batch at a time, 130 (onboarding, topics), 114 (layout, time zones), 36 (jobs), 24 (jobs_more), 196 (account, listener report, site claims, shards), 205 (api) passed, 0 failed; each ended `== all checks passed`.
Migrations: none. Paid calls: none. Deviations: none. Questions: none.
- Item 4, second half: no height is reserved under one or two blocks (`is-short`, set by the page script; 3+ share 16rem and many grow it, as before). Chrome, 375 and 1280, dark, 1/2/3/6 topics: no empty space in the stack. web_layout + onboarding: 114 passed, 0 failed, `== all checks passed`.
