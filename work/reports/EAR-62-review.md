# EAR-62 review report

Verdict: PASS
Summary: The code change is right and small. The pages render from templates and one config value. The disclosure is a pure `opening.disclosed()` applied once in `_write`, after the check and the judge, and nothing reads it back. Round 2: the Caddy checklist now removes the redirect `Location` token leak, and the test no longer leaks global logger state.

## Round 1 (CHANGES)

- [Blocker] docs/checklists/apps-infra/EAR-62.md: Caddy logs `resp_headers` by default, so the raw feed or admin token in 303 `Location` headers (app.py `_feedback_redirect`, `_setup_redirect`, `/listen/<name>/rate`) would stay in Caddy's log (EI-8).
- [Should fix] tests/test_legal_pages.py, `test_the_access_log_filter_is_installed_by_the_entry_point`: cleared the `uvicorn.access` filters and never restored them.
- Notes: the `multiple`/`regexp` snippet is correct, Caddy 2.8 or later. Referer cannot leak (`no-referrer`). The access-log tests duplicate `tests/test_access_log.py`. Legal pages are cached for an hour.

## Round 2

Fixed:
- Blocker, fixed: the `fields` block has `resp_headers>Location delete`. The intro names the `Location` leak (feedback, `/listen/<name>/rate`, `/setup`). "Check" now rates a story and confirms the 303 line has no `Location` and no token. The after-merge.md EAR-62 Caddy entry mentions `Location` too.
- Should fix, fixed: the test saves `list(access.filters)` and restores it in `finally` (`access.filters[:] = saved`), the same way as the sibling test. The assertion is evaluated after the restore and is unchanged in strength.
- Date note, done: privacy.html and terms.html both say "Last updated: 2 December 2026". The fixed-date test checks that string on both routes. Moving terms too is the right call: one parametrized test, one draft date. No "1 December" is left in `src/`.

Findings:
- [Note] docs/checklists/apps-infra/EAR-62.md: `resp_headers>Location` is the right field path in Caddy's JSON access log. Deleting it does not change the response the client gets.
- [Note] Still open from round 1 for a later task: move the access-log tests from `tests/test_legal_pages.py` into `tests/test_access_log.py`. That is a move, not a deletion.

Checked again: there is no other change to src/ or tests/ since round 1 beyond these items (the tester says the diff stat is unchanged). `media.py` differs from 5d1dd25 only in its docstring. `LEGAL_CONTACT_EMAIL` has no default anywhere. The tester's last line is `== all checks passed` (1382 passed). I did not rerun the suite. Every change this round is either a test fix or a template date string the tester's run covered.

Invariants checked: EI-1, EI-2, EI-3, EI-5, EI-6, EI-8, EI-9, EI-10, EI-11 all hold (EI-8 holds on the box once Peter applies the apps-infra checklist). EI-4 is not touched.
For the orchestrator: none. Peter still has to apply `docs/checklists/apps-infra/EAR-62.md` before the draft notice comes off (EAR-63). That is already in after-merge.md.
