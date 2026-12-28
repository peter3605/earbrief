# EAR-B45a test report

Status: PASS
Suite: scripts/test.sh test_same_origin.py test_account_pages_probes.py test_time_zones_probes.py: 44 passed, 0 skipped, 0 failed; last line `== all checks passed`. test_shards.py (with the web_layout files): 122 passed, `== all checks passed`. test_account_pages.py and test_today_page.py: 101 passed, 1 failed in a run with test_same_origin.py; the failure is EAR-B45's focus ring (see its report), not this change.

Done when:
- Every session POST accepts null + same-origin, and saves: proven by test_every_session_post_accepts_our_own_forms_null_origin, test_the_list_names_every_post_route_that_has_the_check, and my test_each_rating_route_saves_by_itself_with_a_null_origin
- null with cross-site, same-site, none, empty or no header is 403 with no change: test_every_other_null_or_foreign_post_is_403_and_changes_nothing (all ten routes, state compared)
- Foreign Origin with same-origin is 403: same test
- No Origin allowed: test_no_origin_or_our_own_is_accepted_as_before. Token POSTs: test_a_token_post_is_still_not_held_to_the_check
- Headless Chrome: seen by me with my own driver (CDP mouse clicks, session cookie, PUBLIC_BASE_URL http://localhost:8765, rolled-back transaction). All sent `Origin: null`, `Sec-Fetch-Site: same-origin` and got 303, with the row read back: topics, a rule switch, the no-script rating from /account (landed on /listen/{id}#chapter-N). Also a no-referrer form on localhost:8766 (same site, other origin, session cookie sent): `null` + `same-site`, 403, topics unchanged
- Files run and durations entry present: as above

Tests added:
- tests/test_same_origin.py: each rating route on its own, 1 and -1. The existing walk posts the same rating through /feedback/rate first, so its /listen read-back would have passed even if /listen saved nothing

Failures: none

Beyond the brief: none
Notes: the change is confined to `require_same_origin`. The existing null tests in the two probe files are unedited in substance (the only edits to test_account_pages_probes.py are EAR-B45's settings-page lines).
