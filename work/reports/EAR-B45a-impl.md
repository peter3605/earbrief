# EAR-B45a implementation report

Status: DONE
Summary: `require_same_origin` now accepts `Origin: null` only with `Sec-Fetch-Site: same-origin` (decision 0032). Signed-in forms work in headless Chrome.

Files changed:
- src/earbrief/web/app.py (changed): that one function and its docstring, so it can be committed apart from EAR-B45's hunks
- tests/test_same_origin.py (new): the cases below
- tests/durations.json (changed): the new file's entry

Done when:
- Every session-authenticated POST accepts null + same-origin, and saves: test_same_origin.py over /account/time-zone, /account/topics, /account/rules, /account/rules/toggle, /account/feed-link, /account/delete, /feedback, /feedback/rules, /feedback/rate, /listen/{name}/rate. A test fails if a new non-/api POST is neither in that list nor in the named unguarded set. Topics, a rule switch and a rating are read back
- null with cross-site, same-site, none, empty, "Same-Origin" or no header: 403, nothing changed; same file
- Foreign Origin with same-origin: 403. No Origin: allowed. Token POSTs unchanged: same file
- Headless Chrome over CDP, `public_base_url` = http://localhost:8765 (the address browsed), scratch server on a rolled-back transaction, real mouse clicks, browser cookie. Server logged `origin=null sfs=same-origin -> 303` for POST /account/topics, /account/rules/toggle and /listen/{id}/rate (no-script rating from /account); each value read back after reload; the redirect page is 200. A rule was switched, not added, to avoid a model call
- scripts/test.sh on the five named files and test_shards.py, two runs:
  - test_same_origin.py, test_account_pages_probes.py, test_time_zones_probes.py: 40 passed, `== all checks passed`
  - test_account_pages.py, test_today_page.py, test_shards.py: 114 passed, `== all checks passed` (final run)

Tests: scripts/test.sh, 154 passed, 0 skipped, 0 failed; last line `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none. Notes: Safari before 16.4 sends no `Sec-Fetch-Site`, so forms stay refused there (stated in 0032). The onboarding POSTs and /signout do not call this guard (unchanged, out of scope).
Fix round 2: README now states the `Origin: null` exception (0032) and names tests/test_same_origin.py; with tests/test_web_layout.py, 162 passed, `== all checks passed`.
