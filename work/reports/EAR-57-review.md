# EAR-57 review report

Verdict: CHANGES
Summary: A clean move of 16 pages onto `base.html` (or the thin `_public.html`) and one stylesheet. Guards are untouched, autoescaping holds, and page text is unchanged apart from the `/setup` plain words and status roles. The tokens pass AA. Three small should-fix items: two in the CSS and one in the tests. None is a blocker.

Findings:
- [Should fix] src/earbrief/web/static/earbrief.css (`summary { ... display: flex ... }`): with `display: flex`, Chrome and Firefox no longer draw the disclosure triangle, so "Model detail" on /setup and "Daily numbers" on /admin/metrics look like plain bold text rather than something you can open. Fix: remove `display: flex; align-items: center;` from `summary` and keep the default `display: list-item`. Keep the 44px target with padding, e.g. `summary { cursor: pointer; font-weight: 600; padding: .6rem 0; min-height: 44px; }`. Alternatively keep flex and add a `summary::before` marker that turns on `details[open]`.
- [Should fix] src/earbrief/web/static/earbrief.css (`body`): no rule breaks long unbroken strings. A listener's typed rule with a pasted URL (`.said` on /feedback), a long email on /account, or a long interest on /setup pushes the page wider than 375px and makes it scroll sideways. That is exactly what the after-merge phone check looks for. Fix: add `overflow-wrap: anywhere;` to `body`. This also lets flex children such as `.page--player .seek span` shrink.
- [Should fix] tests/test_web_layout.py:208: `or any(page.wrapped)` passes every control once any control on the page sits inside a label. `wrapped_in_label()` (line 101) and `if tag == "img": pass` are dead code. The `for ui in ("rule", "control")` loop (line 256) checks only `control`. The strict versions are in tests/test_web_layout_probes.py, but the README's command for this area (`uv run pytest tests/test_web_layout.py`) does not run that file. Fix: in `Page`, record `(attrs, label_depth > 0)` per control and assert per control, as `Controls`/`unlabelled()` in the probes file do. Delete `wrapped_in_label`, the empty img branch and the dead `rule` loop (assert `control` against `bg` directly). Change the README command to `uv run pytest tests/test_web_layout.py tests/test_web_layout_probes.py`.
- [Note] Tester's metrics finding (chart fills under 3:1 in light mode: series-2 2.76, good 2.90, serious 2.36, none 1.60): do not fix in this task. The values are carried over unchanged, the spec's Contrast list covers text pairs only, and recolouring the charts is a design choice outside the brief. Each fill also has a text legend and a `<title>`. Worth a small follow-up story.
- [Note] Tester's test-quality finding: fix it in this task (the finding above). The tests are new in this change, so tightening them is not "weakening an existing test".
- [Note] src/earbrief/web/templates/_public.html: fits the spec (the wordmark links to / on public pages only, and the account page extends base directly). Its comment's reason is not accurate: private pages still link to /privacy and /terms through the footer, and `no-referrer` is the actual protection. Consider rewording it.
- [Note] src/earbrief/web/templates/setup.html:43: the heading "Exploration priors" and "· graduated" are still developer words outside "Model detail". The spec's example covers only `Beta(`. Optional: something like "Topics it is trying out".
- [Note] scripts/render-pages.py:203: the `RENDER_ANY_DB` override is not documented, and the engine lacks `hide_parameters=True`. The data is fake, so the risk is low, but document or drop the override. `seed(..., audio_dir)` is unused.
- [Note] earbrief.css: `.status { font-weight: 600; }` no longer has a user after admin moved to `.notice--ok`. `app.py:arm_signal` is presentation, so keeping it beside `setup_context` is acceptable.
- [Note] 375px read of the CSS: no fixed width over 343px. Only `max-width` uses rem over that (`.page`, `.diagram`). Every table on admin, metrics and setup is in `.table-wrap`. The header and nav wrap. Thumbs and seek rows fit (2x44px plus a flexible seek). Apart from the two CSS findings above, nothing else would break the layout.
- [Note] Content parity: index, privacy, terms, signin*, waitlist*, account, feedback, player and metrics render the same text and scripts. The changes are wrappers, classes, `role="status"` on success and info notices, and `.status` renamed to `.player-status`; the player script selects by id, so the rename is safe. /setup's visible arm table now shows plain words with the raw numbers in "Model detail", as the spec asks.

