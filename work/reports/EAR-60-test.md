# EAR-60 test report

Status: PASS
Suite: scripts/test.sh, 1818 passed, 0 skipped, 0 failed (27 deselected by the script). Last line: `== all checks passed`

Done when:
- Access: proven by test_no_session_is_404, test_sign_in_off_is_404, test_an_unstarted_user_goes_to_onboarding, test_a_user_with_no_listener_is_404 (every GET and POST, parametrized)
- Today's episode: proven by test_account_shows_the_latest_published_episode_and_never_another_listeners, test_account_without_an_episode_shows_the_first_episode_message, test_thumbs_given_on_account_are_stored_for_that_listener
- Topics: proven by test_topics_are_saved_and_pre_checked_on_return, test_no_topic_is_400_and_saves_nothing, test_beta_and_disabled_topics_are_absent
- Rules: proven by test_add_rules_stores_one_submission_for_this_listener, test_rules_are_listed_for_this_listener_only, test_empty_text_makes_no_model_call, test_the_sixth_add_in_an_hour_is_429_with_no_model_call, test_toggle_flips_active_and_another_listeners_preference_is_404
- Feed link: proven by test_a_new_feed_link_is_shown_once_works_and_the_old_one_keeps_working, test_feed_off_has_no_form_and_the_post_changes_nothing
- Session /feedback and /listen (EI-4): proven by test_the_session_opens_feedback_and_listen_for_its_own_listener, test_an_invalid_t_is_404_even_with_a_valid_session, test_a_token_decides_even_when_the_session_is_another_listeners, test_an_old_token_link_still_works_and_its_forms_carry_t, plus the added tests listed below
- Same-origin: proven by test_a_foreign_origin_is_403_and_changes_nothing, test_the_site_origin_and_no_origin_both_work, plus test_every_session_post_refuses_a_foreign_origin (added)
- EI-8: proven by test_no_email_token_or_feed_url_is_logged
- Structure test: proven by test_page_structure[account_topics|account_rules|account_feed|account_feed_link] and the hostile-text test
- README: checked by reading. It covers the account pages and the session/token rule. The after-merge checklist line is present.
- scripts/test.sh passes: `== all checks passed` (run before and after adding the tests)

Tests added:
- tests/test_account_pages_probes.py (16 tests, all pass):
  - Foreign Origin gets 403 and changes nothing on every session POST: /listen rate (form and JSON), /feedback/rate, /feedback/rules, /feedback, rule toggle, add, topics and feed-link. Origins tried: another site, "null", http on the same host, another port, a subdomain, a suffix host. The site's origin in other case with :443 works.
  - A token POST with a foreign Origin still works, as the spec says it should.
  - An invalid or empty `t` beside a valid session gets 404 on all 6 /feedback and /listen routes, and nothing changes.
  - Through the session's /feedback, another listener's preference or episode gets 404, nothing of theirs appears and nothing is stored.
  - An unstarted listener's session, or sign-in off, opens no /feedback or /listen page.
  - A started listener's session with a real, signed episode still gets 404 from /feed.xml, /audio, /chapters, /admin and /admin/metrics.
  - With media signing on, session-reached pages and redirects (/account, /listen, /feedback, the account pages, the rate redirect) carry no `?t=`, `&t=` or `name="t"`. The token-reached page still carries `t`.
  - A hostile email is escaped on /account.

Failures: none

Changed existing test: test_a_session_cookie_alone_opens_none_of_the_token_routes still lists /feed.xml, /audio/1.mp3, /chapters/1.json, /admin, /admin/metrics and /setup; only the 3 /feedback and /listen entries were removed. The test was already weak: its user has no listener and episode 1 does not exist, so /audio and /chapters would 404 whatever the auth. The added test_a_started_listeners_session_opens_no_feed_audio_chapters_or_admin closes that gap.

Deviations (impl report), judged against the spec:
- A no-listener user gets 200 account.html on /account: acceptable. The spec says both "404 for a user with no listener" and "as /account today", and today's /account gives 200, which existing tests rely on. Every other page gives such a user 404, and no listener data is shown. The orchestrator should make the spec say one thing.
- Feed-off POST /account/feed-link returns 200 and rotates nothing: acceptable. The spec gives no status, and the test proves nothing changes.
- `new_feed_link(env_token=)`: acceptable. `feed_tokens.rotate` uses it only for the primary listener's first rotation.
- `Submission.kind`, the parse moving into account.py, the feedback guard on Tx: acceptable. They are additive or internal, and the existing tests pass.
- No account nav on session-reached /feedback and /listen: acceptable. The spec puts the nav on the account pages only.

Beyond the brief: none
Notes: a full run takes about 22 minutes. The first draft of one added test called build() twice in one database; that was my own test bug, now fixed.

## Fix round 1

Status: PASS
Suite: scripts/test.sh, 1820 passed, 0 skipped, 0 failed (27 deselected by the script). Last line: `== all checks passed`

Changes:
- 1, one session-cookie helper: `_session_user` is the only reader of the cookie. Both `current_user` and `require_feedback_listener` use it, and the docstrings match. The session, access and EI-4 tests (round 0 and probes) still pass unchanged.
- 2, `topic_groups`: added to onboarding.py and called by both topic pages. The onboarding and account topics tests pass unchanged.
- 3, `_run`: correct. In a request worker thread, the old code ran the model call twice when it raised `RuntimeError`; the new code runs it once. I checked both versions by script.
  The implementer's `test_run_calls_the_model_once_even_when_it_raises_a_runtime_error` could not fail. It calls `_run` outside a worker thread, where the old code also ran the call once (checked: old code gives 1 call on that path, 2 in a worker thread).
  I added `test_run_calls_the_model_once_when_it_raises_in_a_request_worker_thread` (tests/test_account_pages_probes.py). It runs `_run` in an anyio worker thread, as a request does. It fails on the old code and passes now.
- 4, the PRIVATE_HEADERS comment: back above PRIVATE_HEADERS.

No test's expected result changed: the diffs to tracked tests are the same as in round 0, and the only change to tests/test_account_pages.py is the new test.
Beyond the brief: none
Notes: the implementer's new test is harmless, but it proves only the non-request path.
