# EAR-B30c test report

Status: PASS
Suite: scripts/test.sh tests/test_why.py tests/test_why_probes.py tests/test_web.py, 99 passed, 0 skipped, 0 failed. Last line: == all checks passed

Done when:
- 1 source shows `Backed by 1 source`, not "independent source": proven by test_the_players_sources_line_follows_the_spec_wording[1] (count == 2 chapters, and no "independent source<"); also test_the_recorded_sources_and_outlets_are_what_each_listener_can_see (probe, guest page).
- 3 shows `Backed by 3 independent sources`: proven by test_the_players_sources_line_follows_the_spec_wording[3].
- 0 shows no "Backed by": proven by test_the_players_sources_line_follows_the_spec_wording[0] (no "Backed by", no `<p></p>`).
- Rest of the block unchanged (reasons, outlets, "weren't recorded", escaping, 404s, EI-4): existing tests in test_why.py, test_why_probes.py, test_web.py pass unchanged apart from the two wording edits below.
- Narrowed run ends with `== all checks passed`: yes (my run, quoted above). CI on the pushed commit is the full run.

Would the new tests fail on the old line? Rendered the old template line with jinja2 against the new assertions: N=1 fails ("Backed by 1 independent source"), N=0 fails ("Backed by 0 independent sources"), N=3 passes (its output is unchanged by the brief, as expected). The 1 and 3 cases assert count == 2, so the fixture UPDATE really reaches both chapters and the 0 case is not vacuous.

Changed assertions, strictness checked:
- test_the_player_shows_each_stories_outlets_and_reasons: before, `"Backed by " in page and " independent source" in page` (would accept "Backed by 0 independent sources" or any count). Now, for every chapter from segment_why, asserts n >= 1 and the exact spec line for that n, terminated by `<`. Strictly stronger.
- test_why_probes.py: `"Backed by 1 independent source<"` became `"Backed by 1 source<"`; same exact-match form with the closing `<`, only the wording moved to the spec. Equally strict. Its other assertions (letter source and URL absent, primary page 404) are untouched.

Tests added: none (the implementer's parametrized test covers all three done-when cases).

Failures: none

Beyond the brief:
- Low: the new wording test exercises `/listen/{id}` only; `/account` renders the same `_player.html`, so it is covered by construction, not by a direct test.
Notes: the diff also edits docs/specs/segment-why.md (wording clarified for EAR-B30c) and work/PLAN.md; these are orchestrator-owned and not in the implementer's file list. No flakiness; run took ~9 s of pytest.
