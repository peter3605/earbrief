# EAR-62a: Keep client IPs and feed tokens out of the app's access log

Story: https://www.notion.so/42a074d920fe812e83b3da50c0957f06
Depends on: none (split out of EAR-62, whose work is in stash f3dfa49)

## Goal
uvicorn's access log stops recording the client's address and the feed/admin token, as it does in
production today (EI-8). Only this logging fix is taken now, ahead of the rest of EAR-62.

## Context to read
- `docs/specs/access-logs.md`: the contract. Follow it exactly.
- `docs/invariants.md` EI-8.
- `src/earbrief/web/media.py`: `RedactSignature` and `install_log_redaction` (from EAR-40),
  `src/earbrief/web/__main__.py` (the `web` entry point the box runs), `create_app` in
  `src/earbrief/web/app.py`, which already calls `install_log_redaction()`.
- `tests/test_media_urls.py::test_the_access_log_filter_redacts_the_signature`: the existing test.
- **The existing fix in the EAR-62 stash.** Read it, do not apply the stash:
  - `git diff f3dfa49^1 f3dfa49 -- src/earbrief/web/media.py src/earbrief/web/__main__.py`
  - `git show f3dfa49^3:tests/test_legal_pages.py`, the section from "Access logs (EI-8, fix
    round 1)" to the end of the file: five access-log tests and the `_access_line` helper.
  Re-apply only these parts by hand. **Never run `git stash apply`, `pop` or `drop`**: the stash
  stays as it is for EAR-62, which will also carry the legal pages, the footer, the AI disclosure
  and `LEGAL_CONTACT_EMAIL`. None of those belong in this task.
- `README.md`, "The web service: feed, audio and admin": the "Signed media URLs" bullet (it says
  the signature is redacted in uvicorn's access log) and the `FORWARDED_ALLOW_IPS` row.

## What to build
- `media.RedactSignature` (keep the name): client address written as `-`; the value of every `t`
  and `s` query parameter, matched by decoded name, written as `REDACTED`; everything else kept.
  As in the stash's `media.py`.
- `earbrief.web.__main__.main` calls `media.install_log_redaction()` before `uvicorn.run`.
- Tests in a new `tests/test_access_log.py` (with a docstring), taken from the stash's access-log
  tests and adapted so they do not depend on `test_legal_pages.py`. In addition, the story's test:
  one test that builds the app with `create_app` (so the app's own setup installs the filter; the
  test does not install it), with a feed token, an admin token and a media signing key configured,
  makes real requests with `TestClient` to the feed (`t=`), the admin page (`t=` with the admin
  token) and an audio URL (`s=`), each with a client address (e.g. an `X-Forwarded-For`) and, for
  each, emits the record uvicorn would write for that request through the `uvicorn.access` logger
  (TestClient bypasses uvicorn's own access logging, so the stash's `_access_line` approach is
  fine). The captured output contains none of the feed token, the admin token, the signature, or
  the client IP, and does contain the path and status. Use whatever fixtures the existing web tests
  use (`tests/test_web.py`, `tests/test_media_urls.py`, `tests/test_admin_auth.py`).
- Tests that change `uvicorn.access`'s filters or level must restore them, so test order does not
  matter.
- README: say in the "Signed media URLs" bullet, or a bullet of its own next to it, that uvicorn's
  access log writes the client address as `-` and `t=`/`s=` values as `REDACTED` (spec
  `docs/specs/access-logs.md`), with the test command. In the `FORWARDED_ALLOW_IPS` row, note that
  the address is used for hashing in `listen_events` but never written to the access log.

## Out of scope
- Everything else in the EAR-62 stash (legal pages, footer, disclosure, script and judge changes,
  `LEGAL_CONTACT_EMAIL`, specs and checklists).
- Caddy's log (apps-infra, Peter). Any change to application log lines, `listen_events` or
  responses. Changing `FORWARDED_ALLOW_IPS`.

## Done when
- [ ] An access record's client address is `-`, and every `t=`/`s=` value (repeated, and
      percent-encoded names like `%74=`) is `REDACTED`, with other parameters kept: tests on the
      filter.
- [ ] Requests with a feed token, an admin token and a media signature through an app built by
      `create_app`, with a client IP, leave none of the three values or the IP in the access log
      output: test.
- [ ] The `web` entry point has the filter installed before `uvicorn.run` is called: test.
- [ ] `tests/test_media_urls.py::test_the_access_log_filter_redacts_the_signature` passes,
      unchanged.
- [ ] README updated as above.
- [ ] `scripts/test.sh` passes; the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: after deploy, `docker logs` of `earbrief-api` shows
`- - "GET /feed.xml?t=REDACTED ...` lines and no client IPs.

## Paid calls
none

## Invariants
- EI-8: no raw IP or token in a log. This is the point of the task.
- EI-11: no new setting; the filter changes only what is logged, never a response.
- EI-4: nothing new is exposed; listen_events hashing is unchanged.
