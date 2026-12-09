# EAR-60 review report

Verdict: PASS
Summary: The account pages, the session-or-token resolution for `/feedback` and `/listen`, and the
same-origin guard match `docs/specs/account-pages.md` and decision 0012. Every per-listener read is
scoped by `listener_id`, a present `t` always decides, and the two changed tests do exactly what the
brief allows. Two small maintainability issues remain. I did not re-run `scripts/test.sh`; the
tester's run ended `== all checks passed`.

Findings:
- [Should fix] src/earbrief/web/app.py:443-446 and :1826-1828: `current_user`'s docstring says it is "the one place the cookie is read" and that no feedback or listen route reads it. That is no longer true: `require_feedback_listener` reads the cookie again with its own copy of the length check and `resolve_session`. If someone later tightens one copy (say the length cap), the other will silently differ. Fix: move the cookie read into one module-level helper, e.g. `_session_user(request, conn, now) -> SessionUser | None` (the current body of `current_user`). Have `current_user` and `require_feedback_listener` both call it, and reword the docstring to say both the account pages and the no-`t` path of `/feedback` and `/listen` use it. Also change `get_listener`'s docstring (line 416) to name `require_feedback_listener` rather than `require_feedback_token`.
- [Should fix] src/earbrief/web/app.py:1489-1504 (`topics_form`) copies the region-grouping loop from `topics_page` (line 1307). Conventions (app.py row) keep topic logic out of routes so the iOS API can share it. Fix: add `onboarding.topic_groups(conn) -> tuple[list[OfferedTopic], list[tuple[str, list[OfferedTopic]]]]`, holding the loop that is there today. Call it from both `topics_page` and `topics_form`, and pass its result as `topics=` and `regions=`.
- [Note] src/earbrief/web/app.py:1904: `POST /feedback/rules` still calls `preferences.set_active` directly, while `/account/rules/toggle` goes through `account.set_rule`. Both are scoped by listener, so nothing is wrong, but routing both through `account.set_rule` would make §18.11 hold all the way through.
- [Note] src/earbrief/account.py:121: `_run` catches any `RuntimeError` and falls back to `asyncio.run`. A `RuntimeError` raised by `fn` itself would therefore run the model call a second time. That is safe today only because `parse_rules` swallows every exception. Worth keeping in mind if `_run` gets a second caller.
- [Note] src/earbrief/web/app.py:197: the `#: Every page or redirect that carries a token...` comment now sits above `_R = TypeVar(...)` instead of `PRIVATE_HEADERS`. Move `_R` above the comment.
- [Note] Same-origin check (`_origin_of`, `require_same_origin`): compares scheme, lowercased host and default-filled port, so `null`, http-on-https, other ports, subdomains and suffix hosts all get 403. It runs only on session POSTs (account POSTs, and the no-`t` branch of the feedback guard); token POSTs are unchanged, as the spec says. The probes test covers each of these.
- [Note] tests/test_accounts.py: only the three `/feedback` and `/listen` entries leave the list, and every other assertion stays. tests/test_web_layout_probes.py: `EXPECTED_STATUS` only gains four new 200 entries. Neither weakens anything; the probes file adds a started-listener session test for `/feed.xml`, `/audio`, `/chapters` and `/admin`.

Invariants checked: EI-3, EI-4, EI-5, EI-8, EI-9, EI-10, EI-11 all hold. EI-4: `latest_episode`, `rules`, `set_rule`, `new_feed_link` and `save_topics` are scoped by listener; `_published_episode` still 404s other listeners' episodes; an invalid `t` never falls back to the session. EI-8: the feed URL appears only in the no-store body, nothing is logged, and the rate-limit key is a keyed hash. EI-9: the parse keeps `PARSE_TOKEN_CAP`. EI-10: no migration. EI-11: with the feed off there is no form and nothing rotates; with sign-in off everything is 404; the morning run is untouched.
For the orchestrator: none. The no-listener `/account` line in the spec now matches the code.

## Round 2

Verdict: PASS
Summary: Fix round 1 does the four items in the brief's "## Changes" and nothing else. Both round-1
should-fix items and the two actionable notes are fixed. No test's expected result changed.

- Fixed: the session-cookie duplication. `_session_user` (app.py:443) is now the only resolver of the session, used by `current_user` and `require_feedback_listener` (app.py:1827). The `current_user`, `_session_user` and `get_listener` docstrings are now accurate.
- Fixed: the copied topic grouping. `onboarding.topic_groups` (onboarding.py:67) is called by both `topics_page` and `topics_form`.
- Fixed: the `_run` double call. account.py:116 decides before the call (`_in_worker_thread`), so a `RuntimeError` from the call itself propagates and the call runs once. The tester's `test_run_calls_the_model_once_when_it_raises_in_a_request_worker_thread` takes the request path and fails on the old code. The implementer's test covers only the script path; it is harmless.
- Fixed: the `PRIVATE_HEADERS` doc comment is back above it (app.py:199).
- [Note] `/signout` (app.py:1183) still reads the cookie to end the session. That is not resolution, and it is out of scope.
- [Note] `POST /feedback/rules` still calls `preferences.set_active` directly (round-1 note; not in the brief's changes, no action needed).

Invariants checked: EI-3, EI-4, EI-8, EI-9, EI-11 all hold (only the session read moved, and its checks are the same).
For the orchestrator: none
