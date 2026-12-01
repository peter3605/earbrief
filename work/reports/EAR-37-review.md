# EAR-37 review report

Verdict: PASS
Summary: The feed route passes the request's own `t` to `build_feed`, which puts "Rate this episode" and
"Play in the browser" links at the start of each item's notes. It reuses the existing `urlencode` and
`_listen_path` helpers and escapes the URLs like the source links. The change is small, does what the
brief asks and nothing more, and the tests would fail if a link were missing, misordered, carried the
wrong token or broke the XML. `scripts/test.sh` passes ("all checks passed").

Findings:
- [Should fix] README.md:569: the test command `uv run pytest tests/test_web.py -k description` selects
  none of the EAR-37 tests. It matches only the older `test_the_description_lists_the_stories_with_source_links`,
  and the per-listener tests are in `tests/test_multi_listener.py`. Fix: replace that line with
  `uv run pytest tests/test_web.py tests/test_multi_listener.py -k "links or notes or token_needing or round_trips"`
  (that selects all 11 EAR-37 tests).
- [Note] src/earbrief/web/app.py:896: the token is read twice. The guard reads it through FastAPI's `t`
  parameter and the route through `request.query_params["t"]`. Both take the last value of a repeated
  `t`, and `test_a_repeated_t_parameter_links_with_the_token_that_opened_the_feed` pins that. Setting
  `request.state.token = t` in `require_token` next to `listener_id` would leave a single source.
  No action needed now.
- [Note] tests/test_web.py:571-700, tests/test_multi_listener.py:496-611: the new tests import modules
  inside functions (`html`, `re`, `urllib.parse`, and `ET` again in test_multi_listener.py), and
  `test_multi_listener.py`'s module docstring does not mention the notes links. This is tidiness only.
  The conventions do not cover it.
- [Note] The links now carry the listener's token into the notes. That is what the brief intends, since
  the feed body is already secret to whoever holds the token. The feedback and player pages already
  send `Referrer-Policy: no-referrer`, so following a source link from them does not leak the token.
- [Note] Once a rotated token's grace period ends, its links stop working in any notes a podcast app
  cached. The whole subscription stops working at the same moment, so nothing new breaks.

Invariants checked: EI-4 (the token and episode ids come from the request's own feed, and another
listener's episode returns 404, which is tested), EI-8 (nothing logs the token, URLs are escaped,
no-referrer is in place), EI-11 (the feed with only `FEED_TOKEN` set is unchanged apart from the two links;
guid, enclosure and chapters are tested as unchanged), EI-3 (no provider calls), EI-5 (no public page
touched), EI-10 (no migration). All hold.
For the orchestrator: the DESIGN.md §8 RSS example shows the feedback link at the end of the notes
("Tell it what to change"), but the brief puts it first. The brief's choice is sensible, because podcast
apps cut off long notes. The design example is now out of date. DESIGN.md is Peter's, so log it for
him rather than edit it.
