# EAR-B26b implementation report

Status: DONE
Summary: Added `src/earbrief/episodes.py` (list, segments, published_episode, rate_segment) and moved the web's episode queries into it. Added the nine B26b routes to `api.py`, regenerated the schema, and extended the README.

Files changed:
- src/earbrief/episodes.py (new): the service module
- src/earbrief/web/app.py (changed): the moved queries are gone; `rate`, `_published_episode`, `player_context` and `feedback_context` call episodes.py; `app.state.llm_client` set
- src/earbrief/web/api.py (changed): models, `api_listener` dependency, nine routes
- docs/api/openapi.json (changed): regenerated
- tests/test_episodes.py (new), tests/test_api_listener.py (new): service and route tests
- tests/test_api.py (changed): schema path test now expects the B26b paths too
- README.md (changed): "The JSON API (EAR-B26)"

Done when: each item is met by the named tests in tests/test_episodes.py and tests/test_api_listener.py (the 404s, 422 `no_topics`, `empty`, `too_long`, 429 with no model call, EI-4 isolation, signed absolute and relative URLs, feed link and grace period, feed off, EI-8 logs), and by test_api.py's schema tests (served schema equals committed). Existing web player and feedback tests pass unchanged.

Tests: scripts/test.sh, full run, 0 failed, 0 skipped. Last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: tests/test_api.py::test_the_schema_holds_the_api_paths_and_no_others: the schema now holds the B26b paths.
Deviations from the brief:
- `published_episode` has an opt-in `require_audio` flag. The web keeps today's behaviour. The API detail route and `episode_segments` require audio, to meet "no audio raises NotFound".
- A JSON `true` is accepted as a rating of 1 (pydantic treats it as an int). I did not harden this.
- The relative-URL test lifts the `require_api` guard via dependency override. Without PUBLIC_BASE_URL, `signin_on` is false, so the whole API is already 404.
Questions for the orchestrator: The spec says routes answer 200 with relative URLs when PUBLIC_BASE_URL is unset. In practice sign-in needs PUBLIC_BASE_URL, so that path is unreachable in production. The code handles it anyway. Is that intended?
