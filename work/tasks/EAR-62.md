# EAR-62: Draft the privacy policy and terms, and say in every episode that it is AI-generated

Story: https://www.notion.so/429074d920fe8147b286d82ce381f92b
Depends on: EAR-43

## Goal
Public draft `/privacy` and `/terms` pages, linked from every page, that describe exactly what
Earbrief stores and who it goes to; and every new episode's open says it is written and read by AI.

## Context to read
- `docs/specs/legal-pages.md`: the contract (routes, footer, setting, required claims, disclosure).
  Follow it exactly.
- `docs/specs/episode-structure.md`, "The open": where the disclosure sits relative to the check.
- `src/earbrief/web/app.py`: how routes render templates and read config (`/`, `/setup`); config
  loading for a new non-secret setting (follow an existing optional one, e.g. `LISTEN_SALT`'s
  handling, and the config module/README settings table).
- `src/earbrief/web/templates/*.html`: the six existing pages; `index.html`'s footer (~246).
- `src/earbrief/opening.py` (`TEMPLATE`, `check`); `src/earbrief/script.py` `_write` (~750-790, where
  the open row is built), `_checked_open`, the reframe path and `FALLBACK_OPEN`.
- Tests: `tests/test_web.py` `client_for`; `tests/test_episode_structure.py`, `tests/test_opening.py`,
  `tests/test_player.py`; `tests/test_script_regression.py` (replay keys).
- `README.md`: the settings table and the web pages section.
- `docs/invariants.md` EI-5, EI-6, EI-8, EI-11.

## What to build
- `/privacy` and `/terms` routes and templates per the spec, with the draft notice and "Last updated".
  Write the text yourself from the spec's tables; short (each page reads in about two minutes),
  plain English, second person. Every factual claim must be one in the spec's table or checked by
  you against the code; list any extra claim and its evidence in your report.
- `_footer.html` included by all eight pages.
- `LEGAL_CONTACT_EMAIL` setting, default unset, per the spec; HTML-escaped where shown.
- `opening.AI_DISCLOSURE` and its addition to the open row in `_write`, exactly once, after the judge.
- README: the two routes, the setting, and one line on the disclosure in the episode-structure part.

## Out of scope
- Sign-up form, accounts, account deletion, the shared layout (EAR-54, 55, 57, 60).
- Any change to prompts, the open's check, the judge payload, recorded replies.
- DESIGN.md. Final legal wording, governing law, liability caps (Peter, EAR-63).
- A Markdown renderer or any new dependency.

## Done when
- [ ] `GET /privacy` and `GET /terms` return 200 with no credential, show the draft notice, and
      contain each required claim from the spec's tables (one assertion per claim, by a distinctive
      phrase); test.
- [ ] With `LEGAL_CONTACT_EMAIL` unset, both pages show the placeholder sentence; set, they show the
      address, escaped (a value with `<` renders as text); test.
- [ ] Every HTML page (`/`, `/feedback`, `/listen/<name>`, `/setup`, `/admin`, `/admin/metrics`,
      `/privacy`, `/terms`, each with its valid credential) has links to `/privacy` and `/terms`;
      test.
- [ ] The legal pages read no listener data: rendering them with a database that has two listeners'
      preferences, ratings and episodes runs no per-listener query, or contains none of that data
      (choose the provable one); test.
- [ ] A fake-provider run writes an open segment that starts with `AI_DISCLOSURE` followed by the
      model's open; with a failing model open, it starts with `AI_DISCLOSURE` then the fallback
      template; test.
- [ ] Rerunning the same date, and the reframe path, leave the disclosure in the open exactly once;
      test.
- [ ] The judge payload and the script prompt do not contain `AI_DISCLOSURE`; `test_script_regression`
      passes on the existing recorded replies, unchanged; test.
- [ ] README updated (routes, setting, disclosure).
- [ ] Existing tests pass. An expected value may change only where it is the text of a newly written
      open segment (it now starts with the disclosure); list each such change in your report.
      `scripts/test.sh` passes.

## After merge (Peter)
In `docs/checklists/after-merge.md` (EAR-62 entries): `LEGAL_CONTACT_EMAIL`, RDS and weekly backup
retention, the Caddy log change (`docs/checklists/apps-infra/EAR-62.md`), and the live pages and
disclosure. Not for the implementer.

## Paid calls
none: the disclosure is added after the judge; no prompt or payload changes.

