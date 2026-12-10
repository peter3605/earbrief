# EAR-B26c: JSON API part 3: onboarding over the API

Story: https://www.notion.so/429074d920fe8195ac0fcbc1093f619d (EAR-B26, part 3 of 3)
Depends on: EAR-B26b (done, 31e9c2e)

## Goal
A signed-in app can finish onboarding: send what the listener wants and does not want, an
optional OPML export and a time zone, get the feed URL once, and follow the first episode's state.
The about step's logic moves into `onboarding.py`, so the web page and the API run the same code.
After this the API covers everything EAR-B26 asks for except listening events, which go to B28.

## Context to read
- `docs/specs/api.md`, "Common rules" and "Onboarding service and routes, B26c": **the contract.**
- `docs/specs/onboarding.md`: the about step, plus its new "Since EAR-B26c" note.
- `src/earbrief/web/app.py`: `onboarding_about_save` (~:1452), `_interpret_setup` (~:992),
  `posted_zone` (~:1384), the first-episode route (~:1524), `subscribe_page` (~:1340),
  `ONBOARDING_LIMIT`.
- `src/earbrief/onboarding.py`: `seed_text`, `complete`, `finish`, `OnboardingError`.
  `src/earbrief/account.py` `add_rules`: how a sync service function calls an async model.
- `src/earbrief/opml.py`, `src/earbrief/listeners.py` (`valid_time_zone`, `set_time_zone`),
  `src/earbrief/jobs.py` (`enqueue_first_episode`, `first_episode_state`, `MESSAGES`).
- `src/earbrief/web/api.py`, `tests/test_api_listener.py`: the B26b patterns to follow.
- `tests/test_onboarding.py`, `tests/test_jobs.py`: how onboarding and the job are tested, with
  stub models.
- `README.md`, "The JSON API (EAR-B26)" and the Onboarding bullet.

## What to build
- `onboarding.interpret_setup` and `onboarding.submit_about`, as the spec says. `POST /onboarding/about`
  calls `submit_about` and maps each `OnboardingError` to its current response.
- The two B26c routes in `api.py`, with pydantic models.
- `RatingIn.rating` made strict (carried from B26b's review).
- Regenerate `docs/api/openapi.json`.
- README: the JSON API section gains the onboarding routes, and its opening line no longer says
  "part 1 of 3". The Onboarding bullet names `submit_about`.
- Tests in `tests/test_api_onboarding.py`, plus service tests for `submit_about`, with stub models
  and no network.

## Out of scope
- Listening events (B28). Any change to what an onboarding web page shows or answers.
- A multipart upload for OPML: the API takes the file's text in JSON.
- Adding a dependency. If something seems to need one, stop and report.

## Done when
- [ ] The web onboarding tests pass unchanged, and `app.py` no longer holds `_interpret_setup` or
      the about step's sequence.
- [ ] `submit_about` raises `OnboardingError` with `time-zone`, `opml` and `no-topics`, each tested,
      and in each case writes nothing. A model failure (no client, or a raise) still finishes
      onboarding, with the text stored and no rules. Tested.
- [ ] `POST /api/v1/onboarding/about` answers as the spec's table says, with every error code
      tested. In particular:
      - a happy path returns a `feed_url` that serves the listener's feed, starts the listener and
        saves the time zone;
      - with `FIRST_EPISODE_JOBS=1` it queues exactly one job, and with it unset none;
      - a started listener gets 409 `already_started`;
      - no chosen topics gets 409 `topics_needed`;
      - a bad zone gets 422 `time_zone` without using up a try;
      - a bad OPML gets 422 `opml` with no model call;
      - the sixth submit in an hour gets 429 with no model call;
      - an over-long field gets 422;
      - with the feed off, `feed_url` is null and the listener still starts;
      - the reply is `no-store`.
- [ ] Two concurrent submits for one listener write one setup row and one job, and both get 201.
      Tested.
- [ ] `GET /api/v1/onboarding/first-episode` returns the state and message for the bearer's own
      listener only (EI-4: a second listener's job state is never shown). Tested.
- [ ] A rating of JSON `true` gets 422 and stores nothing. Tested.
- [ ] No bearer token, feed token, typed text or OPML content in the log output or access log
      (EI-8). Tested with marker values.
- [ ] `GET /api/v1/openapi.json` holds every B26a, b and c path, and equals `docs/api/openapi.json`.
- [ ] README updated.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
None new.

## Paid calls
None. The setup interpretation calls a model; tests use the stub the onboarding tests use.

## Invariants
- EI-4: only the bearer's own listener is onboarded or read.
- EI-8: no token, typed text or OPML content in logs. The feed URL appears only in the one reply.
- EI-11: `FIRST_EPISODE_JOBS` unset queues nothing. The feed off still starts the listener with
  `feed_url` null. A model failure never blocks onboarding. The morning run is untouched.
