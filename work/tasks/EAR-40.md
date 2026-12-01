# EAR-40: Sign audio and chapter URLs so an episode cannot be fetched by guessing its id

Story: https://www.notion.so/429074d920fe8146b632d75c5368b110
Depends on: none

## Goal
Episode ids are sequential and `/audio/<id>.mp3` and `/chapters/<id>.json` only check that the
episode is published, so another listener's episodes are one guess away. With `MEDIA_SIGNING_KEY`
set, both routes require an HMAC signature of the listener and episode, and everything that links to
them signs the link.

## Context to read
- `docs/specs/media-urls.md`: the contract (setting, signature, routes, emitters). Follow it.
- `docs/DESIGN.md` §8 (RSS feed, audio) and §12 (security).
- `src/earbrief/web/app.py`: config loading (around line 200, `LISTEN_SALT` is the pattern for an
  optional secret and its startup warning), `build_feed` enclosure and `podcast:chapters` (around
  line 484), the `audio` route (around line 1112) and `chapters_json` (around line 1137), and the
  `/listen` and `/feedback` routes and their templates.
- `tests/test_audio_range.py`, `tests/test_web.py`, `tests/test_player.py`,
  `tests/test_multi_listener.py`: patterns, and the tests that build these URLs today.
- `README.md`, "The web service: feed, audio and admin" and the settings table (around line 770);
  `docs/shared-box.md`, the secrets table (around line 35).

## What to build
- `src/earbrief/web/media.py` with `media_signature` and `signed_media_path` per the spec.
- `MEDIA_SIGNING_KEY` in the app config, default unset. Unset: everything behaves exactly as today
  (no signature required or emitted; `s` ignored) and one startup warning. Set: the two routes
  answer 404 without a valid `s`, and the feed, `/listen` and `/feedback` emit signed URLs.
- The 404 for a bad signature is indistinguishable from the 404 for an unknown id.
- `s` and the key never appear in a log line, a listens row or an error.
- README: describe signing in the web service section and add the setting to the settings table.
  `docs/shared-box.md`: add the secret to its table as optional, pointing to
  `docs/checklists/apps-infra/EAR-40.md` (already written). Do not add it to `deploy-box.sh`'s
  required list.

## Out of scope
- Expiring signatures, key rotation tooling, signing anything else (feed token, feedback form posts),
  changing the guid, the demo sample under `/static`.

## Done when
- [ ] Key set: `/audio/<id>.mp3` (GET and HEAD, with and without `Range`) and `/chapters/<id>.json`
      answer 404 with no `s`, a wrong `s`, and a valid `s` for another episode or another listener;
      with a valid `s` they serve byte-for-byte as before (status, headers, 206 ranges); tests in
      `tests/test_audio_range.py` and `tests/test_web.py`.
- [ ] Key set: the feed's enclosure and `podcast:chapters` URLs carry a valid `s`, and following them
      returns 200/206; guid is unchanged; tests in `tests/test_web.py`.
- [ ] Key set: `/listen/<id>` and `/feedback` emit signed audio and chapters URLs that resolve; test.
- [ ] Rotating a listener's feed token does not change the signed URLs; test.
- [ ] Second listener: their feed's URLs are signed for their listener id; the primary's `s` does not
      open the second listener's episode and vice versa; test (EI-4).
- [ ] Key unset: the existing audio, chapters, feed, player and feedback tests pass unchanged, and an
      unsigned URL serves as today; test that `s` is ignored.
- [ ] Listen logging is unchanged with a signed request, and no log record or listens row contains
      the signature (assert with `caplog` and the listens row); test.
- [ ] The demo sample under `/static` still serves without a signature; test.
- [ ] README and `docs/shared-box.md` updated as above.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
- Add `/earbrief/MEDIA_SIGNING_KEY`, redeploy, and check the feed and players (in
  `docs/checklists/after-merge.md`; commands in `docs/checklists/apps-infra/EAR-40.md`).

## Paid calls
none

## Invariants
- EI-4: one listener's signature never opens another's episode; 404 on failure, as today.
- EI-8: the key and signatures are never logged; constant-time comparison.
- EI-11: with the key unset, feed and audio behave exactly as before; signing code cannot stop the
  morning run (it is web-only).

## Changes
Answers to the implementer's notes (no rebuild needed):
- HEAD: `/audio` is GET-only today (405). Keep it; "GET and HEAD" in Done when means GET only.
- `/feedback` has no audio or chapters link, so nothing to sign; the player fetches no chapters JSON,
  so only its audio source is signed. Both as built.
- The demo-sample check must not be conditional: it must actually fetch a `/static` sample (or the
  test must fail if the page references none).

Fix round 1 (review CHANGES, work/reports/EAR-40-review.md): its findings 2 and 3. README and the
`tests/test_media_urls.py` docstring say GET with and without Range, and HEAD stays 405. Delete the
conditional demo-sample test from `tests/test_media_urls.py`, move the tester's five tests from
`tests/test_media_urls_extra.py` into `tests/test_media_urls.py` unchanged, and delete the `_extra`
file. (Finding 1 and the spec are done by the orchestrator.)
