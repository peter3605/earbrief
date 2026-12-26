# EAR-B41 test report

Status: PASS (round 2, at the end; the rest of this section is round 1, which was FAIL)
Suite: scripts/test.sh narrowed as the brief says, three groups; 314 passed, 0 skipped, 2 failed
- test_web_layout, test_web_layout_probes: 66 passed, 2 failed (both added here; 61 passed before); stopped at `== pytest`
- test_public_site, _claims, test_legal_pages: 120 passed, `== all checks passed`
- test_web, test_account_pages, _probes: 128 passed, `== all checks passed`

Done when:
- 1 tokens: proven by test_every_token_has_the_specs_value_in_light_and_dark, test_no_colour_is_written_outside_the_token_blocks
- 2 contrast: proven by test_contrast_pairs_meet_wcag, test_an_unreadable_new_section_fails_the_contrast_check
- 3 section colours: NOT MET when a section is also a `.card` (Failures). Plain `.section` and
  `.tag.section` are right.
  test_a_section_is_neutral_unless_its_name_is_known passes regardless, because it reads the rules' text and not what the cascade gives.
- 4 component sheet: NOT MET for sections, same cause. Everything else is present and test_page_structure[components] passes.
- 5 pages render, no inline style: proven by test_every_page_renders, test_page_structure
- 6 fonts: proven by test_fonts_are_served_as_woff2_without_a_system_mime_table (without the new
  registration the type is None), test_the_stylesheet_and_fonts_stay_small_and_on_this_site, and
  the new test_no_page_loads_anything_from_another_site
- 7 focus, motion, 44px: proven at stylesheet level by test_focus_motion_and_target_sizes; not measured in a browser

Tests added:
- tests/test_web_layout_probes.py: 7 cases. Which background and text colour the cascade gives a
  section (plain, tag, card, and each one on the sheet), with a check of the helper; no page loads anything from another site (EI-8); the component sheet is not a route.

Failures:
- test_every_section_on_the_sheet_shows_its_colour and
  test_a_section_keeps_its_colour_whatever_shape_it_takes[card] in tests/test_web_layout_probes.py:
  expected background `var(--section-bg, var(--section-none))`, got `var(--surface)`.
  Cause: in earbrief.css `.card` comes after `.section` with equal specificity, so its background
  wins. The seven `section card` blocks in components.html show no section colour. In dark mode
  their text is `#1D1A45` on `#1D1A45`, so it is invisible.
  Needs: a section colour that beats `.card` in earbrief.css (order or specificity).

Beyond the brief:
- `.panel` with `.section` has the same problem (`--stage` wins). The spec never combines them and no
  page does. Low, but the same fix should cover it before EAR-B43 uses section blocks.
Notes: font and licence SHA-256 sums match the implementer's report. No template uses `.section`
yet, so no live page is affected. No browser was used; the cascade result comes from the parsed rules.

## Round 2

Status: PASS
Suite: scripts/test.sh narrowed as the brief says, three foreground runs; 323 passed, 0 skipped, 0 failed
- test_web_layout, _probes: 75 passed, last line `== all checks passed`
- test_public_site, _claims, test_legal_pages: 120 passed, last line `== all checks passed`
- test_web, test_account_pages, _probes: 128 passed, last line `== all checks passed`

Fixes, each also measured in headless Chrome on the rendered pages (375 and 1280):
- Section colour (my 2 failures, look 1): right for every section on the sheet as card and tag, and for world as a panel, light and dark. "Done when" 3 and 4 are now met.
- Look 2: at 375 the headline is 343px wide, controls below; an opened disclosure has its own full line. Player and account.
- Look 3: wordmark and first footer link both start at 64px at 1280, and at 16px at 375.
- Look 4: placeholder is `--muted`, opacity 1, light and dark; the pair is in the contrast test.
- Look 5: no tabular figures outside `time`, `.num` and the metrics headline on the 10 pages measured.
- Look 6: "Sign out" text has the same top and height as the links in its row.
- Look 7: wrapped buttons and panel/card are 12px apart.
"Done when" 1, 2, 5, 6, 7: as in round 1, still passing.

Tests: none weakened (diff against HEAD read; the contrast list contains every old pair, and my round 1
tests are still there, one with a `panel` case added). In a scratch copy of the CSS I undid the fixes for looks 1 to 6 one at a
time; the matching test failed each time. Look 7 has no test. Tests added this round: none.

Beyond the brief:
- /admin at 375 scrolls sideways by 9px (page 384px wide); with HEAD's CSS it did not (at 320 it already
  did). The invite table's `.visually-hidden` "Action" heading is absolutely positioned, so it escapes
  `.table-wrap`. Low: admin only, nothing lost. `.table-wrap { position: relative; }` fixed it in the
  browser. No doc sets a rule for this, so it does not fail the task.
Notes: the new layout tests read CSS text; the browser measurements are not in the suite. Full suite not run (CI covers it).
