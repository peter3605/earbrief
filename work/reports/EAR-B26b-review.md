# EAR-B26b review report

Verdict: PASS
Summary: `episodes.py` takes the web's four episode queries unchanged (text identical), and the web's
`rate`, `_published_episode`, `player_context` and `feedback_context` keep their signatures, status
codes and return shapes, so every page behaves as before. The nine routes are thin, scoped by the
bearer's listener and match the spec table. Clean, well-tested work.

Targeted run: `scripts/test.sh tests/test_episodes.py tests/test_api_listener.py
tests/test_api_listener_isolation.py tests/test_api.py tests/test_account_pages.py`, then
`tests/test_player.py` plus every file that posts `/feedback/rate`. Both: `== all checks passed`.

Web pages unchanged (asked): yes. The web keeps `require_audio=False`, so an episode with no audio
opens as before. The order of checks in `rate` is the same: rating first (422), then the episode
(404), then the segment (404). `feedback_context` still gets RowMappings with the same keys. Only
one thing changes: the web rate path now reads the episode twice (once in `_published_episode`,
once in `rate_segment`), which is harmless.

EI-4 (asked): holds. `api_listener` takes the listener id only from the resolved bearer, and no
route reads a listener id from the request. `published_episode`, `list_episodes` and the `_RATE`
insert, which is pinned to the checked episode, all filter by listener, and `episode_segments`
checks ownership before calling the helpers that take only an episode id. Rule toggles go through
`account.set_rule(listener, ...)`. Ids that are not digits get 404. Tests cover a second listener on
the detail, rating and toggle routes, a cross-episode segment, and media signatures.

EI-8 (asked): holds. The new code does not log. The feed URL appears only in the feed-link reply,
which is also `Cache-Control: no-store`. The test uses marker values for the bearer, the feed token,
the IP and the email, across the access log too.

Rating `true` (asked): I agree it is low severity, and I rate it a Note. JSON `true` becomes 1, and
the stored row and the reply are what 1 gives, so no bad value can be stored and no invariant is
involved. It is still outside the "1 or -1" contract. Making it strict is cheap:
`rating: Literal[1, -1] = Field(strict=True)` in `RatingIn`, plus one 422 test. It can go into B26c
or any later API task, and need not hold up this one.

Findings:
- [Note] src/earbrief/web/api.py:put_rating: rating does not require audio, but the detail route
  does, so a published episode with no audio can be rated but not opened. This matches the spec
  ("not this listener's published episode") and the web's behaviour, so it is harmless.
- [Note] src/earbrief/web/api.py:get_episode: `published_episode` runs twice (once directly, once
  inside `episode_segments`). It is one indexed lookup. If it ever matters, have `episode_segments`
  take the episode row.
- [Note] src/earbrief/web/api.py:post_rules: unlike the web's rules page, this route does not
  require a finished onboarding. The spec asks for this on purpose.
- [Note] RatingIn: see "Rating `true`" above.

Invariants checked: EI-4, EI-5 (no public page or feed query changed), EI-8, EI-11 (feed off gives
404 on feed-link; relative URLs when `PUBLIC_BASE_URL` is unset; the worker is untouched),
EI-3/EI-9 (a model is called only after the rate limit, and tests use a stub). All hold. No
migration (EI-10 not touched).
For the orchestrator: the implementer's question (the relative-URL branch can't be reached in
production) is already answered in the brief's Changes and in the spec note. Nothing else.
