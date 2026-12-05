# EAR-B26c review report

Verdict: PASS
Summary: The about step now lives in `onboarding.submit_about` / `interpret_setup`, and the web route
and `POST /api/v1/onboarding/about` both call it. The web route keeps its order, messages and status
codes. The API route follows the spec's table. `GET /onboarding/first-episode` reads only the
bearer's own job. The change is small and thin at the route level, and the tests would catch real
regressions. That includes the tester's two-connection race, which fails without the row lock.

Findings:
- [Should fix] src/earbrief/onboarding.py:24: imports the private `account._run` across modules.
  The next refactor of `account.py` can break onboarding without anyone noticing. Fix: rename it to
  a public `run_async` (keep it in `account.py` or move it to a small shared module), use the new
  name in `account.add_rules` and `onboarding.submit_about`, and keep its docstring.
- [Note] tests/test_api_onboarding.py:223-226: dead code is left over. The line
  `web_token = world.conn.execute(text("SELECT 1")).scalar_one() and None` is overwritten two lines
  later, and there is an in-function `from earbrief import accounts`. Clean this up if the file is
  touched again.
- [Note] src/earbrief/web/api.py:684: the API's OPML is JSON text, which the code re-encodes as UTF-8.
  If the export declares another encoding (such as ISO-8859-1), non-ASCII show names come out garbled
  instead of failing. The brief put multipart out of scope, so no action is needed now.
- [Note] Deviation (order: started, topics_needed, zone, then limit): accepted. It matches the web
  route (topics redirect before the zone check), and the spec only requires the zone check before
  the limit and the limit before any model call. Both hold and both are tested.
- [Note] Deviation (`RatingIn` before-validator instead of `strict=True`): accepted. Pydantic's
  strict mode on a Literal still lets `true` and `1.0` through. The validator gets the result the
  spec intends, the tests cover true, false, 1.0, "1", 0, [1] and {}, and the schema keeps its enum.
- [Note] Tester's low findings: neither blocks. When two submits race, the second one's time zone
  wins. Both submits come from the same user, which is the web's existing behaviour and the spec's
  order. The losing submit's one model call is capped by `SETUP_TOKEN_CAP` and counted in the rate
  limit (EI-3 holds). Its `enqueue_first_episode` writes no second job.
- [Note] The losing submit rotates the token. The winner's `feed_url` keeps working for
  `feed_tokens.GRACE` (7 days), as the spec and EAR-59 describe.

Invariants checked:
- EI-4: holds. The listener id comes from the bearer only, and the first-episode query filters by
  `listener_id`.
- EI-8: holds. Marker tests show no token, typed text or OPML in the logs, and the feed URL is
  redacted in the access log.
- EI-3 and EI-9: hold. The model is called through a budget, and tests use stubs.
- EI-11: holds. Without `FIRST_EPISODE_JOBS` no job is queued, the feed-off case returns null and
  still starts the listener, a model failure still finishes onboarding, and the run is untouched.
- EI-1, EI-2, EI-5 and EI-10: not touched. There is no migration and no public page change.

For the orchestrator: `docs/specs/api.md` "Carried from B26b" still says `strict=True`. Reword it to
"a JSON `true`, `false` or float is 422" so it matches what was built. Nothing new is needed in
after-merge.
