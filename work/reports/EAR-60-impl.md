# EAR-60 implementation report

Status: DONE
Summary: Added the account pages (today's episode, topics, rules, feed link) with a signed-in header
nav, the service module `src/earbrief/account.py`, and the shared player and subscribe partials.
`/feedback` and `/listen` now take the session when there is no `t` (a present `t` always decides),
and session POSTs get a same-origin check. Last line of the final `scripts/test.sh`:
`== all checks passed`.

Files changed:
- src/earbrief/account.py (new): `latest_episode`, `rules`, `add_rules`, `set_rule`, `new_feed_link`, `NotFound`; the rule parse moved here from app.py
- src/earbrief/web/app.py (changed): account routes, `require_same_origin`, session-or-token guard for `/feedback` and `/listen`, token-less URLs on session pages
- src/earbrief/preferences.py (changed): `Submission.kind` (so setup answers show "from sign-up")
- src/earbrief/web/templates/ (new): `_player.html`, `_player_script.html`, `_feed_link.html`, `_copy_script.html`, `_topic_fieldsets.html`, `_account_nav.html`, `account_episode.html`, `account_topics.html`, `account_rules.html`, `account_feed.html`
- src/earbrief/web/templates/ (changed): `player.html`, `onboarding_topics.html`, `onboarding_subscribe.html` now include the partials (no visible change)
- scripts/render-pages.py (changed): renders the four new pages
- tests/test_account_pages.py (new): access, episode, topics, rules, feed link, session `/feedback` and `/listen`, same-origin, EI-8, service functions
- tests/test_accounts.py, tests/test_web_layout.py, tests/test_web_layout_probes.py (changed): see below
- README.md (changed): account pages and the session/token rule

Done when:
- Access (404 / sign-in off / 303): `test_no_session_is_404`, `test_sign_in_off_is_404`, `test_an_unstarted_user_goes_to_onboarding`, `test_a_user_with_no_listener_is_404`
- Today's episode: `test_account_shows_the_latest_published_episode_and_never_another_listeners`, `test_account_without_an_episode_shows_the_first_episode_message`, `test_thumbs_given_on_account_are_stored_for_that_listener`
- Topics: `test_topics_are_saved_and_pre_checked_on_return`, `test_no_topic_is_400_and_saves_nothing`, `test_beta_and_disabled_topics_are_absent`
- Rules: `test_add_rules_stores_one_submission_for_this_listener`, `test_rules_are_listed_for_this_listener_only`, `test_empty_text_makes_no_model_call`, `test_the_sixth_add_in_an_hour_is_429_with_no_model_call`, `test_toggle_flips_active_and_another_listeners_preference_is_404`
- Feed link: `test_a_new_feed_link_is_shown_once_works_and_the_old_one_keeps_working`, `test_feed_off_has_no_form_and_the_post_changes_nothing`
- Session `/feedback` and `/listen`: `test_the_session_opens_feedback_and_listen_for_its_own_listener`, `test_an_invalid_t_is_404_even_with_a_valid_session`, `test_no_session_and_no_t_is_404`, `test_an_old_token_link_still_works_and_its_forms_carry_t`, `test_a_token_decides_even_when_the_session_is_another_listeners`
- Same-origin: `test_a_foreign_origin_is_403_and_changes_nothing`, `test_the_site_origin_and_no_origin_both_work`
- EI-8: `test_no_email_token_or_feed_url_is_logged`
- Structure test: the four new pages are in `test_web_layout.py` (`test_page_structure[...]`) and the hostile-text test
- README updated: account pages and the session/token rule
- `scripts/test.sh`: `== all checks passed`

Tests: scripts/test.sh, 1802 passed, 0 skipped, 0 failed (27 deselected by the script)
Migrations: none
Paid calls: none
Tests whose expected result changed:
- `test_a_session_cookie_alone_opens_none_of_the_token_routes` (tests/test_accounts.py): `/feedback` GET and POST and `/listen/1` removed from its list, as the brief says. Every other assertion is kept. New tests prove a session opens only its own listener's `/feedback` and `/listen`.
- `EXPECTED_STATUS` in tests/test_web_layout_probes.py: four new entries (`account_topics`, `account_rules`, `account_feed`, `account_feed_link`, all 200), because the renderer now renders them. Nothing loosened.

Deviations from the brief:
- A user with no listener still gets the old `account.html` (200) on `/account`, not the 404 notice the spec names. Existing tests use listener-less users on `/account` and expect 200. Every other account page and POST gives them 404.
- `POST /account/feed-link` with the feed off returns a 200 page with the "not available yet" line and rotates nothing. The spec does not give a status.
- `account.new_feed_link` has an extra keyword `env_token`. The primary listener's first rotation needs the service's `FEED_TOKEN` (`feed_tokens.rotate` raises without it), and the layout renderer's demo user is the primary listener. The route passes `config.feed_token`.
- `Submission` gained a trailing `kind` field, to mark setup answers "from sign-up".
- `FEEDBACK_TOKEN_CAP` and `_parse_rules` moved from app.py into account.py (`PARSE_TOKEN_CAP`, `parse_rules`), so the route and the service share the path.
- The feedback guard now uses the committing `Tx` dependency (it resolves and renews the session).
- Session-reached `/feedback` and `/listen` pages do not show the account nav (those templates are unchanged apart from dropping `t`).

Questions for the orchestrator: none

## Fix round 1

Status: DONE. The four items from the review:
1. `src/earbrief/web/app.py`: new module-level `_session_user(request, conn, now)` reads the session cookie. `current_user` and `require_feedback_listener` both call it. Docstrings of `current_user`/`_session_user` and `get_listener` (now names `require_feedback_listener`) corrected.
2. `src/earbrief/onboarding.py`: new `topic_groups(conn)` returns the offered topics and the region groups; `topics_page` and `topics_form` both call it.
3. `src/earbrief/account.py`: `_run` now decides before the call whether it is in a request worker thread (`_in_worker_thread`), so a `RuntimeError` from the model call itself is never caught and the call never runs twice. New test `test_run_calls_the_model_once_even_when_it_raises_a_runtime_error` in tests/test_account_pages.py.
4. `src/earbrief/web/app.py`: the `PRIVATE_HEADERS` doc comment is back above it; `_R` moved above the comment.

No test's expected result changed. Last line of the final `scripts/test.sh`: `== all checks passed`.
