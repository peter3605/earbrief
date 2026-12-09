# EAR-40 implementation report

Status: DONE
Summary: `src/earbrief/web/media.py` adds `media_signature`, `signature_ok` and `signed_media_path`. `MEDIA_SIGNING_KEY` joins `WebConfig`, default unset. When it is set, `/audio` and `/chapters` answer the unknown-id 404 without a valid `s`, and the feed and the player emit signed URLs. A log filter redacts `s=` in uvicorn's access log.

Files changed:
- src/earbrief/web/media.py (new): signature, constant-time check, signed path helper, access-log redaction filter
- src/earbrief/web/app.py (changed): config field and startup warning, route checks, feed and player emitters, filter install
- src/earbrief/web/templates/player.html (changed): audio source comes from `audio_src`
- tests/test_media_urls.py (new): all the new tests
- README.md (changed): web service section entry and settings table row
- docs/shared-box.md (changed): `MEDIA_SIGNING_KEY` as optional in the secrets table, pointing to the EAR-40 checklist

Done when:
- Key set, routes 404 without a good `s`; serve as before with one: test_audio_needs_the_episodes_own_signature (GET, with and without Range), test_chapters_need_the_episodes_own_signature
- Feed enclosure and chapters signed, resolve, guid unchanged: test_the_feed_emits_signed_urls_that_resolve_and_keeps_the_guid
- `/listen` and `/feedback`: test_the_player_audio_source_is_signed_and_resolves, test_the_feedback_page_links_no_unsigned_media
- Token rotation: test_rotating_the_feed_token_does_not_change_the_signed_urls
- Second listener (EI-4): test_a_second_listeners_feed_is_signed_for_them_only
- Key unset: test_without_a_key_urls_are_unsigned_and_s_is_ignored; the existing tests pass unchanged
- Listen logging, no signature in logs or row: test_a_signed_request_logs_the_listen_without_the_signature_or_key, test_the_access_log_filter_redacts_the_signature
- Demo sample: test_the_demo_sample_is_served_without_a_signature (see note below)
- README and shared-box.md: done
- scripts/test.sh passes

Tests: scripts/test.sh, 1141 passed, 0 skipped, 0 failed (18 deselected by the script's own config)
Migrations: none
Paid calls: none
Tests whose expected result changed: none

Deviations from the brief:
- The new tests are in tests/test_media_urls.py, not tests/test_audio_range.py and tests/test_web.py.
- HEAD: the audio route is GET-only today, so HEAD already answers 405. I left that unchanged to keep behaviour as before, and test_head_is_not_routed_before_or_after_signing pins it. The spec and brief say "GET and HEAD".
- `/feedback` has no audio or chapters link today, so there is nothing to sign there. The test asserts it carries no unsigned media link.
- The player page does not fetch chapters JSON, so only its audio source is signed.
- The demo sample test is conditional: it fetches the sample audio only if the page references a `/static/` source.
- I ran `uv run ruff format` on the changed files, outside scripts/test.sh, to fix formatting.

Questions for the orchestrator: Should HEAD be added to `/audio` (a behaviour change, with a signature check)? I did not add it.

## Fix round 1

Status: DONE
- Deleted the conditional `test_the_demo_sample_is_served_without_a_signature` from `tests/test_media_urls.py`.
- Moved the tester's five tests unchanged from `tests/test_media_urls_extra.py` into `tests/test_media_urls.py` (added imports `PRIMARY`, `SAMPLE_DIR`), extended its docstring, and deleted the `_extra` file. Docstring now says "GET with and without Range; HEAD stays 405".
- README: "(GET, with or without Range; HEAD is not routed)".
- Tests: scripts/test.sh, 1145 passed, 0 skipped (18 deselected by the script), 0 failed. All checks passed.
- Tests whose expected result changed: none. Paid calls: none. Migrations: none.
