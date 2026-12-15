# EAR-B30c implementation report

Status: DONE
Summary: The web "Sources and why" block prints "Backed by N independent sources" for N>=2, "Backed by 1 source" for 1, and no line for 0.

Files changed:
- src/earbrief/web/templates/_player.html (changed): the three-way sources line
- tests/test_why.py (changed): new parametrized test for 1/3/0; the outlets-and-reasons test now asserts the exact spec line per chapter
- tests/test_why_probes.py (changed): "Backed by 1 source<" per the brief
- README.md (changed): wording of the sources line

Done when:
- 1 source / 3 sources / 0 sources: test_the_players_sources_line_follows_the_spec_wording[1|3|0] (0: no "Backed by", no empty <p>)
- rest unchanged, 404s: existing tests in test_why, test_why_probes, test_web pass
- narrowed scripts/test.sh: see last line below

Tests: scripts/test.sh tests/test_why.py tests/test_why_probes.py tests/test_web.py, 99 passed, 0 skipped, 0 failed. Last line: == all checks passed
Migrations: none
Paid calls: none
Tests whose expected result changed: test_the_player_shows_each_stories_outlets_and_reasons: it asserted the old " independent source" text; it now computes each chapter's count via segment_why and asserts the exact spec line (not narrowed). test_why_probes: as the brief says.
Deviations from the brief: none
Questions for the orchestrator: none
