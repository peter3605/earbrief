# EAR-B46 implementation report

Status: DONE
Summary: `/account/mix` ("Your mix") holds topics, own words with switches, OPML import and time
zone; the two old pages redirect. Adds `onboarding.import_shows` and `Rule.plain()`.

Files changed:
- src/earbrief/web/app.py (changed): mix page, redirects, POST /account/mix/shows, messages
- src/earbrief/onboarding.py, preferences.py (changed): import_shows, MAX_INTERESTS; Rule.plain
- web/templates/account_mix.html, web/static/mix.css (new); _account_nav.html, onboarding_subscribe.html (links)
- web/templates/account_topics.html, account_rules.html, _topic_fieldsets.html (deleted with git rm, so staged)
- scripts/render-pages.py (changed): mix variants; offline LLM client
- tests/test_your_mix.py (new), tests/durations.json, README.md (account pages, time zone)

Done when:
- page, 375px one column, targets, focus, dark, no sideways scroll: test_web_layout*.py; headless Chrome screenshots at 1280 light/dark and 375
- works without JavaScript: test_your_mix::test_forms_need_no_script
- old addresses: test_old_addresses_redirect_without_the_query; test_account_pages GETS
- POSTs, no session / origin / other listener: test_account_pages (ALL), test_same_origin, test_your_mix (upload_*, a_form_writes_only..., time_zone_needs_a_session, another_listeners_preference)
- import_shows cases: test_your_mix import_*, a_failed_import_*, the_cap_*, upload_*
- Rule.plain, plain wording, dates and zone, hostile text, EI-8 logs: test_rule_plain*, the_page_speaks_plainly, days_use_the_listeners_zone, typed_words_*_inert

Tests: scripts/test.sh in narrowed runs (13 files), 543 passed, 0 skipped, 0 failed; last line `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed (all because the brief merges the pages):
- test_account_pages: nav href /account/mix; dropped the two cross-links between old pages; redirects ?saved=1 -> ?done=topics, ?added=1 -> ?done=words, toggle -> /account/mix#words; "Turn off"/"Turn on" -> aria-checked true/false; pages read from /account/mix (topic check ignores the zone list); GETS/POSTS gain mix and mix/shows
- test_account_pages_probes: session-page loop uses /account/mix instead of the two old paths
- test_time_zones: GET /account/mix; ?zone=1 -> ?done=zone
- test_same_origin: shows route added (with a file); state() also compares profile interests
- test_web_layout, _probes: page names account_topics/rules -> account_mix, _empty, _error (400), _imported
- test_api: /account/mix added to the loop; test_onboarding_probes: "Change" link -> /account/mix
Deviations from the brief: none (a missing Origin stays allowed, per the brief's "## Changes"). Own wording: the file label "Your exported file" and the no-change message "Saved your words, but we couldn’t turn them into a change. ..."
Outside test.sh: `uv run ruff format` / `ruff check --fix` on edited files, and render-pages.py (loop DB) for screenshots.
Questions for the orchestrator: none. Look items (EAR-B46-look.md): words take the right column at 1280; 24px/20px under h1; zone sentence dropped;
shows-known reworded (tests in test_your_mix). Rerun after them, all `== all checks passed`; checked in screenshots.
Fix round 1: opml.parse raises OPMLError for unreadable encodings (mix, sign-up, /setup); tests in test_opml. 9 files, 239 passed, `== all checks passed`. A 3-file run with cold_start hung and was stopped; rerun in smaller groups passed.
Fix round 2: an import keeps `profile.seeded_at` (sets a NULL one) through `save_seed(keep_seeded_at=True)` (profile.py); /setup, sign-up and add-listener are unchanged. Three tests in test_your_mix; its snapshot()/stored() now include seeded_at and give_history sets an old date. 9 files in 4 runs (50, 59, 70, 50): 229 passed, 0 failed; last line `== all checks passed`. Reviewer's notes left alone.
