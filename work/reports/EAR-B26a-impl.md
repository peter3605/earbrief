# EAR-B26a implementation report

Status: DONE
Summary: JSON API part 1 under /api/v1: Sign in with Apple (apple.py), magic link, bearer api sessions,
me, account deletion, and a served and committed OpenAPI schema. Migration 0030 adds users.apple_sub.

Files changed:
- src/earbrief/apple.py (new): key cache, identity token verification
- migrations/versions/0030_apple_sub.py (new): users.apple_sub text UNIQUE
- src/earbrief/accounts.py (changed): resolve_session kind, apple_signin, link_apple, NotInvited, AppleConflict, account_summary
- src/earbrief/account.py (changed): deletion clears apple_sub
- src/earbrief/web/api.py (new): router, api_user, 7 routes, openapi.json, --write-schema
- src/earbrief/web/app.py (changed): apple_bundle_id setting, kind="web", docs URLs off, api.install, shared signin_mail_body
- docs/api/openapi.json (new): generated copy
- README.md (changed): "The JSON API (EAR-B26)" and APPLE_BUNDLE_ID row
- tests/test_apple.py, tests/test_api.py (new): 32 and 64 tests

Done when:
- verify_identity_token rejections and flag parsing: tests/test_apple.py
- AppleKeys fetch/cache/refetch/error: tests/test_apple.py (fetch call counts)
- apple_signin, link_apple: tests/test_api.py (service tests)
- routes, 401 cases, 404 switches, api token as cookie, links, deletion, EI-4, EI-8 logs, schema, migration: tests/test_api.py
- README: updated

Tests: scripts/test.sh, full run, 0 failed, 0 skipped. Final line: `== all checks passed`
Migrations: 0030: adds users.apple_sub; downgrade drops it, tested over rows
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: apple_sub cleared on deletion (row is kept as deleted); lapsed invites do not count for Apple sign-in; bad bearer on /me/apple is 401 unauthorized. All accepted by the coordinator.
Questions for the orchestrator: none

## Fix round 1

Status: DONE
Full scripts/test.sh, no arguments: final line `== all checks passed` (exit 0).

Changes:
- `api_user` (src/earbrief/web/api.py): a missing, malformed, expired or wrong-kind bearer, or an inactive user, is 404 `{"error": "not_found"}` with no `WWW-Authenticate`. 401 stays for `invalid_token` and `invalid_link`. The `_responses(...)` declarations were updated, and `docs/api/openapi.json` regenerated.
- New `request_signin_link(conn, config, raw_email, client_host, now, background) -> bool` in src/earbrief/web/app.py. It holds the limits, the lookup and the send, and returns False when over a limit. The web `/signin` POST calls it, then keeps its 400 for an invalid address. `signin_link` in api.py calls it too. api.py no longer imports `_send_link`.
- `create_session` and `create_apple_session` return `SessionOut` models, not JSON dicts.
- README API section and table updated.

Tests whose expectation changed (401 to 404, `not_found`, no `WWW-Authenticate`):
- tests/test_api.py: `assert_unauthorized` (renamed `assert_not_found`), so `test_every_protected_route_is_404_without_a_good_bearer` (renamed), `test_a_token_of_a_user_who_is_not_active_is_404` (renamed) and the two other users of the helper (a deleted or ended token) now expect 404. The brief's Changes authorise this.
- tests/test_api_probes.py: the deleted user's bearer on `/me`, and the web cookie used as a bearer, now expect 404 (the same authorisation).
