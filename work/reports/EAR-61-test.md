# EAR-61 test report

Status: FAIL
Suite: scripts/test.sh, 1881 passed, 0 skipped, 3 failed (27 deselected). Last line: `3 failed, 1881 passed, 27 deselected, 3 warnings in 1006.13s (0:16:46)` (pytest step failed). Before my tests were added: `== all checks passed` (1876 passed).

Done when:
- `/` hero, inline form + sign-in link on; neither + "not open yet" off; sample; trust points; link; no SVG / "one-listener project": proven by test_public_site.py `test_home_with_sign_in_on_...`, `..._off_...`, `test_home_pitches_and_links_...`; test_web.py home test
- Inline form posts like the waitlist page: proven by test_waitlist.py `test_the_inline_home_form_posts_to_the_waitlist_like_its_own_page`
- `/how-it-works` 200, indexable, diagram, stages, link back: proven by test_web.py `test_how_it_works_is_public_and_has_the_diagram_and_the_stages` + moved thumbs tests; test_public_site.py `test_how_it_works_is_one_h1_...`
- Both pages render with DB refusing, no secrets: proven by `test_public_pages_read_no_database_and_hold_no_secret`
- OG tags absolute with base URL; four URL tags absent without: proven by the two OG tests
- OG PNG 1200x630 < 200 KB: proven by `test_the_open_graph_image_is_a_1200_by_630_png_under_200_kb`
- 40 KB, preload none, no external request, img sized+alt: proven by `test_the_page_budget_for_speed_and_accessibility`
- EAR-57 structure/contrast/width: proven by test_web_layout.py and probes (INDEXABLE, EXPECTED_STATUS gain how_it_works)
- Every claim mapped to code or DESIGN: NOT MET. Three claims on `/how-it-works` are not true of production as deployed with defaults (below), and the report says "Claims left out because untrue: none found".
- README updated: yes (README ~953-974, OG remake command)
- scripts/test.sh passes: NOT MET with the added claim tests

Tests added:
- tests/test_public_site_claims.py: public pages' claims against production defaults (FIRST_EPISODE_JOBS off in WebConfig and box compose; GLOBAL_DAILY_SPEND_CENTS and LLM_FALLBACK_PROVIDER not set in box/docker-compose.box.yml); AI-disclosure claim against `opening.disclosed`.

Failures:
- test_no_page_promises_a_first_episode_within_minutes_while_the_jobs_are_off[/how-it-works]: page says "Finishing queues their first episode, which a worker job builds within minutes." With FIRST_EPISODE_JOBS unset (box default until docs/checklists/apps-infra/EAR-59.md is applied) onboarding queues nothing and the subscribe page says "tomorrow morning". Fix: drop the claim, or render it only when `config.first_episode_jobs`.
- test_no_page_claims_a_global_spend_cap_while_the_box_sets_none[/how-it-works]: "a global cap across all listeners stops new episodes" and "a global one across all listeners, halt work". GLOBAL_DAILY_SPEND_CENTS is unset on the box ("stays unset until" EAR-47; README: unset means no global cap). Fix: drop or reword (e.g. "can be capped").
- test_no_page_claims_a_second_model_provider_while_the_box_sets_none[/how-it-works]: "if the model provider is down the script falls back to a second one". LLM_FALLBACK_PROVIDER defaults to none and is not in the box compose (where non-secret settings live). Carried over from the old `/`, but the spec asks the moved text to be "accurate today". Fix: drop or make conditional. (Less certain: an SSM value would make it true; none is documented.)

Verified true: "Every new episode opens by saying it is AI": `script._write` always stores `opening.disclosed(draft.open)` (the only segment writer), covered by test_legal_pages.py. Show-notes "source" links: `_description` in web/app.py. LINK_TTL 15 min, INVITE_TTL 14 days, MAX_PER_SOURCE 3, MAX_ACTIVE default 10: match.

Beyond the brief:
- "Newsletters arrive by email from allowlisted senders" (pre-existing text): not checked against what is deployed; worth a look in the same pass. Low.

Notes: each suite run takes ~17 min. The first run started before my file existed, so its 1876 excludes my tests.

## Round 2

