# EAR-B35 implementation report

Status: DONE
Summary: `--serious` is now amber #b06f00 (both modes). Chart hover no longer fades; it draws a 1.5px outline on bars and publishing cells. Three new stylesheet tests.

Files changed:
- src/earbrief/web/static/earbrief.css (changed): `--serious` token; hover rule now sets stroke, no opacity
- tests/test_web_layout.py (changed): three new tests plus OKLab helper

Done when:
- --serious #b06f00 passes 3:1: test_serious_is_amber_and_passes_3_to_1
- OKLab distance >= 0.12, hue gap >= 30 deg: test_serious_is_clearly_apart_from_critical (also asserts the old #d0642c fails)
- Hover changes no opacity, outline passes 3:1: test_chart_hover_draws_an_outline_and_changes_no_opacity
- Existing tests unchanged: pass
- Narrowed run passes

Tests: scripts/test.sh tests/test_web_layout.py tests/test_metrics*.py tests/test_web*.py, 152 passed, 0 skipped, 0 failed. Last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: outline colour is `var(--muted)`, not `var(--text)`. The existing test_metrics_chart_mark_rules_use_checked_tokens only allows checked chart tokens or `rule`/`muted`, and must pass unchanged. `--muted` passes 4.5:1 on bg and surface in both modes.
Questions for the orchestrator: none