Invariants checked: EI-4 (no guard changed; app.py adds only `arm_signal`), EI-5 (base, _public and the CSS read nothing; index unchanged), EI-8 (no-referrer on every page, no token printed by the render script, no `|safe` added), EI-3, EI-10 (no migration), EI-11 (no setting): all hold
For the orchestrator: file a follow-up for the metrics chart fills against WCAG 1.4.11 in light mode. The spec's Contrast section could also list non-text UI pairs (`--control` on `--bg` is checked but not named there).

## Round 2

Verdict: PASS
Summary: All three round-1 should-fix items and the in-passing items are resolved as the brief's Changes list them. The fix added nothing risky. It did expose one mistake in my round-1 advice (the `.status` rule), which is now one should-fix.

Round-1 items:
- `summary` flex: fixed (earbrief.css:252, default `list-item`, so the triangle shows; padding plus `min-height: 44px`).
- `overflow-wrap`: fixed (earbrief.css:60, on `body`).
- Label check: fixed. tests/test_web_layout.py:52,74,189-191 records `(attrs, inside_label)` per control and asserts each one. `wrapped_in_label`, the empty img branch (it now asserts `alt`) and the `rule` loop are gone. README:762 runs both layout files. The tester's /waitlist mutation now fails as it should.
- In passing: the `_public.html` comment is accurate. render-pages.py has no `RENDER_ANY_DB` and no `os`, has `hide_parameters=True` (line 173), and `seed(conn)` has no `audio_dir`.

New findings:
- [Should fix] src/earbrief/web/static/earbrief.css: removing `.status { font-weight: 600; }` was my round-1 error. The rule still has a user: admin.html:60 `<span class="status">{{ episode.status }}</span>`. The old admin page showed the episode status in bold, and now it is plain. tests/test_admin_auth.py:149 pins that exact markup, so keep the class. Fix: put back `.status { font-weight: 600; }` under "Cards, tables, disclosures", next to `th { font-weight: 600; }`.
- [Note] earbrief.css:60 with :244-246: `overflow-wrap: anywhere` also lowers the min-content width of table cells. On a 375px phone, tables in `.table-wrap` may squeeze and break dates or numbers mid-word instead of scrolling. With five columns or fewer this is minor. If the phone check shows it, add `table { overflow-wrap: normal; }`; cells then scroll inside `.table-wrap` as the spec intends.

Invariants checked: EI-4 (no guard or route changed in this round), EI-5, EI-8 (`hide_parameters` added, no token logged), EI-10, EI-11: all hold
For the orchestrator: restore the one-line `.status` rule before committing (one should-fix does not block). The metrics chart-fill follow-up from round 1 still stands.

## Round 3

Verdict: PASS
Summary: Fix round 2 does exactly what the brief's last Changes item asks and nothing more. The CSS is two lines, and the two new probe tests pin both lines.

Earlier items:
- [Should fix, round 2] `.status` bold: fixed. earbrief.css:246 `.status { font-weight: 600; }`, which admin.html:60 uses.
- [Note, round 2] tables breaking mid-word: fixed. earbrief.css:245 `table { ... overflow-wrap: normal; }`. All 9 tables (admin x2, setup x2, metrics x5) sit inside `.table-wrap` (`overflow-x: auto`), so a long unbroken cell such as an email in the waitlist table scrolls inside the wrapper and does not widen the page. Body keeps `overflow-wrap: anywhere` for prose.

Tests:
- tests/test_web_layout_probes.py:226 checks that the rendered /admin has `class="status"` and that the `.status` rule is bold. It fails if either the markup or the rule goes.
- tests/test_web_layout_probes.py:234 checks body `anywhere`, table `normal` and `.table-wrap` `overflow-x: auto`. `css_rules()` matches exact selectors, so it does not catch a table later reset under a compound selector. That is acceptable for a guard on one line. The tester confirmed both tests fail on mutated CSS.

Findings:
- [Note] earbrief.css:246: `.status` sits between `table` and `th, td`, while round 2 suggested putting it next to `th`. It is in the same section, so this is cosmetic only.

Invariants checked: EI-4, EI-5, EI-8, EI-10, EI-11 (CSS and tests only; no route, query, template logic or setting changed this round): all hold
For the orchestrator: none. The metrics chart-fill follow-up from round 1 still stands.
