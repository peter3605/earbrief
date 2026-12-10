# EAR-B26c implementation report

Status: DONE
Summary: `interpret_setup` and `submit_about` moved into `onboarding.py`; the web about route and the new
`POST /api/v1/onboarding/about` both call them. Added `GET /api/v1/onboarding/first-episode`, strict
`RatingIn`, regenerated the schema, README updated.

Files changed:
- src/earbrief/onboarding.py (changed): `interpret_setup`, `submit_about`, `SETUP_TOKEN_CAP`, error codes
- src/earbrief/web/app.py (changed): `_interpret_setup` and the about sequence removed; route maps `OnboardingError`; `/setup` uses `onboarding.interpret_setup`
- src/earbrief/web/api.py (changed): two routes and models, strict rating
- docs/api/openapi.json (changed): regenerated
- README.md (changed): JSON API section, Onboarding bullet
- tests/test_api_onboarding.py (new): route, service, isolation, log and schema tests
- tests/test_api.py, tests/test_api_listener.py (changed): path-set tests include B26c paths

Done when:
- web onboarding tests unchanged, app.py lacks `_interpret_setup`: tests/test_onboarding.py, test_jobs.py pass unchanged
- submit_about errors write nothing; model failure finishes: test_submit_about_* (service tests)
- about route every code: test_api_onboarding.py (happy path, jobs on/off, 409s, bad zone no try, bad opml, sixth submit 429, over-long, feed off, no-store)
- concurrent submits: test_two_racing_submits_write_one_setup_and_one_job_and_both_get_201 (second request simulated past the started check by patching `is_started`; not true threads)
- first-episode own listener only: test_first_episode_answers_the_state_and_message_for_the_bearers_own_listener
- JSON true rating 422: test_a_json_true_rating_is_422_and_stores_nothing
- EI-8 logs: test_no_token_typed_text_or_opml_is_logged
- schema: test_the_schema_holds_every_b26a_b_and_c_path, test_the_committed_schema_equals_the_served_one
- README: done

Tests: scripts/test.sh, full run, last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: test_the_schema_holds_the_api_paths_and_no_others and test_the_schema_holds_every_b26b_path now include the B26c paths (brief adds routes).
Deviations from the brief:
- `RatingIn`: pydantic's `strict=True` on `Literal[1, -1]` still accepts `true` (and 1.0), and a field-level strict raises at schema build. Used a `mode="before"` validator requiring `type(value) is int`. Schema unchanged in shape.
- Order in the API route: started 409, then topics_needed 409, then zone 422, then limit, as the web checks topics before the zone.
Questions for the orchestrator: none
