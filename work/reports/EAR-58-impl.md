# EAR-58 implementation report

Status: DONE
Summary: Onboarding in three pages (topics, in your own words, subscribe) for an unstarted listener, built to
docs/specs/onboarding.md. Chosen topics seed the profile through the `/setup` path; finishing starts the listener
and shows the feed link once.

Files changed:
- migrations/versions/0025_listener_topics.py (new): adds `listener_topics` only
- src/earbrief/onboarding.py (new): topics offered, save, seed text, finish, app links
- src/earbrief/web/app.py (changed): four routes, redirects from /signin/confirm and /account, docstring
- src/earbrief/web/templates/onboarding_{topics,about,subscribe}.html (new)
- src/earbrief/web/static/earbrief.css (changed): small additions, `[hidden]` override for buttons
- templates admin, metrics, setup (changed): `tabindex`, `role="region"`, `aria-label` on `.table-wrap`
- scripts/render-pages.py (changed): renders the three onboarding pages
- tests/test_onboarding.py (new, 30 tests); tests/test_web_layout.py (changed): pages and table-wrap check
- README.md (changed): Onboarding note, test command

Done when: every item met by tests/test_onboarding.py (flow, seed text incl. real catalog, topics offered, failures,
redirects, feed link, access, escaping, migration up/down with rows), tests/test_web_layout.py (layout,
table-wrap) and render-pages (run once, below).

Old token after "Get a new feed link": rotate's grace applies, so the old link keeps working for 7
(`feed_tokens.GRACE`) days, then 404s. Tested.

render-pages run: onboarding_topics.html, onboarding_about.html, onboarding_subscribe.html (plus the existing pages)
in the scratchpad pages directory.

Tests: scripts/test.sh, last line `== all checks passed` (full run, 0 failed)
Migrations: 0025_listener_topics: adds one table; downgrade drops it (tested with rows)
Paid calls: none
Tests whose expected result changed:
- tests/test_web_layout_probes.py EXPECTED_STATUS: gains the three new pages the brief adds to render-pages
- tests/test_topics.py::test_migration_0021_...: drops `listener_topics` first, since its FK now blocks dropping
  `topics` (a real downgrade runs 0025 first); re-applies 0025 afterwards
Deviations from the brief: the spec's hint "old link stops working" is worded "keeps working for seven days, then
stops", because rotate has a grace. An OPML with no shows does not block; only a parse error is a 400.
Questions for the orchestrator: none

## Fix round 1
Moved the two route-held rules into src/earbrief/onboarding.py: `complete(conn, listener_id, text_raw, result, *, now)`
(store-or-apply per the /setup rule, then `finish`, returns the raw token) and `prechecked(conn, user_id, listener_id)`
(saved topics, else waitlist requests minus region topics). `POST /onboarding/about` and `GET /onboarding/topics` call them.
No behaviour change. Added two unit tests in tests/test_onboarding.py (None result: one setup row with no rules and
listener started; region requests never pre-checked). tests/test_onboarding_probes.py still passes.
Tests: scripts/test.sh, 1689 passed, 0 failed. Last line: `== all checks passed`
