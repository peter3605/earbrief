# EAR-B44-ci test report

Status: PASS
Suite: scripts/test.sh, three runs, 316 passed, 0 skipped, 0 failed, each ending `== all checks passed`: public_site + web_layout + web_layout_probes 179; today_page + player + account_pages 103; shards 34. Not run by me: the home, onboarding and metrics files (the implementer reports them passing)

Done when:
- Failing test passes, limit unchanged: test_the_stylesheet_and_fonts_stay_small_and_on_this_site, still `< 32 * 1024`, now on every .css file. Largest file 19,879 bytes, largest page 26,714
- Per-page and missing-link tests pass, and can fail: I ran them on altered copies outside the repo. Each of these failed as it should: a page without its area file (home, Today, /listen, both sign-up steps, metrics), a page linking a file it does not need, a page over 32 KB, one file over 32 KB, a linked file that does not exist, a sheet no page links, and `:root`, `url(` or a colour in home.css
- Looks the same: my own Chrome comparison of the same HTML with the implementer's saved pre-split file and with the split files. All 35 rendered pages, 375 and 1280, light and dark, as loaded and with details open, `.is-playing` and pressed buttons: every computed style of every element, ::before and ::after is equal (280 comparisons, 0 differ). Leaving out the stylesheet does show as a difference
- Rules moved, not rewritten: 356 rules in the pre-split file and 356 now, none lost or gained. HEAD's rules that are gone are only the old player's, which EAR-B45 replaced
- Cascade: I listed the equally specific rules whose order flipped. No element on any page matches both rules of a pair; `.scrub button` against `button[aria-pressed]` is the implementer's noted case, and scrub buttons are never pressed

Earlier tests: none has a weaker assertion. The stylesheet-count check became the exact list of links, as 0033 needs
Tests added: none for this task (the ring test change is EAR-B45's)
Failures: none

Beyond the brief:
- Low: test_every_real_topic_has_a_card_and_no_banned_word (test_onboarding_probes.py, line 307) still reads only earbrief.css, so it would miss a `.section--politics` or `.section--local` rule written in onboarding.css. No such rule exists
- Low: docs/conventions.md line 13 still says every page uses "the one stylesheet"
Notes: the first suite run took 17 minutes by the clock but 9 s of test time, because the Mac went to sleep (its sleep log shows it). `caffeinate -i`, as the brief says, is for this; I used it only for the last run.
