# EAR-B45 review report

Verdict: PASS
Summary: `/account` and `/listen` share one player partial and script that follow the spec; `/account/settings` uses
the same access helper as the other account pages. Routes stay thin and there is no new write path. I read the code,
tests and reports; I ran neither the suite nor a browser.

Findings:
- [Should fix] tests/test_web_layout.py:734, `test_a_chapter_row_gives_the_headline_the_width_and_opens_below_it`: not
  quite as strong as the test it replaces.
  As strong: the headline's width. The row is full width, the title takes the free space and may shrink.
  Weaker: "opens below it", and that the row holds only headline and length, are in the name and comment but not
  asserted. The old test pinned the opened disclosure to its own full-width line. Moving the rating pair into the
  `<summary>`, or making `.chapters details` a flex row, would squeeze the headline and still pass.
  Fix: take the `pages` fixture and, on `account` and `player`, assert that every `summary.queue__row` contains only
  `.queue__title` and `.queue__length` (no button, form or link), that `.queue__more` follows it inside the same
  `<details>`, and that no rule for `.chapters details` sets `display`.
- [Note] _player_script.html: no test in the suite runs the script; the evidence is the implementer's and tester's
  separate Chrome sessions. By reading, a reply marks the row named by the returned `segment_id`, a seek before metadata
  is applied again on `loadedmetadata`, and titles reach the page only through `textContent`.
- [Note] _player_script.html:180, `save`: More then Less pressed quickly sends two requests at once. If the replies
  arrive out of order the page can show the older choice until reload. Rare, and pressing again corrects it.
- [Note] player.css:24: scrubber parts are 44px high, but their width follows story length, so on a 375px phone an
  episode with many stories gives parts well under 44px wide. The spec sets this, and the rows do the same job.

Other test changes: read each one; those for isolation, credentials, escaping and structure keep their strength. The
nav test is stricter (exact list), and the deletion tests check both pages for the link.

Invariants checked: EI-4 (`/account` and settings use the session's own listener; `/listen` keeps its guard; rating goes
through `rate()`, 404 for others), EI-5 (public pages gain no reads), EI-8 (no new logging; no token on session pages),
EI-10 (no migration), EI-11 (feed and morning run untouched) all hold
For the orchestrator: the after-merge item (play and rate on a real iPhone in Safari) is not in
docs/checklists/after-merge.md yet; the brief leaves it to you. Consider whether narrow scrubber parts are acceptable.
