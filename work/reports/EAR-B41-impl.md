# EAR-B41 implementation report

Status: DONE
Summary: The spec's tokens, self-hosted Schibsted Grotesk, type, layout and shared parts (switch, section, tag, panel) are in the one stylesheet. No page was rebuilt and no access rule changed. All three test groups end `== all checks passed`.

Files changed:
- src/earbrief/web/static/earbrief.css (changed): tokens, fonts, type, header, footer, components; 22 KB
- src/earbrief/web/static/fonts/ (new): two woff2 files, unmodified, and OFL.txt
- src/earbrief/web/templates/base.html, _favicon.html (changed): `body_class`; ink on signal yellow
- src/earbrief/web/app.py (changed): registers `font/woff2`
- scripts/render-pages.py (changed): copies fonts, writes components.html
- README.md (changed): "Pages and the stylesheet"
- tests/web_layout_support.py (new): token parsing and the spec's contrast list, shared by two test files
- tests/test_web_layout.py, test_web_layout_probes.py, test_public_site.py (changed): below

Font sources (SHA-256):
- https://fonts.gstatic.com/s/schibstedgrotesk/v7/Jqz55SSPQuCQF3t8uOwiUL-taUTtap9GayojdSFO.woff2 (latin) e3b56e90510a84ac0ed465b822e112983eaf58e37436bf769681c31f77b1f3a7
- https://fonts.gstatic.com/s/schibstedgrotesk/v7/Jqz55SSPQuCQF3t8uOwiUL-taUTtap9IayojdSFOd1I.woff2 (latin-ext) f5df746dbc2eccec6d22fdaaa2d253cd6915a30ce9f6ba86138bb6151c7254db
- https://raw.githubusercontent.com/google/fonts/main/ofl/schibstedgrotesk/OFL.txt 3b4f3063b6ac7c1e403e2c4a5e8ef3a58190ff83ed7b15af66511858699139ce

Done when (tests in test_web_layout.py unless said):
- 1: test_every_token_has_the_specs_value_in_light_and_dark, test_no_colour_is_written_outside_the_token_blocks
- 2: test_contrast_pairs_meet_wcag, test_an_unreadable_new_section_fails_the_contrast_check
- 3: test_a_section_is_neutral_unless_its_name_is_known
- 4: test_every_component_is_on_the_sheet, test_page_structure[components], test_switch_shows_state_by_position_and_survives_forced_colours
- 5: test_page_structure, test_every_page_renders, and the public, account and web suites
- 6: test_fonts_are_served_as_woff2_without_a_system_mime_table; test_public_site.py::test_the_stylesheet_and_fonts_stay_small_and_on_this_site
- 7: test_focus_motion_and_target_sizes (reads the CSS; not a browser measurement)

Tests: scripts/test.sh narrowed, three runs: 61, 120 and 128 passed, 0 skipped, 0 failed. Last line of each: `== all checks passed`. render-pages.py ran against the loop database; 27 HTML files, no unbalanced tags or duplicate ids.
Migrations: none
Paid calls: none
Tests whose expected result changed: test_render_script_leaves_the_database_unchanged: the script now also writes `components`, so the page set is compared by name. The scoped-override probe and the contrast test now check more tokens (stronger).
Deviations from the brief:
- The checkbox switch draws its knob with a gradient, since pseudo-elements on inputs are not portable. In forced colours, `forced-color-adjust: none` keeps the token colours.
- `.section` also sets `--section-bg: initial`, so a nested unknown section stays neutral.
- The sheet shows `.button--signal` inside a `.site-footer` block, as there is no other closing-block class.
- Ran `ruff check --fix` and `ruff format` on the changed files to fix import order.
- Note: the existing `role="switch"` buttons on /feedback have no `.switch` class, so they still look like On/Off buttons. A later page story can opt them in. Not looked at in a browser.
Questions for the orchestrator: none

## Fix round 1
Status: DONE. CSS in earbrief.css unless said.
- Tester's 2 failures and look 1 (section colour lost): section rules now come after `.card` and `.panel`. The tester's shape test also covers `panel` now.
- Look 2 (narrow chapter rows): up to 40rem wide the headline has its own line, thumbs and disclosure below. An opened disclosure takes a full line at every width. Row rules apply to `.chapters > li` only, so lists inside a disclosure are no longer flex rows. Closed rows at 1280 are unchanged.
- Look 3 (footer): `.legal-links` now has the header's inner width and padding.
- Look 4 (placeholder): `::placeholder` is `--muted` at opacity 1; a test ties it to the muted-on-surface contrast pair.
- Look 5 (spread full stops): tabular figures only on `time`, `.num` and the metrics headline; `::marker` is normal.
- Look 6 (Sign out): no border, `line-height: 1.5`, the nav form is a flex box, and all items keep 3px for the current-page bar.
- Look 7 (sheet): new `.cluster` class (wrapping row with a gap; no existing class did this) in render-pages.py. The sheet's first chapter also has a disclosure.
- Also fixed: footer link buttons were 44px high, under the spec's 48px.
Tests added: 6 in test_web_layout.py (they read the CSS, not a browser). None weakened.
Looked at in headless Chrome (light and dark, 375 and 1280): player, account, components, admin (1280 only).
Tests: scripts/test.sh narrowed, three runs: 75, 120, 128 passed, 0 skipped, 0 failed. Last line of each: `== all checks passed`
Migrations: none. Paid calls: none. Tests whose expected result changed: none.
Question for the orchestrator: inside numeric cells and times the font still spaces punctuation widely ("0 . 95", "0 : 00"). Kept, as item 5 and the spec ask for tabular figures there; drop them from those too?

## Fix round 2
Status: DONE. Three rules in earbrief.css.
- (a) /admin sideways scroll at 375: `.table-wrap` is `position: relative`, so its hidden heading stays inside it.
- (b) From 48rem `.page--wide` has the 2rem side padding of the header and footer.
- (c) `:is(h1, h2, h3) :is(small, .muted)` is weight 600 with normal tracking (the counts in headings).
Tests (test_web_layout.py; they read the CSS, not a browser): 2 added, and test_the_footer_uses_the_headers_inner_box now covers `.page--wide`. None weakened. Not rechecked in a browser.
Tests: scripts/test.sh tests/test_web_layout.py tests/test_web_layout_probes.py tests/test_public_site.py tests/test_web.py tests/test_account_pages.py, one run: 207 passed, 0 skipped, 0 failed. Last line: `== all checks passed`
Migrations: none. Paid calls: none. Tests whose expected result changed: none.
