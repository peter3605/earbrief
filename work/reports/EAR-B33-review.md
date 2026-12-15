# EAR-B33 review report

Verdict: PASS
Summary: The judge now gets each segment's spoken label from `sections.spoken`, the same function
`script.label` uses, with the same `FALLBACK_SECTION`. Its rubric treats those labels as the
transitions. The criterion name, reply shape, `CRITERIA` and `THRESHOLD` are unchanged. The
`--missing-only` recorder follows the spec closely. In all three fixtures, every script entry
keeps its hash and order, and only the judge entry was re-drawn. That matches what the mode was
for. My narrowed run of the four files gave `130 passed`, then `== all checks passed`.

Findings:
- [Should fix] tests/test_record_missing_only.py:205 (`test_record_replies_script_passes_shellcheck`):
  this test calls `pytest.skip` when shellcheck is missing, even with `CI` set. The test report
  says CI=1 turns that skip into a failure. It does not. Nothing in `conftest.py` does that; each
  test does it itself, as `tests/test_tts.py:57-60` does. If a runner lacks shellcheck, the
  done-when item would show green without being checked. Fix: before the skip, add
  `if os.environ.get("CI"): pytest.fail("CI must shellcheck scripts/record-replies.sh; shellcheck is not installed")`
  and keep the local skip with a hint (`brew install shellcheck`). Move the `shutil`/`subprocess`
  imports to the top of the module.
- [Note] scripts/record-replies.sh:23-26, the misplaced-flag question. The tester says
  `record-replies.sh -k x --missing-only` "records everything live". That is wrong. The flag is
  passed through to pytest, which defines no such option (no `addoption`, not in `addopts`).
  pytest stops with "unrecognized arguments: --missing-only" before it collects any test, so no
  provider is called and no file is written. A misplaced flag fails closed and costs nothing, so
  I accept it. The only way to record everything live is to leave the flag out, and that is the
  spec's default mode on purpose. Optional hardening, not required: loop over `"$@"`, and if
  `--missing-only` appears anywhere but first, exit 2 with a usage line. That gives a clearer
  error than pytest's.
- [Note] work/reports/EAR-B33-impl.md, paid calls: the science-and-sport `missing-only` line
  scrolled off, so the report rebuilt it from the file diff. I checked the fixtures against HEAD.
  Each payload's script hashes are unchanged and in the same order, and only the judge hash
  changed: 2+1, 3+1 and 3+1 calls. That agrees with the report. No script call went live.
- [Note] tests/test_record_missing_only.py:1: the module docstring is one line and does not list
  what the file covers, as `docs/conventions.md` asks for test files. This is minor; fix it
  together with the item above.
- [Note] src/earbrief/judge.py:167-184: the label lookup and fallback copy `script._write`
  (script.py:800). Both go through `sections.spoken` and `FALLBACK_SECTION`, and
  `test_a_segment_with_no_pick_gets_the_fallback_label_the_voicing_path_uses` pins this, so it
  is acceptable.

Invariants checked: EI-1 holds (no credibility rule, threshold or default changed; only the
transitions rubric text changed, as the brief asked). EI-2 holds (grounding rubric and checks
untouched). EI-3 holds (the new client is reached only through `record-replies.sh`; the default
suite uses a fake inner client). EI-9 holds (replayed calls still count against the budget, so
spend is overstated, never understated). EI-11 holds (same reply shape and criteria; nothing
changes at runtime besides the prompt). EI-4, EI-5, EI-8 and EI-10 are not touched.
For the orchestrator: the brief's Changes section says "`scripts/test.sh` runs [shellcheck]". It
does not; only `image.yml` shellchecks `box/deploy-box.sh`. Correct the note in future briefs,
and consider a story to shellcheck `scripts/*.sh` in CI. Also correct the test report's claims
that a misplaced flag records live and that CI=1 fails the shellcheck skip; both are wrong.