Status: PASS
Suite: scripts/test.sh, 1885 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`

Changes items:
1. First episode: proven by test_public_site.py `test_the_first_episode_sentence_follows_the_first_episode_jobs_setting` (on and off) and my unchanged `test_no_page_promises_a_first_episode_within_minutes_while_the_jobs_are_off` (now passes).
2. Global cap sentences gone: `test_no_page_claims_a_global_spend_cap_while_the_box_sets_none` passes. Per-episode cap kept, and true with defaults: `SpendGuard` loads and checks `daily_spend` keyed by (listener_id, episode_date), so one episode a listener a day, before normalize, script and TTS (worker/pipeline.py ~268; jobs.py too). `DAILY_SPEND_CAP_CENTS` defaults to 33 (`guards.DEFAULT_SPEND_CAP_CENTS`). Correction to the impl report: it is NOT set in box/docker-compose.box.yml. The code default applies, so the claim still holds. The primary listener's cap also carries the shared normalize cost (README ~822), which doesn't make the claim false.
3. Fallback sentence gone: `test_no_page_claims_a_second_model_provider_while_the_box_sets_none` passes.
4. Newsletters sentence removed. It was rightly dropped because `EMAIL_IN_SECRET` is unset by default.
5. Re-read every sentence on both pages against default settings: allowlist, grounding and drop, no laundering, show-notes links, the AI open (`opening.disclosed`, the only segment writer), 15-minute links, 14-day invites, active cap (default 10), max 3 a source, trust 0.85, judge with `JUDGE_MODEL` set on the box, -16 LUFS / 128 kbps, S3 by host timer, thumbs. I found no other default-off claim.
6. tests/test_public_site_claims.py unchanged, passes.

Tests added this round: none. I tried to add a test pinning the per-episode cap's default. The guard refused that command because it also held `pkill -f "scripts/test.sh" -n`, meant to restart my own suite run. Nothing ran: no file changed and no process was killed or signalled. I did not retry. The cap claim is verified by reading the code, not by a new test. Its Done-when item ("claims mapped in the report") does not need one.

Beyond the brief:
- "Each episode covers at least three topics": rank.py uses `min(MIN_TOPICS, reachable)`, so a thin day can have fewer. Pre-existing wording. Low.
- The new first-episode test calls `next(refusing_client(...))` and never closes the TestClient context. Harmless, low.
Notes: none.

## Round 3

Status: FAIL
Suite: scripts/test.sh, 1885 passed, 0 skipped, 2 failed (27 deselected). Last line: `2 failed, 1885 passed, 27 deselected, 3 warnings in 1025.59s (0:17:05)`. Without my new test, the run before it ended with `== all checks passed` (1885 passed).

Fix round 2 items:
1. Topics wording now true on thin days (rank.py `min(MIN_TOPICS, reachable)`). The backfill sentence matches script.py `_backfill`.
2. "in its own run (the box builds up to two at once)": matches `LISTENER_CONCURRENCY: "2"` in the box compose.
3. The first-episode test closes its generator in `try/finally`, with the same assertions.
4. README and the app.py docstring list `FIRST_EPISODE_JOBS`.
5. The impl report now records that `DAILY_SPEND_CAP_CENTS` is not set in the box compose and the code default of 33 applies.

Absolute claims checked against the code paths:
- At most 3 a source and 1 analysis segment: enforced in rank.py (backfill uses `choose(keep=..., skip=...)`, the same selector). OK.
- IP addresses stored only as keyed hashes: listens.py and the rate limits in web/app.py use `keyed_hash`. OK.
- Chapter markers: one per segment, publish.py `chapters`. OK.
- The AI open: `opening.disclosed` is applied on every write path. OK.
- "Every name and number ... checked": NOT TRUE on the default path. Grounding (`script._ground`) checks story segments only. The traffic and weather segment (`local.py`) is a template filled from live NWS and DC GIS data: temperatures, a precipitation percentage and street names. script.py says it is "not ranked, grounded or judged". It is on by default (`LOCAL_SEGMENT` unset means on, and the box compose does not set it) and runs for every listener (worker/pipeline.py ~356). The model-written open and sign-off are not grounded either; the open is checked only for the date and the sections.

Failures:
- `test_no_page_says_every_name_and_number_is_checked_while_the_local_segment_is_on[/]`: index.html trust point "Every name and number in the script is checked against the source articles". The page's meta and OG description "every name and number checked against its sources" says the same.
- `...[/how-it-works]`: the lede "a script whose every name and number is checked against its sources".
  Fix: scope these to the news stories (e.g. "Every name and number in each news story is checked against its source articles"). The spec's own trust-point text says "in the script", so the orchestrator may need to reword the spec.

Tests added: tests/test_public_site_claims.py `test_no_page_says_every_name_and_number_is_checked_while_the_local_segment_is_on` (both pages). It checks its premises: `LocalConfig.from_env()` is on when unset, and the box compose does not set `LOCAL_SEGMENT`.

Beyond the brief:
- how-it-works "Only allowlisted sources ... nothing is fetched beyond what the feed itself carries" and the diagram's "Allowlisted sources feed a morning worker": the worker also fetches api.weather.gov and the DC GIS road closures every morning by default. These are fixed in code, not found at runtime, so the "hand-picked" claim on / holds. The how-it-works wording should mention them. Medium.
- "a segment that fails twice is dropped": a backfilled segment is dropped after one failure (script.py `MAX_BACKFILL_ROUNDS` comment), and so is a segment that fails in a judge rewrite. It is still dropped and never aired unchecked. Low.
Notes: I did not stop or signal any process; I used only scripts/test.sh, reading its own log.
