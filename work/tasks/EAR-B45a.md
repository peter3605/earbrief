# EAR-B45a: Let signed-in forms work in a real browser

Story: EAR-B45 (split off as its own commit, because `main` has the bug too).

## Goal
A plain form post from our own signed-in pages is accepted by the same-origin check; nobody else's is.

## Context to read
- `docs/decisions/0032-null-origin-on-our-own-forms.md`; "Same-origin check" in `docs/specs/account-pages.md`.
- `require_same_origin` in `src/earbrief/web/app.py`; the null-Origin tests in `tests/test_account_pages_probes.py`
  and `tests/test_time_zones_probes.py`.

## What to build
- The rule in 0032, inside `require_same_origin` and its docstring only. Keep the change to that one function,
  so that it can be committed apart from EAR-B45's changes in the same file.
- Tests in a **new file**, `tests/test_same_origin.py`. Do not edit the existing null tests: they send no
  `Sec-Fetch-Site`, and must still get 403.

## Done when
- [ ] Every session-authenticated POST route (enumerate them; include `/feedback` and `/listen` rating by session)
      accepts `Origin: null` + `Sec-Fetch-Site: same-origin`, and the change is really saved for at least topics
      and a rating.
- [ ] `null` with `cross-site`, `same-site`, `none`, an empty value or no header: 403 and no change.
- [ ] A foreign `Origin` with `Sec-Fetch-Site: same-origin`: 403.
- [ ] No `Origin`: allowed, as before. Token-authenticated POSTs unchanged.
- [ ] In headless Chrome, with `PUBLIC_BASE_URL` set to the local address: saving topics, adding or switching a
      rule, and EAR-B45's no-script rating on `/account` all succeed. Say how in the report.
- [ ] `scripts/test.sh` on the new file, the two files above, `test_account_pages.py` and `test_today_page.py` passes
      (one to three files a run, in the foreground). Add the new file to `tests/durations.json`, then run
      `tests/test_shards.py`.

## Out of scope
The referrer policy, cookies, any other check. No migration, dependency or paid call.
