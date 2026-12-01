# EAR-40 test report (after fix round 1)

Status: PASS
Suite: scripts/test.sh, 1145 passed, 0 skipped, 0 failed (pytest; 18 deselected by the script's config); ruff, format, alembic clean; email Worker 15/15

Fix round checks:
- tests/test_media_urls_extra.py is gone; its five tests sit at the end of tests/test_media_urls.py under "Added by the tester", bodies matching what I wrote (assertions not weakened). Only imports `PRIMARY` and `SAMPLE_DIR` moved to the module's import block.
- The conditional test_the_demo_sample_is_served_without_a_signature is deleted. 1146 last round minus that one = 1145, as expected.
- No tracked file under tests/ is changed (git diff HEAD --stat).
- Docstring and README (line 658) now say GET with or without Range, and that HEAD is not routed (405).

Done when:
- Key set, routes 404 on no / wrong / other-episode / other-listener `s`, serve as before with a valid one (GET, with and without Range; HEAD 405 per ## Changes): proven by test_audio_needs_the_episodes_own_signature, test_head_is_not_routed_before_or_after_signing, test_chapters_need_the_episodes_own_signature, test_a_refused_chapters_request_looks_exactly_like_an_unknown_id
- Feed enclosure and `podcast:chapters` signed, resolve, guid unchanged: proven by test_the_feed_emits_signed_urls_that_resolve_and_keeps_the_guid
- `/listen` and `/feedback`: proven by test_the_player_audio_source_is_signed_and_resolves, test_the_feedback_page_links_no_unsigned_media (feedback has no media links, as ## Changes accepts)
- Token rotation leaves URLs unchanged: proven by test_rotating_the_feed_token_does_not_change_the_signed_urls
- Second listener (EI-4): proven by test_a_second_listeners_feed_is_signed_for_them_only, test_a_second_listeners_player_is_signed_for_them_and_the_primarys_is_not_theirs
- Key unset: existing audio/chapters/feed/player/feedback tests unmodified and passing; `s` ignored: test_without_a_key_urls_are_unsigned_and_s_is_ignored, test_without_a_key_an_unsigned_range_request_serves_as_before
- Listen logging unchanged, no signature or key in logs or listens row (EI-8): proven by test_a_signed_request_logs_the_listen_without_the_signature_or_key, test_the_access_log_filter_redacts_the_signature, test_listen_logging_is_the_same_with_and_without_signing
- Demo sample under /static serves without a signature: proven by test_the_demo_sample_is_fetched_without_a_signature_when_the_key_is_set (unconditional: asserts the page references the sample, then fetches it whole and ranged)
- README and docs/shared-box.md: checked by reading; the secret is optional, points to the EAR-40 checklist, and is not in deploy-box.sh's required list
- scripts/test.sh passes: yes

Tests added: none this round (the five from round 1 were moved by the implementer)

Failures: none

Beyond the brief:
- Two moved tests build the previous day with `DAY.replace(day=DAY.day - 1)`, which would raise if DAY were ever the 1st. DAY is fixed at 2026-11-06, so it is latent only. Very low severity; `DAY - dt.timedelta(days=1)` (as two_listeners uses) would be sturdier.
Notes: Suite takes about 4m40s. Byte-for-byte comparison with the deleted _extra file is not possible (it was never tracked); checked against the round-1 report's description of each test. Each still asserts what that report describes.
