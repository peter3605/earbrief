# EAR-B26b test report

Status: PASS
Suite: scripts/test.sh (full, no arguments), 0 failed, 0 skipped; Worker 15/15. Last line: `== all checks passed`
(The pytest pass count was cut by my own `tail`; the targeted run of the three B26b files gave 59 passed.)

Done when:
- episodes.py functions per spec: proven by tests/test_episodes.py (other listener / missing / unpublished NotFound; no-audio NotFound with `require_audio` and from `episode_segments`; not listed; non-story segments have no id/rating/source; 0, 2, -2 ValueError; latest press wins; segment of another episode or not a story NotFound)
- Web player, feedback and both rating routes call episodes.py: existing player/feedback/rating tests unchanged (only tests/test_api.py changed among old tests, for the schema path set) and pass; grep finds none of `_FEEDBACK_EPISODE`, `_RATED_SEGMENTS`, `_EPISODE_RATINGS`, `_RATE` in app.py
- Route table and error codes: proven by test_api_listener.py (404 for no/bad/web/malformed bearer and for a user with no listener, parametrised over all nine routes; `no_topics` and dropped keys; `empty`, `too_long`, sixth add 429 with the model request count unchanged; toggle 404 for a missing rule, another listener's and non-digit ids; rating 0 is 422)
- EI-4: proven by test_a_second_listener_cannot_see_rate_or_toggle_the_firsts_things, plus my additions below
- Absolute signed URLs, relative when PUBLIC_BASE_URL is unset (past the guard, per the brief's Changes), signed audio serves the file: proven by test_the_detail_has_chapters_..., test_urls_are_relative_..., test_urls_are_unsigned_when_the_key_is_unset
- Feed link serves the feed, the old one keeps working, 404 when the feed is off: proven by test_a_new_feed_link_... and test_the_feed_link_is_404_...
- EI-8 logs: proven by test_neither_the_bearer_nor_the_feed_token_is_logged (marker bearer, real bearer, feed token, access-log lines)
- Schema: proven by test_api.py::test_the_schema_holds_the_api_paths_and_no_others and the committed-copy equality test
- README: "The JSON API (EAR-B26)" extended with the routes and the relative-URL rule (read)
- scripts/test.sh passes: see Suite

Tests added:
- tests/test_api_listener_isolation.py: listener B cannot rate A's segment through B's own episode id; B's media signature and no signature do not open A's API audio or chapters URLs; a feed link issued to B serves only B's episodes and leaves A's link working; a rating of `false`, `"1"`, 1.5, a list or an object is 422 and stores nothing. All pass.

Failures: none

Rating `true` (asked to decide): not a failure. Pydantic's lax mode turns JSON `true` into 1 and `1.0`/`-1.0` into 1/-1. `false`, strings and 1.5 are rejected. The stored row and the reply are exactly what 1 would give, so no invalid value is ever stored and no invariant is touched. The common rules accept FastAPI's default validation. If the orchestrator wants the "1 or -1" contract to be strict, the change is `rating: Literal[1, -1] = Field(strict=True)` in `RatingIn`. Low severity.

Beyond the brief:
- `episodes.rate_segment(..., True)` also passes its `rating not in (-1, 1)` check (True == 1). Only internal callers reach it. Low severity.
- `GET /episodes/{id}` runs the published-episode query twice (once itself, once in `episode_segments`). Harmless, minor.
Notes: the full run took more than 3 minutes and was moved to the background; it finished with exit 0.