## Invariants
- EI-5: the legal pages render from templates and config only.
- EI-6: the disclosure appears once, on every rerun.
- EI-8: the pages show no secret; the contact address is config, escaped.
- EI-11: with `LEGAL_CONTACT_EMAIL` unset the pages render with the placeholder; if the disclosure
  code fails, the open must still publish (it is a string join on a constant; no new failure path).

## Changes
Fix round 1 (tester FAIL, work/reports/EAR-62-test.md).
- Access logs: implement `docs/specs/legal-pages.md`, "Access logs (EI-8)". Tests: a request to
  `/feed.xml?t=<token>` (and one with `s=`, and from a forwarded client address) produces an access
  log record whose formatted message contains neither the token, the signature nor the address, and
  still contains the path and status; the filter is installed when the app starts the way the box
  starts it (`python -m earbrief.web` or whatever `box/` runs). Keep every existing redaction test.
- Privacy page: add the new table row (forwarded newsletter text goes to OpenAI); say "every new
  episode" (episodes written before this change are unchanged); add an assertion for the new claim.
- README: point the disclosure line at the test file that exists.
- Run `scripts/test.sh` to completion.

Fix round 2 (tester FAIL, work/reports/EAR-62-test.md, Round 2). The last fix round.
- `/privacy`: the bullet saying OpenAI does not receive your email address must not contradict the
  forwarded-newsletter bullet: qualify it ("except where it appears in a newsletter you forward" or
  equivalent). Add an assertion that the page carries the qualifier.
- Access-log filter: redact a credential parameter by its decoded name, so `?%74=<token>` is logged
  as `REDACTED` too (whatever spelling the app accepts as `t` or `s`); test.
- Not for the implementer: the shared Caddy's log is an apps-infra change, written by the
  orchestrator in `docs/checklists/apps-infra/EAR-62.md`.
- Run `scripts/test.sh` to completion.

Resumed 2026-12-02 (second run; Peter unblocked it, BLOCKED.md "EAR-62: Privacy policy ..."). Stash
f3dfa49 is applied on top of EAR-62a (commit 5d1dd25), which already committed the access-log
redaction (spec `docs/specs/access-logs.md`, tests `tests/test_access_log.py`). The spec
`docs/specs/legal-pages.md` changed: "Access logs" now points to that spec, the backup row states no
period, and `LEGAL_CONTACT_EMAIL` has no default address.
- **Merge conflict.** `src/earbrief/web/media.py` is unmerged. Resolve it to the committed (EAR-62a)
  version: the stash's access-log code is superseded. Then check that the stash's README text and
  any access-log tests in `tests/test_legal_pages.py` agree with `docs/specs/access-logs.md` and pass
  against the committed filter. Do not delete a test: if one checks something the spec does not
  promise, stop and report it.
- **Format.** Run `uv run ruff format` on the files this task touches, so `ruff format --check` passes.
- **Split the one assertion.** In `test_the_privacy_page_makes_each_required_claim`, the `openai not`
  case asserts "does not receive your email address or your ratings". Split it into two phrases,
  "does not receive your email address" and "or your ratings", keeping both claims.
- **Backups.** `/privacy` states no retention period: say database backups are kept for a limited
  time and then deleted, with no number of days or weeks. Add an assertion that the page has no
  "14 days" or "weeks" for backups.
- **Contact address.** `LEGAL_CONTACT_EMAIL` stays unset in code and in `box/docker-compose.box.yml`:
  no default address anywhere. Unset, both pages render with the spec's generic line (already the
  case; keep its test).
- **EAR-62a review should-fixes.** In `tests/test_access_log.py`, the test that goes through
  `create_app` asserts `status == 200` for its request; `src/earbrief/web/media.py`'s module
  docstring mentions that it also holds the access-log filter.
- Run `scripts/test.sh` to completion and quote its last line in the report.

Fix round 1 of this run (review CHANGES, work/reports/EAR-62-review.md). The review's blocker (Caddy
logs the token in redirect `Location` headers) is in the orchestrator's apps-infra checklist and is
fixed there; not for the implementer.
- In `tests/test_legal_pages.py`, `test_the_access_log_filter_is_installed_by_the_entry_point`
  clears the `uvicorn.access` filters and never restores them. Save them first and restore them in
  `finally`, as `test_the_web_entry_point_installs_the_filter_before_serving` does. Do not delete or
  weaken the test.
- The privacy page's "Last updated" date: set it to 2026-12-02 (the retention text changed that
  day), in whichever template(s) changed today, and keep the test that checks a fixed date.
- Run `scripts/test.sh` to completion and quote its last line.

