# EAR-B30a test report (fix round 1)

Status: PASS
Suite: scripts/test.sh tests/test_rank.py tests/test_candidates.py tests/test_why.py tests/test_why_probes.py tests/test_api.py tests/test_api_listener.py tests/test_listen_events.py tests/test_listen_events_probes.py tests/test_signals.py tests/test_player.py tests/test_web.py tests/test_account_pages.py tests/test_account_pages_probes.py (narrowed, as briefed), 425 passed, 0 skipped, 0 failed
Last line: `== all checks passed`

Done when (round 1 `## Changes`):
- `listen_events.ingest` does not compute `why`: proven by test_why::test_ingesting_listen_events_computes_no_why (no `story_items`/`candidate_outcomes` statement during ingest). Added a control, test_why_probes::test_the_ingest_query_watcher_does_see_segment_why: the same watcher on the same connection does see both tables when `segment_why` runs, so the ingest test would fail if the call came back. `episodes.py` matches HEAD (not in git status); `SegmentView` has no `why` (test_segment_view_has_no_why).
- API still returns `why`, null on open and sign-off: test_the_api_has_why_on_story_segments_and_null_on_the_open_and_sign_off, test_the_api_says_not_recorded_for_an_episode_without_terms; `get_episode` now calls `segment_why` after `episode_segments`, inside the NotFound guard.
- API 404 for another listener: test_another_listeners_episode_is_a_404_in_the_api.
- `/listen` and `/account` still show the block: test_the_player_shows_each_stories_outlets_and_reasons, test_without_the_right_token_the_block_is_not_served, test_another_listeners_token_gets_404_for_this_episode, test_account_shows_the_same_block (web/app.py `player_context` still calls `segment_why`).
- README row names the nullable fields: checked by reading; the row reads "`segment_id`, `rating`, `source` and `why` are null for the open and sign-off", and the `why` shape is listed.
- Earlier probes not regressed: all of tests/test_why_probes.py passes (EI-4 real run, escaping, EI-11 rerun).
- test_listen_events_probes.py (the implementer's BLOCKED cause): passes after 838206c.

Tests added:
- tests/test_why_probes.py: control proving the ingest statement watcher detects `segment_why`; `SegmentView` has no `why` field.

Failures: none (the first run stopped at ruff E501 on my own new test line; reformatted, no behaviour change)

Beyond the brief: none. Round 0's low finding (ingest running `segment_why`) is resolved by this round.
Notes: none
