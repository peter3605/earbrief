# EAR-57 test report

Status: PASS
Suite: scripts/test.sh, 1644 passed, 0 skipped, 0 failed (27 deselected as before). Last line: `== all checks passed`

Done when:
- base.html and css served as text/css: proven by test_stylesheet_is_served_as_css
- every page extends base, has no style, lang, viewport, no-referrer, one h1: proven by test_page_structure, which covers all 16 pages: index, privacy, terms, signin, signin_sent, signin_confirm, signin_notice, waitlist, waitlist_error, waitlist_done, account, feedback, player, admin, metrics and setup. That each one is the intended page is proven by my test_each_page_is_rendered_with_its_intended_status_and_content: account is 200 with the session, signin_notice 404, waitlist_error 400, and the rest 200 with their real content.
- labels, link and button text, alt: proven by test_page_structure for text and alt. Labels are proven only by my test_every_control_has_its_own_label, because the implementer's label check is weak (see below).
- noindex except /, /privacy, /terms: proven by test_page_structure (mutation-proved)
- contrast light and dark: proven by test_contrast_pairs_meet_wcag. My test_no_scoped_block_overrides_a_contrast_checked_token proves that no page-scoped block (such as `.page--metrics`) redefines a checked token, which the `:root`-only parser would miss.
- /setup plain words: proven by test_setup_plain_words_outside_model_detail
- 404 for wrong or missing credentials: the guards in app.py are unchanged. Existing tests pass unchanged: test_admin_auth, test_metrics (missing, empty, wrong), test_cold_start (/setup), test_preferences (/feedback), test_player (/listen), test_accounts (/account).
- escaping: titles are covered by test_hostile_text_stays_escaped. A hostile title and a hostile rule on each of /feedback and /listen are covered by my test_hostile_titles_and_rules_are_escaped_on_feedback_and_player. The waitlist email on /admin is covered by test_waitlist_probes.
- width ≤343px, tables wrapped: proven by test_no_fixed_width_over_343px, and by test_page_structure for wrapped tables (the unwrap mutation was caught on admin and setup)
- render script leaves the database unchanged: proven by my test_render_script_leaves_the_database_unchanged (row counts of every public table, plus topics and listeners rows, before and after). A manual run wrote 16 pages and static/earbrief.css.
- README note and test command: present

Mutation probes: I fed mutated copies of the real rendered pages to test_page_structure on signin, waitlist, admin, setup, account and feedback; no template was edited. It failed as it should for an added `<style>`, a `style=`, a second h1, dropped noindex, dropped lang, dropped no-referrer, an empty link, an img without alt and an unwrapped table. One mutation was not caught: removing the email label on /waitlist.

Tests added:
- tests/test_web_layout_probes.py: page status and content; a strict per-control label check plus a test that this check can fail; hostile title and rule escaped on /feedback and /listen; a database snapshot around render; no scoped token overrides.

Failures: none. My probes failed twice on the way, both from my own test mistakes, not the app: invite_next invites waiting.one, and my regex did not strip a CSS comment. Both are fixed.

Findings for the implementer (test quality in tests/test_web_layout.py, left unchanged):
- The label check passes every control once `any(page.wrapped)` is true. On /waitlist the email field's label can be removed and the test still passes. `wrapped_in_label()` is never used.
- In test_contrast_pairs_meet_wcag, the `for ui in ("rule", "control")` loop checks only control, so the rule branch is dead code.
- test_hostile_text_stays_escaped asserts the escaped form on `any` page and injects story titles only.
Beyond the brief (minor): the chart fills under `.page--metrics` are not text. The page's text uses --muted, which is checked. In light mode several fills are under 3:1 against --bg (WCAG 1.4.11): series-2 2.76, good 2.90, serious 2.36, none 1.60. The values were moved unchanged from the old metrics.html, and no test checks them.
Notes: the suite takes about 11 minutes. My run 2 failed ruff (a long line in my file), which is fixed.

## Round 2 (after fix round 1)

Status: PASS
Suite: scripts/test.sh, 1644 passed, 0 skipped, 0 failed (27 deselected as before). Last line: `== all checks passed`

Changes items:
1. `summary` is no longer flex: `cursor: pointer; font-weight: 600; padding: .6rem 0; min-height: 44px` (earbrief.css:252). Done.
2. `body` has `overflow-wrap: anywhere` (earbrief.css:60). Done.
3. tests/test_web_layout.py: `Page.controls` records `(attrs, inside_label)` per control and test_page_structure asserts each one. `any(page.wrapped)`, `wrapped_in_label`, the empty img branch (now asserts `alt`) and the `rule` loop are gone. README command runs both layout test files. Done.
   Mutation check (scratch script calling test_page_structure on the rendered /waitlist, no file in the repo changed): removing the email field's label, which round 1 missed, now fails with `('waitlist', {'id': 'email', ...})`. Unwrapping one topic checkbox also fails. The unmutated page passes.
4. `_public.html` comment now says no-referrer protects tokens. render-pages.py: `RENDER_ANY_DB` and `import os` removed, `hide_parameters=True` on the engine, `seed(conn)` takes no `audio_dir` (the `audio_dir=` left is WebConfig's, which is needed). `.status` rule removed (`.player-status` remains, used by the player). Done.

Done when: unchanged from round 1; every item is still proven by the tests listed above, and the label item is now also proven by test_page_structure itself.
Tests added: none this round. No existing test file changed (both layout test files are new in this task).
Failures: none
Beyond the brief: the metrics chart fills under 3:1 in light mode are still open, as the brief's Changes say (follow-up for Peter).
Notes: this run took 16 minutes.

## Round 3 (after fix round 2)

Status: PASS
Suite: scripts/test.sh, 1646 passed, 0 skipped, 0 failed (27 deselected as before). Last line: `== all checks passed`

Changes item (fix round 2):
- `.status { font-weight: 600; }` is back in earbrief.css:246. admin.html:60 still uses `class="status"`. Done.
- `table` has `overflow-wrap: normal` (earbrief.css:245). `body` keeps `overflow-wrap: anywhere` (:60) and `.table-wrap` keeps `overflow-x: auto` (:244). Done.
- Nothing else changed: since the round 2 test report, the only file changed outside work/ is src/earbrief/web/static/earbrief.css (checked with find -newer). The other files are the brief, the review report and the impl report.

Done when: unchanged from rounds 1 and 2; every item is still proven by the tests listed there.
Tests added:
- tests/test_web_layout_probes.py: test_episode_status_on_admin_stays_bold (the rendered /admin has `class="status"`, and the `.status` rule is bold) and test_tables_scroll_instead_of_breaking_words (body anywhere, table normal, .table-wrap overflow-x auto). I checked a mutated copy of the CSS in a scratch script: with `.status` removed the first test fails, and with the table rule removed the second fails.
Failures: none
Beyond the brief: the metrics chart fills under 3:1 in light mode are still open (a follow-up for Peter, as the brief's Changes say).
Notes: this run took 13.6 minutes. I stopped the first round 3 run early to add the two tests, then ran the suite again in full.
