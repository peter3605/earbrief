# EAR-40 review report

Verdict: PASS
Summary: `media.py` follows the spec. It computes a 128-bit HMAC over `media:<listener>:<episode>` and checks it with `hmac.compare_digest`. Both routes recompute the signature from the episode's own `listener_id` and refuse with the same 404 as an unknown id. Signed URLs are emitted only when the key is set, and uvicorn's access log has `s` redacted. Round 1 asked for changes over three doc and test defects. All three are fixed, and the source has not changed since round 1.

## Round 1 (CHANGES): three Should fix findings, all now fixed
- Fixed: docs/checklists/after-merge.md:15. The after-merge check now uses a GET that prints only the status (`curl -s -o /dev/null -w '%{http_code}\n'`). It expects 404 without `s` and 200 with the feed's `?s=…`, so it can fail.
- Fixed: README.md:658 now reads "(GET, with or without Range; HEAD is not routed)". The docstring of tests/test_media_urls.py:6 now reads "(GET with and without Range; HEAD stays 405)". docs/specs/media-urls.md:29 now says GET only.
- Fixed: the conditional demo-sample test is gone. The tester's five tests are at the end of tests/test_media_urls.py, and the `_extra` file is deleted. The demo test (line 323) asserts that the page references `/static/sample/episode.mp3` and then fetches the file whole and ranged.

## Round 2 findings
- [Note] docs/specs/media-urls.md:43: the Emitters section still says `/listen` signs "its chapters fetch", but the player fetches no chapters JSON (## Changes). When the orchestrator next edits the spec, it can say "the player's audio source" so EAR-B26 is not misled.
- [Note] tests/test_media_urls.py:356 and :381: `DAY.replace(day=DAY.day - 1)` would raise if `DAY` were the 1st of a month. `DAY` is fixed at 2026-11-06, so this cannot happen today. `DAY - dt.timedelta(days=1)` would be sturdier. The tester flagged this too. No action needed.
- [Note] Round 1 notes still stand: the enclosure and player fall back to `episode["audio_url"]` when the key is unset (app.py:489, :700), and `signed_media_path` takes `config: Any`. Neither needs action.

Invariants checked: EI-4, EI-5, EI-8, EI-10, EI-11 all hold; EI-3 and EI-9 are not touched.
- EI-4: the owner comes from `episodes.listener_id` and never from the request. Tests show that one listener's signature does not open the other's episode, in both directions, for the feed and the player.
- EI-8: the comparison is constant-time. `s` and the key are not in the app's logs or in the listens row. The access log redacts `s`.
- EI-11: with the key unset, there is no check, the URLs are unchanged and there is one startup warning. The change is web-only. No existing test changed.
- EI-5: the public pages are untouched. EI-10: no migration.

For the orchestrator: none new. The Caddy access-log question and the HEAD-405 follow-up are already in work/BLOCKED.md.
