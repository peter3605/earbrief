# EAR-B45 implementation report

Status: DONE (the form refusal found in Chrome is fixed by EAR-B45a, decision 0032; commit it separately)
Summary: Today rebuilt with one player partial and script shared with /listen, new /account/settings and three-item nav.

Files changed (all under src/earbrief/web unless shown):
- app.py (changed): day_heading, player_context (heading, length, listed by segment kind, keyword `now`), /account states, /account/settings
- templates/_player.html, _player_script.html, account_episode.html, player.html (changed): the new player and Today
- templates/account_settings.html, _podcast_app.html (new); _account_nav, account_topics, account_rules, account_feed, account_delete (changed): nav and cross-links
- static/earbrief.css (changed): player block replaced
- scripts/render-pages.py, README.md, tests/durations.json (changed); tests/test_today_page.py (new)

Done when (browser checks: headless Chrome over CDP, real mouse and keyboard input, 180 s tone audio, scratch server on a rolled-back transaction):
- Look at 1280 and 375: screenshots, light and dark; no sideways scroll, no target under 44px, focus ring on every tab stop, reduced motion 0s; button top fixed across titles
- Play/pause, scrubber, row (click and Enter), Next (disabled on last), speed, current story following playback: each driven and read back from the audio element and DOM
- One pair rates the story it names: pressed, reloaded, saved. Rating held in flight while playback moved: the right row was marked. Failed request shows the retry message
- Scrub before metadata, and failed audio (native controls return): checked
- Without script: native audio, readable rows, no dead control; rating works on the /listen token page and on /account (rechecked in Chrome after EAR-B45a: saved, and the browser lands on /listen/{id}#chapter-N, 200, not back on /account)
- Missing cases, day_heading and zone, no ISO date, settings access and can_delete, hostile text: tests/test_today_page.py, test_account_deletion.py, test_account_pages*.py; ratings 1/-1 and isolation: test_player.py, test_account_pages.py
- New renders in the layout structure test: test_web_layout.py, test_web_layout_probes.py

Tests: scripts/test.sh (33 existing files, test_today_page.py, test_shards.py), 984 passed, 0 failed, `== all checks passed`, before EAR-B45a. Final run, after it (test_account_pages.py, test_today_page.py, test_shards.py): 114 passed; last line `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed (old -> new):
- test_player: `class="seek" data-start` for 4 chapters -> data-start for the 2 stories, absent for open/sign-off; `<span>title</span>` incl. Open/Sign-off -> `queue__title` span and "Skip to:" label for stories, open/sign-off absent; `<time>0:31</time>` -> row length `0:27`; "thumbs down: " -> "Less like this: "
- test_why, test_why_probes, test_story_sections_probes: `<summary>Sources and why</summary>` -> `<summary class="queue__row">`; the sections spy now passes `**kw` through
- test_hidden_items: `<span>headline</span>` -> `<span class="queue__title">headline</span>`
- test_account_pages: nav was /account, topics, rules, feed, Sign out -> exactly /account, topics, settings, with rules, feed and Sign out asserted where they moved; GETS adds settings
- test_account_pages_probes: hostile email checked on /account/settings; token-free list adds settings
- test_account_deletion: delete link present/absent now checked on /account/settings (absence on /account kept)
- test_web_layout_probes: email expected on account_settings; story title also expected on account; 4 new renders (also in test_web_layout)
- test_web_layout: `test_a_narrow_chapter_row_gives_the_headline_its_own_line` REPLACED by `test_a_chapter_row_gives_the_headline_the_width_and_opens_below_it`, and its unused narrow_rules helper removed: the CSS it pinned (`.seek`, inline details) no longer exists. Accepted in principle by the orchestrator; the reviewer is to check it is as strong as the old one.
Deviations from the brief: none. A permission check refused one read of a saved tool output under ~/.claude; not retried (repo files re-read instead).
Questions for the orchestrator: none
## Look fixes
All ten items in EAR-B45-look.md fixed (earbrief.css; _player, _player_script, _podcast_app, account_episode, account_settings templates; app.py untouched). Also: no empty status line without a rating pair.
Chrome at 375, 900, 1280, light and dark: columns 564/564 with 24px gap, stacked at 900; two- and four-line titles leave Play at the same height; no overflow or target under 44px (320 too); play, scrub, rate and no-script rechecked.
Final: scripts/test.sh, page/layout files 108 passed, `== all checks passed` (earlier in this round: player, why and account files, 63 + 41 + 91 passed).
Then: the story block no longer grows, so spare height sits at the panel's foot. Chrome 1280, eight rows and one open: Play top 562 before and after, title 283, panel 719 to 1022. test_today_page.py and test_web_layout.py: 92 passed, `== all checks passed` (final run).
## Fix round 1
The focus ring on a story row (closed or open) is now drawn inside its tile (`.queue__row:focus-visible { outline-offset: -5px }`), so --on-section sits on the section colour. The end rows also take their tile's 20px corners, or the ring's corners fell on the page (earbrief.css only).
Chrome, Tab key, 375 and 1280, light and dark: rows closed and open, in the world, business, tech, science, sports and no-section colours. Links in an open row keep their 2px offset, which already lies on the tile. The 320px scrubber note is left alone.
scripts/test.sh tests/test_today_page.py tests/test_web_layout.py tests/test_web_layout_probes.py: 112 passed, `== all checks passed`

## Fix round 2
`test_a_chapter_row_gives_the_headline_the_width_and_opens_below_it` now also asserts, on the `account` and `player` renders, that each `summary.queue__row` holds only `.queue__title` and `.queue__length`, that `.queue__more` follows it in the same `<details>`, and that no `.chapters details` rule sets `display`.
caffeinate -i scripts/test.sh tests/test_web_layout.py tests/test_same_origin.py: 162 passed, `== all checks passed`
