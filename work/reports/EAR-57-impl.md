# EAR-57 implementation report

Status: DONE
Summary: Every page now extends `base.html` (directly, or via the thin `_public.html`) and links the one
stylesheet `/static/earbrief.css` (light/dark tokens, components, `.page--index|player|metrics` rules).
`/setup` shows plain words with raw numbers in a "Model detail" `<details>`. Added the layout tests,
`scripts/render-pages.py` and the README note.

Files changed:
- src/earbrief/web/static/earbrief.css (new): the stylesheet
- src/earbrief/web/templates/base.html, _public.html (new): shell; public layout links the wordmark to /
- src/earbrief/web/templates/_account_base.html (deleted); _footer.html (changed, no style=)
- src/earbrief/web/templates/*.html (changed): index, privacy, terms, signin*, waitlist*, account, feedback, player, admin, metrics, setup moved onto base, inline CSS removed
- src/earbrief/web/app.py (changed): `arm_signal()` plain-language text for /setup arms
- scripts/render-pages.py (new): fake data in a rolled-back transaction; refuses a DB not ending /earbrief_loop
- tests/test_web_layout.py (new): structure, css served, contrast, setup words, escaping, width
- README.md (changed): "Pages and the stylesheet" note with the test command

Done when:
- base.html and css served as text/css: test_stylesheet_is_served_as_css
- extends/links/no style/lang/viewport/no-referrer/one h1, labels, link/button text, alt: test_page_structure (13 pages)
- noindex except /, /privacy, /terms: test_page_structure
- contrast, light and dark: test_contrast_pairs_meet_wcag
- /setup `Beta(` only in Model detail: test_setup_plain_words_outside_model_detail
- access unchanged: existing tests untouched and passing; escaping: test_hostile_text_stays_escaped
- no width over 343px, tables wrapped: test_no_fixed_width_over_343px, test_page_structure (admin, metrics, setup)
- render script: run once, DB rolled back; README: done

Tests: scripts/test.sh, 1638 passed, 0 skipped, 0 failed (27 deselected as before)
Last line of final run: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none (no existing test file was edited)
Data-computed style= list: none (swatch colours and an axis inset became classes)
Render output dir: /private/tmp/claude-501/-Users-peterho-Repos-earbrief-loop/2831be00-3cf3-41c4-9819-b036e193bf7b/scratchpad/pages
Files written: index, privacy, terms, signin, signin_sent, signin_confirm, signin_notice (404 page), waitlist, waitlist_error (400), waitlist_done, account, feedback, player, admin, metrics, setup (.html) and static/earbrief.css
Deviations from the brief: none. Spec note: metrics tokens are scoped to `.page--metrics`, not `:root`, so the contrast test reads the only two `:root` blocks; extra tokens `--control`, `--on-accent`, `--on-danger` were added.
Questions for the orchestrator: none

## Fix round 1

Status: DONE. Did the four items under the brief's Changes:
- `earbrief.css`: `summary` no longer flex (padding .6rem 0, min-height 44px); `body` has `overflow-wrap: anywhere`; unused `.status` rule removed.
- `tests/test_web_layout.py` (new tests only): per-control label check (`Page.controls`), removed `any(page.wrapped)`, `wrapped_in_label`, the empty `img` branch and the dead `rule` loop. README test command now also runs `tests/test_web_layout_probes.py`.
- `_public.html` comment reworded (no-referrer is the token protection). `scripts/render-pages.py`: removed `RENDER_ANY_DB` and the unused `os` import, added `hide_parameters=True`, dropped the unused `audio_dir` argument of `seed`.
- Tests whose expected result changed: none (tightened new tests only).

Last line of final `scripts/test.sh` run: `== all checks passed`

## Fix round 2

Status: DONE. In `earbrief.css`: put back `.status { font-weight: 600; }` (admin.html still uses `class="status"`) and added `overflow-wrap: normal` on `table`, so cells scroll inside `.table-wrap` instead of breaking mid-word. Nothing else changed. No test expectations changed.

Last line of final `scripts/test.sh` run: `== all checks passed`
