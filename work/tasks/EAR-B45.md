# EAR-B45: Rebuild Today

Story: https://app.notion.com/p/440074d920fe81ffa3a6c62e48843e77
Depends on: EAR-B41, EAR-B42, EAR-B44

## Goal
`/account` is one large player for the latest episode, with the running order beside it.

## Context to read
- `docs/specs/today-page.md`: the contract. `docs/design/redesign/Today.dc.html` and
  `docs/design/redesign/screens/Today.png` (look at it): the reference. Do not copy its code.
- `docs/specs/web-layout.md`, `story-sections.md`, `segment-why.md`, `account-pages.md` (access rules).
- `src/earbrief/web/app.py` (`player_context`, `rate`, `account_home`, the `/account/*` and `/listen` routes),
  `account.py`, `listeners.py`, `publish.py` (`chapters`, `episode_title`), `web/templates/{account_episode,
  _player,_player_script,_account_nav,player,account_topics,account_rules,account_feed,account_delete,
  index}.html`, `web/static/earbrief.css`, `scripts/render-pages.py`. The home page's script already solves
  play, seek before metadata and error handling: share what fits, copy nothing that does not.
- Tests: `test_account_pages.py`, `test_player*.py`, `test_segment_why*.py`, `test_story_sections*.py`,
  `test_media_urls*.py`, `test_account_deletion.py`, `test_web_layout*.py`, and any other that reads `/account`
  or `/listen`.

## What to build
- Everything in `docs/specs/today-page.md`. Both pages keep using one player partial and one script.
- **Who may see what:** `/account` and `/account/settings` need the session and show only the session user's
  own listener. `/listen/{id}` takes a token or a session, as today; every form and link on a token page keeps
  the token, and none on a session page carries one. Other credentials: 404, unchanged. Rating POSTs keep their
  origin check and answer another listener's segment with 404.
- `player_context` gains what the page needs (which chapters are listed, their lengths, the day heading). Tell
  the open and the sign-off apart by segment kind, not by title.
- Remove CSS only the old player used, after checking no other template uses it.
- `scripts/render-pages.py`: `/account` with sections and reasons, with one story rated; with no sections and no
  reasons; with no chapters; with no episode yet (queued); `/account/settings`; `/listen`. Copy or make a short
  local audio file if the script needs one to be exercised.
- **Tests that pin the old page** may change to pin the new one (Peter approved wording and layout). Tests of
  isolation, credentials, escaping, URL schemes and structure keep their strength. Delete none. List every
  changed assertion in the report, old and new.
- README where it describes `/account` or `/listen`.

If the new code fails: the podcast and the morning run do not touch it. Missing sections or reasons give a plainer
page, never a 500.

## Out of scope
- Topics, own-words, podcast-app and delete pages beyond the nav and the cross-links; older episodes; listening
  events; iOS; the API; any migration or dependency.

## Done when
- [ ] The page matches the spec and the picture at 1280, and is one column at 375.
- [ ] With script, in headless Chrome with real audio: play, pause, scrubber, row, Next and speed work; the current
      story follows playback; one rating pair is visible and saves for the story it names. Say in the report how
      you exercised each.
- [ ] A rating saved while playback moves to the next story marks the right story.
- [ ] Without script: native controls, readable rows, a working rating pair per story, no dead control.
- [ ] Ratings store 1 or -1 through the existing route and `rate()`; no new write path.
- [ ] Each case in "When something is missing" has a test.
- [ ] `day_heading` is tested for today, six and seven days ago, another year, and a listener whose zone puts them
      on another date than UTC. No ISO date in either page's visible text.
- [ ] `/account/settings`: access tests as for the other account pages; `can_delete` respected.
- [ ] Another listener's episode, segment or token still gets 404 (existing tests pass).
- [ ] A title or outlet holding `<script>` or quotes is inert in the HTML and in what the script shows.
- [ ] 44px targets, visible focus on each colour, no sideways scroll, dark mode, reduced motion; all renders are in
      the layout structure test's list.
- [ ] The narrowed suite passes: the files above and every test that failed on the way.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a time.
`FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time to
`tests/durations.json`, then run `tests/test_shards.py`. For looking at pages: render with
`scripts/render-pages.py` and use headless Chrome; stop any server you start.

## After merge
In `docs/checklists/after-merge.md` (the orchestrator adds them): play and rate on a real iPhone in Safari.

## Paid calls
None.

## Invariants
- EI-4 and EI-5: only the listener's own episode, behind a credential. EI-8: no title, token or email in a log.
