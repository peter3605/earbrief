# EAR-37: Link the feedback page and web player from every episode's show notes

Story: https://www.notion.so/429074d920fe81959afad4be11f75a43
Depends on: none

## Goal
Every item in `/feed.xml` opens its show notes with a link to that episode's feedback page and its
web player, so a listener in a podcast app can reach the thumbs, which are the only per-segment
learning signal since EAR-25.

## Context to read
- `docs/DESIGN.md` §8 "RSS feed" and "Feedback page": the notes carry a feedback link.
- `src/earbrief/web/app.py`: `_description` (around line 407) builds the notes; the `feed` route
  (around line 871) resolves the listener from the request's token (`feed_listener`). The existing
  source links show how URLs are escaped (`escape(url, quote=True)`).
- `tests/test_web.py`: `test_the_description_lists_the_stories_with_source_links` is the pattern.
  `tests/test_multi_listener.py` shows how a second listener with its own token is set up.
- `README.md`, "The web service: feed, audio and admin", the `GET /feed.xml` bullet.

## What to build
- Each `<item>`'s `<description>` starts with two links, before the numbered story list:
  1. "Rate this episode" → `{PUBLIC_BASE_URL}/feedback?e=<episode id>&t=<token>`
  2. "Play in the browser" → `{PUBLIC_BASE_URL}/listen/<episode id>?t=<token>`
- `<token>` is the token the feed request was made with (the `t` query parameter), not
  `FEED_TOKEN`. So a second listener's feed links with that listener's token, and a rotated token
  still in its grace period links with itself. URL-encode the token as a query value and escape the
  whole URL with `escape(url, quote=True)` like the source links.
- The feed is built per request, so past episodes get the links with no rerun. Nothing else in the
  feed changes (guid, enclosure, chapters, order).

## Out of scope
- Signed audio or chapter URLs (EAR-40), session-based pages (EAR-60), any change to the feedback
  or player pages themselves.

## Done when
- [ ] Every item's description starts with the "Rate this episode" link and then the "Play in the
      browser" link, with the URLs above, before the story list; test in `tests/test_web.py`.
- [ ] Primary and second listener: each feed's links carry only that feed's own token, and never
      the other listener's token or `FEED_TOKEN` when requested with another token; test in
      `tests/test_web.py`.
- [ ] A feed requested with a rotated token in its grace period links with that rotated token; test.
- [ ] The links resolve: following the feedback URL and the player URL from the feed with the same
      client returns 200 for that listener's episode; test.
- [ ] A token containing characters that need encoding/escaping comes out as a valid URL inside
      valid XML (the feed still parses); test.
- [ ] README updated: the `GET /feed.xml` bullet says the notes open with the two links and why the
      request's token is used.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
- The next episode's notes in Apple Podcasts show both links and "Rate this episode" opens the
  feedback page (added to `docs/checklists/after-merge.md`).

## Paid calls
none

## Invariants
- EI-4: a feed's notes must carry only its own listener's token and episode ids.
- EI-8: the token appears only in the feed body, which is already secret to its holder; never log it.
- EI-11: with only `FEED_TOKEN` set, the feed works as before plus the two links.
