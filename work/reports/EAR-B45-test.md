# EAR-B45 test report

Status: PASS (round 2, below; round 1 was FAIL on the dark-mode focus ring)
Suite: scripts/test.sh, narrowed, one batch at a time. First group: 1 failed, 101 passed (today_page, same_origin, account_pages). All the others ended `== all checks passed`: account_pages_probes, time_zones_probes, web_layout and probes, shards, player, why and probes, story_sections and probes, media_urls, hidden_items, private_items, account_deletion, multi_listener, accounts and probes, onboarding and probes, legal_pages, web, primary_only, waitlist, api and probes. test_jobs.py: only the 9 tests that use the web app were run (13 cases, passed); the whole file has no result. The final run is today_page + same_origin and its last line is `1 failed, 41 passed, 2 warnings in 6.23s`, the one failure below

Done when (Chrome = my own CDP driver: real clicks and keys, 180 s audio, a traffic chapter and a hostile title added to the demo rows):
- Matches spec and picture at 1280, one column at 375: seen in Chrome at 1280, 900, 375, 320
- With script: play, pause, scrubber, row, Next (off on last), 1.25/1.5/2/1 speed, current story following playback with rows still, sign-off on last story, ended and replay, one pair saving, refused play() and audio 404 giving native controls, seek before metadata, steady controls: all seen in Chrome. No page errors
- Rating held in flight while playback moved: right row and database row marked, status names the right story; a 500 shows the retry line. Seen in Chrome
- Without script: Chrome (native audio, no visible dead button, rating saved) and test_what_needs_script_is_hidden_until_it_runs
- 1 or -1 through the existing route and rate(): test_player.py; no new write path in the diff
- Missing cases: test_today_page.py, one test for each
- day_heading, zone, no ISO date: test_day_heading, test_the_heading_counts_days_in_the_listeners_zone, test_neither_page_shows_an_iso_date
- /account/settings access and can_delete: test_account_pages.py (GETS), test_account_deletion.py, test_today_page.py
- Other listeners' data is 404: test_player.py, test_account_pages_probes.py pass
- Hostile title and outlet inert: test_a_hostile_headline_and_outlet_are_inert; a script and img onerror title did not run in Chrome, in the panel, the rows or the status line
- 44px, visible focus on each colour, no sideways scroll, dark, reduced motion, renders listed: NOT MET for focus in dark mode (below). The rest holds at 1280, 900 and 375

Tests added (tests/test_today_page.py): traffic row plain and not rateable; script-only controls hidden and row pairs shown in the HTML; token in every form and link of a token page; row focus ring contrast.

Failures:
- test_a_focused_row_shows_its_ring_in_light_and_dark: expected at least 3:1, got 1.14:1 in dark. `.chapters .queue__row` fills its tile and takes `:focus-visible`'s outline-offset 2px, so the ring lies outside the tile, on the page. Its colour, --on-section #1D1A45, is nearly the dark --bg #121029. Tab through the closed rows in dark mode and nothing shows. Light is fine. Likely fix in earbrief.css: `.chapters .queue__row:focus-visible { outline-offset: -5px; }`, so the ring is on the section colour

Beyond the brief: at 320px two scrubber parts in my four-chapter episode are 37 and 43px wide (44 high). The spec sets width by length, so low
Notes: the replaced test_web_layout test is as strong for the new markup, whose row holds only the title and length. In Chrome, `--mute-audio` froze playback time on this machine; I used `--disable-audio-output`.

## Round 2
Status: PASS. The lines above are round 1's; only the focus item was open.
Suite: scripts/test.sh test_today_page.py test_player.py test_account_pages.py: 103 passed, 0 failed, last line `== all checks passed`. The CSS files' runs are in EAR-B44-ci-test.md. The other round 1 files were not rerun
- Visible focus in dark mode: met. In Chrome, Tab through the closed rows at 375 and 1280, light and dark: a 3px navy ring, offset -5px, on the world, tech and sports tiles, following the 20px end corners. Seen in a dark 375 screenshot. Proven by test_a_focused_row_shows_its_ring_in_light_and_dark
Tests changed: that test now needs an offset of -3px or less (the ring is 3px wide); before, any negative offset passed
Failures: none
