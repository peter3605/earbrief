# EAR-58 review report

Verdict: PASS
Summary: Onboarding follows docs/specs/onboarding.md: three pages, an additive `listener_topics` table, seeding
through the unchanged `/setup` parse/embed path, a show-once feed link with `no-store`, and every route keyed by the
session user's own listener. Tests are strong (end-to-end, B-vs-A isolation, primary listener row snapshot, log scan).

Findings (round 1):
- [Should fix, FIXED in round 2] src/earbrief/web/app.py: the store-or-apply rule and the step 1 pre-check sat in
  routes, against docs/conventions.md.
- [Note] app.py POST /onboarding/about: a double-tapped "Continue" can make two paid calls and two setup rows; no leak.
  Carried to EAR-59 in the brief's Changes.
- [Note] onboarding_subscribe.html: with the feed off, a started user is still offered "Get a new feed link". Carried
  to EAR-60.
- [Note] The old link's 7-day grace (`feed_tokens.GRACE`) is reported, tested and matches the page text.
- [Note] tests/test_topics.py: the 0021 test drops and re-creates `listener_topics` around its downgrade. That adapts
  it to the new FK and does not weaken it.
- [Note] EI-9: the per-call `SETUP_TOKEN_CAP` and 5/hour per user hold. The daily cap is not applied; carried to EAR-59.

## Round 2

- Fixed: `onboarding.complete(conn, listener_id, text_raw, result, *, now) -> str` and
  `onboarding.prechecked(conn, user_id, listener_id) -> set[str]` now live in src/earbrief/onboarding.py with
  docstrings that cite the `/setup` rule and §18.4. `GET /onboarding/topics` (app.py:1290) and
  `POST /onboarding/about` (app.py:1376) call them. The routes keep only the guard, rate limit, capped OPML read and
  model call. Behaviour is unchanged. Earlier I proposed the same function signatures, so they match.
- New tests would fail if the behaviour were wrong. tests/test_onboarding.py:762 checks that a None result leaves
  exactly one setup row with no rules, a started listener and a token for that listener. tests/test_onboarding.py:783
  checks that waitlist requests never pre-check `dc_local`, `health` (beta) or `old`, and that saved choices
  (region included) win. The probes add complete's success branch with and without a seed. The tester reports
  `== all checks passed` (1689 passed).
- No new findings. Nothing outside the fix changed.

Invariants checked: EI-1, EI-2, EI-3, EI-4, EI-5, EI-8, EI-9, EI-10, EI-11: all hold
For the orchestrator: already recorded in the brief's Changes for EAR-59 and EAR-60. Those are the double-submit lock,
the daily cap, deleting `listener_topics` before its listener, and linking the new-feed-link form from /account.
