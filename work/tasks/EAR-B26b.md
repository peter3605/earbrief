# EAR-B26b: JSON API part 2: topics, rules, episodes, ratings, feed link

Story: https://www.notion.so/429074d920fe8195ac0fcbc1093f619d (EAR-B26, part 2 of 3)
Depends on: EAR-B26a (done, 4753a2c)

## Goal
A signed-in app can read and set its topics, list, add and toggle its rules, list its episodes and
open one (segments, chapter times, a source per story, its ratings, signed audio and chapters URLs),
rate a segment and get a new feed link. Every route calls the same service function as the web
page. The episode logic moves out of `app.py` into a service module both use.

## Context to read
- `docs/specs/api.md`: **the contract.** "Common rules", then "Service module
  `src/earbrief/episodes.py` (B26b)" and "Routes, B26b". The B26c outline is for orientation only.
- `docs/decisions/0016-api-and-apple-sign-in.md`: why handlers are thin and bearer-only.
- `src/earbrief/web/api.py`: the router, `api_user`, `ApiError`/`_error`, the schema entry point.
  Follow its patterns.
- `src/earbrief/web/app.py`: `_published_episode` (~:914), `rate` (~:885), `player_context`
  (~:938), `feedback_context` (~:864), the queries `_FEEDBACK_EPISODE`, `_RATED_SEGMENTS`,
  `_EPISODE_RATINGS`, `_RATE` (~:594-620), `_episode_id` (~:977), the rating routes (`listen_rate`
  ~:2151, `rate_segment` ~:2122), the account topics (~:1616-1683), rules (~:1704-1782, the rate
  limit at ~:1729) and feed-link (~:1794) routes, and `WebConfig.absolute` (~:333).
- `src/earbrief/onboarding.py`: `onboarding_topics`, `saved_keys`, `region_name`, `save_topics`,
  `OnboardingError`.
- `src/earbrief/account.py`: `rules`, `RuleGroup`, `add_rules`, `AddResult`, `set_rule`,
  `NotFound`, `new_feed_link`.
- `src/earbrief/web/media.py`: `signed_media_path`. `docs/specs/media-urls.md`.
- `src/earbrief/publish.py`: `episode_title`, `load_segments`, `chapters`.
- `tests/test_api.py`: the fixtures for signing in over the API. `tests/test_account_pages.py` and the
  player/feedback tests: how a second listener and stubbed models are set up.
- `README.md`, "The JSON API (EAR-B26)": the section this task extends.

## What to build
- `src/earbrief/episodes.py` as the spec says. Move the logic; leave thin wrappers or direct calls in
  `app.py` so every web route behaves and renders exactly as before.
- The nine B26b routes in `src/earbrief/web/api.py`, with pydantic request and reply models. Add a
  dependency that gives the bearer user's listener id or answers 404 `not_found`.
- Regenerate `docs/api/openapi.json` with `python -m earbrief.web.api --write-schema`.
- README: extend "The JSON API (EAR-B26)" with the new routes and the relative-URL rule when
  `PUBLIC_BASE_URL` is unset.
- Tests in `tests/test_api.py` (or a new `tests/test_api_listener.py`) and `tests/test_episodes.py`
  for the service module. The rules routes use a stub model, as the web rules tests do; no network,
  no paid calls.

## Out of scope
- Onboarding over the API (B26c), listening events (B28), more than one source per story or "why
  this story" (B30).
- Any change to what a web page shows or answers. The feed (`build_feed`, `_PUBLISHED`) stays as it is.
- Clearing a rating, paging the episode list, a rate limit on ratings (the web has none).
- Adding a dependency. If something seems to need one, stop and report.

## Done when
- [ ] `episodes.list_episodes`, `episode_segments`, `published_episode` and `rate_segment` behave as
      the spec says, each tested:
      - another listener's episode raises `NotFound`
      - an unpublished episode, or one with no audio, is not listed and raises `NotFound`
      - a non-story segment has no `segment_id`, `rating` or `source`
      - `rate_segment` rejects 0 and 2, the latest press wins, and a segment from another episode
        raises `NotFound`
- [ ] The web player, feedback page and both web rating routes now call `episodes.py`. Their existing
      tests pass unchanged, and `app.py` no longer holds the moved queries.
- [ ] Each B26b route answers as the spec's table says, tested through `TestClient`, with every
      error code in the table:
      - 404 with no bearer or a bad one, on every new route
      - 404 for a user with no listener
      - 422 `no_topics` when no offered key is left; unknown keys are dropped
      - 422 `empty` and `too_long` for rules; the sixth add in an hour gets 429, with no model call
        once over the limit
      - 404 for a rule that is not this listener's, and for a non-digit id
      - 422 for a rating of 0
- [ ] EI-4: a second listener's bearer gets 404 for the first listener's episode detail, its rating
      route, and its rule toggle. Its episode list and rules never include the first listener's.
      Tested.
- [ ] An episode's `audio_url` and `chapters_url` are absolute and carry `s=` when
      `PUBLIC_BASE_URL` and `MEDIA_SIGNING_KEY` are set. They are relative when `PUBLIC_BASE_URL` is
      unset, and the route still answers 200 (EI-11). The audio URL fetched with that listener's
      signature serves the file. Tested.
- [ ] `POST /api/v1/me/feed-link` returns a feed URL that serves the feed, and the old one keeps
      working through its grace period. It answers 404 when the feed is off. Tested.
- [ ] Neither the bearer token nor the raw feed token appears in log output or the access log for
      these routes (EI-8). Tested with marker values.
- [ ] `GET /api/v1/openapi.json` holds every B26a and B26b path and equals `docs/api/openapi.json`.
- [ ] README updated: "The JSON API (EAR-B26)".
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
None new. The B26 items in `docs/checklists/after-merge.md` cover the API.

## Paid calls
None. `add_rules` calls a model; tests use the stub the web rules tests use.

## Invariants
- EI-4: every listener-scoped route returns only the bearer's own listener's data. Another
  listener's episode, segment or rule gets 404, the same as one that does not exist.
- EI-5: no public page changes.
- EI-8: no bearer or feed token in logs. The feed URL appears only in the one reply that creates it.
- EI-11: `PUBLIC_BASE_URL` or `MEDIA_SIGNING_KEY` unset, or the feed off, never makes a route
  fail; each behaves as the spec says. The morning run is untouched.

## Changes
- 2026-12-05, answering the implementer: with `PUBLIC_BASE_URL` unset, sign-in is off and the whole
  API is 404. The relative-URL branch is therefore defensive only, and is tested past the sign-in
  guard (spec note added). That test satisfies the Done-when item about URLs with `PUBLIC_BASE_URL`
  unset. `published_episode(require_audio=...)` is accepted: the web keeps today's behaviour, and the
  API requires audio.
