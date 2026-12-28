# EAR-B47 test report
Status: PASS (round 3, after fix round 2; round 1 was FAIL on the word "rule", round 2 PASS)
Suite: scripts/test.sh, narrowed, round 3: 370 passed, 0 skipped, 0 failed. Last line of the final run: `== all checks passed`
- Round 3: remaining pages + probes + legal pages 154 passed; web layout + probes + public site claims 216 passed
- Round 2 (424 passed): remaining pages + probes + why: 118 passed; web layout + probes + hidden items: 187 passed; preferences + player + web: 119 passed
- Not the full suite; CI on the pushed commit stands in for it. Round 1's other neighbour groups were not rerun.

Fix round 1:
- (1) `RULE_SENTENCE` reworded, spec and decision 0020 match: the 3 probes that failed in round 1 pass unchanged
- (2) Renderer seeds a story with `detail.rules` > 0: proven by test_the_word_test_sees_the_reason_for_an_asked_for_story
- (3) GET /feedback uses the injected clock: proven by test_feedback_dates_a_remark_against_the_injected_clock

Fix round 2 (review), only what it changed:
- Reading layout on /privacy and /terms: test_a_reading_page_takes_the_reading_column needs the class on `<main>`. Chrome: both
  have how-it-works' 560px column at 1280, same h1, h2 and spacing; no sideways scroll at 320, 375 or 1280
- Legal text: the diff against HEAD is the class line and the "feed" term (3 places); the fixture test passes
- Section colour and label: test_a_feedback_story_card_takes_its_sections_colour_and_label wants all three exact pairs, so it
  fails if `section` is dropped (by reading; I did not break the code to see it)
- `_copy_script.html` comment names `_app_rows.html`, which has the ids it uses; no `_feed_link.html` left in src, docs, tests

Done when (round 2):
- New system, meaning unchanged, no JavaScript: proven by test_remaining_pages.py, test_web_layout*.py, my live-state probes
- Admin readable in light and dark: tokens by test_web_layout.py; appearance from the orchestrator's look, not checked by me
- No "feed", "RSS" or "rule": proven by the word test (34 pages) and my probes. I also grepped the multi-word strings in
  src/earbrief and every listener template: none left. `/setup` still says "rules" in two messages; it is admin-guarded and the
  spec exempts it
- axe-core: the orchestrator's part, not judged
- Home intro's last word: measured by me in headless Chrome, no test. Last line is "episode to your podcast app." at 1024 and
  "podcast app." at 1280 and 1440
- No sideways scroll: measured by me, no test. None on 41 rendered pages at 320, 375 and 1280
- 44px: measured by me at 375 on buttons, fields and disclosures, not on plain links. Only checkboxes and radios are smaller; the
  topic ones sit in a card-sized label, the rest are on the parts sheet
- Focus in both modes: CSS rules and the Chrome looks; I did not tab through the pages

Tests added: none this round. tests/test_remaining_pages_probes.py (round 1) is unchanged by the fix
Failures: none
Beyond the brief: none
Notes: earbrief.css's "a block per story" comment still sits above the `#say` rule (the reviewer's optional note)
