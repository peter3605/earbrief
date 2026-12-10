# EAR-B26a test report

Status: PASS
Suite: scripts/test.sh (full, no arguments), 2158 passed, 0 skipped, 0 failed (27 deselected by the script; email Worker: skipped 0). Final line: `== all checks passed`

Done when:
- verify_identity_token accepts and rejects (aud, iss, expiry past the leeway, other key, alg none/HS256, unknown kid after a refetch, nonce missing or wrong, sub missing), bool/string flags, relay domain: proven by test_apple.py (test_a_token_with_a_bad_claim_is_rejected, _different_key_, test_alg_none_and_hs256_..., test_an_unknown_kid_is_rejected_after_a_refetch, test_flags_are_read_as_bool_or_string)
- AppleKeys fetches once, caches, refetches only after 60 s, fetch error: proven by test_keys_are_fetched_once_and_reused, test_an_unknown_kid_refetches_only_when..., test_a_fetch_error_or_bad_document... (fetch call counts, injected clock)
- apple_signin's three steps (linked sub, verified email, invite activation with a listener, relay, unverified, waitlisted or unknown with nothing written, a different sub): proven by test_api.py service tests; probes add a sub held by a waitlisted user, and a linked but waitlisted sub
- link_apple: proven by test_link_apple_links_is_idempotent_and_refuses_a_second_or_taken_sub
- Routes: every error code; the 401 cases (no header, malformed, unknown, expired, web token, cookie); 404 with sign-in off; 404 for the Apple routes when unset: proven by test_every_protected_route_is_401..., test_with_signin_off_the_whole_api_is_404, test_with_no_bundle_id_..., and the per-route tests
- An api token as the web cookie gives 404; web tests unchanged: proven by test_an_api_token_sent_as_the_web_cookie_is_no_session. No existing test file was modified.
- Used or expired link gives 401 invalid_link; an invite link activates: proven by test_a_used_expired_or_unknown_link_is_401_invalid_link, test_a_valid_invite_link_activates_the_user
- DELETE /me removes every listener row, the token dies, 409 busy, 403 admin: proven by test_deleting_the_account..., test_a_held_build_lock_is_409_busy..., test_the_admin_cannot_delete...; and, new, test_api_deletion_empties_every_keyed_table_and_keeps_the_other_listener (the EAR-60b every-table check run through the API)
- EI-4, second listener's me: proven by test_each_token_reads_only_its_own_me, plus the new deletion isolation probe
- EI-8, no tokens or emails in logs: proven by test_no_log_line_holds_... (marker values)
- Schema: API paths only, equals the committed copy, /openapi.json and /docs 404: proven by the three schema tests
- Migration 0030 over rows, down then up: proven by test_migration_0030_upgrades_and_downgrades_over_rows
- README: "### The JSON API (EAR-B26)" at README.md:1154, APPLE_BUNDLE_ID at :1152; not in box compose. Checked by reading.
- scripts/test.sh passes: proven by the full run, 23 min, final line `== all checks passed`

Tests added:
- tests/test_api_probes.py (7): API deletion empties every keyed table, and the other user's deletion leaves ours untouched; the deleted user's web cookie dies; the primary listener's user gets 403 admin; a deleted user's Apple sub is freed and another user can link it; a sub held by a waitlisted user is not taken over through a matching email; a linked waitlisted sub is NotInvited; an expired, subless or wrong-issuer token at the route gives 401 invalid_token; a link requested over the API, confirmed on the web page, gives a web session that is not a bearer token.

Failures: none seen.

Beyond the brief:
- Low: an active user with no listener gets 403 `admin` from DELETE /api/v1/me. delete_account raises CannotDelete("admin") for listener_id NULL, so the code is not useful to the app.
- Low: apple_signin step 2 can race on the users.apple_sub UNIQUE constraint under concurrent first sign-ins. That would be a 500, not a wrong account.
Notes: the first full run (task byihqb7q2) was killed at 46% when I reported early. The rerun (task bprx3dzup) passed in 23 min. The targeted run of the three API test files: 103 passed.

## Round 2 (after fix round 1)

Status: PASS
Suite: targeted `scripts/test.sh tests/test_api.py tests/test_api_probes.py tests/test_apple.py tests/test_accounts.py tests/test_accounts_probes.py`: 178 passed, 0 skipped, 0 failed, final line `== all checks passed`. Full `scripts/test.sh` (no arguments, task bj47g0z35): 2162 passed, 0 skipped, 0 failed (27 deselected by the script; email Worker 15 passed, 0 skipped), 23 min, final line `== all checks passed`. An earlier full run (bnfhacpj4) was cut off at handback.

Checked:
- 401 to 404 test changes: `assert_not_found` asserts status 404, body `{"error": "not_found"}` and no `www-authenticate`, as strict as the old 401 helper. The protected-route test still covers no header, bare token, Basic, empty Bearer, extra parts, unknown, oversize, a web token, a cookie (web and api) with no bearer, and an expired token, on all four bearer routes. 401 `invalid_token` / `invalid_link` tests are unchanged. Matches the brief's Changes; nothing else weakened.
- Missing, bad or wrong-kind bearer: 404 with no WWW-Authenticate, proven by test_every_protected_route_is_404_without_a_good_bearer and test_a_token_of_a_user_who_is_not_active_is_404. Bad bearer with a bad identity token on /me/apple gets 404 (auth first).
- Shared limits: both routes call `request_signin_link` in web/app.py. Now proven by tests (below).

Tests added (tests/test_api_probes.py):
- test_the_per_address_limit_is_shared_by_the_web_and_the_api: 5 requests alternating web/API, then 429 on both, 5 mails.
- test_the_per_client_limit_is_shared_by_the_web_and_the_api: SIGNIN_IP_LIMIT requests alternating, then 429 on both.
- test_the_web_and_the_api_send_the_same_sign_in_email: same recipient, subject and body apart from the token.
- test_the_schema_declares_no_401_for_a_bad_bearer: GET/DELETE /me and DELETE /session list 404 and no 401.

Failures: none seen in the targeted run.
Beyond the brief: none new.
Notes: none
