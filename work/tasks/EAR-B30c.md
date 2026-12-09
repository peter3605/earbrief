# EAR-B30c: Web why block: "Backed by 1 source" and no sources line at 0

Story: none on the board (Needs Peter entry "EAR-B30c has no board story" in `work/BLOCKED.md`).
Depends on: EAR-B30a (done)

## Goal
The web "Sources and why" block uses the same sources line as the iOS sheet, as the spec says:
"Backed by N independent sources", "Backed by 1 source" for one, and no line for 0. Today the
template prints "Backed by 1 independent source" and "Backed by 0 independent sources".

## Context to read
- `docs/specs/segment-why.md`, sections "Web" and "B30b: iOS" (`sourcesLine`): the wording.
- `src/earbrief/web/templates/_player.html` ~line 37: the line to change.
- `tests/test_why.py` ~line 496 and `tests/test_why_probes.py` ~line 116: the tests that pin the
  wording today.
- `work/reports/EAR-B30b-review.md`: where the drift was found.

## What to build
Change the template line so that:
- N >= 2: `Backed by N independent sources`;
- N == 1: `Backed by 1 source`;
- N == 0: no sources line at all (no empty `<p>`).
Nothing else in the block changes. The route is `/listen/{id}` and `/account`, with access unchanged:
a wrong or missing token, or another listener's episode, still gets 404.

`tests/test_why_probes.py` asserts the old, off-spec wording ("Backed by 1 independent source<").
Update that assertion to the spec's `Backed by 1 source<`. This corrects a test to the spec; it does
not narrow it. Leave the test's other assertions as they are.

## Out of scope
The iOS app, the API, any other wording in the block, styling.

## Done when
- [ ] A chapter with 1 independent source shows `Backed by 1 source` and not "independent source",
      checked by a test.
- [ ] A chapter with 3 shows `Backed by 3 independent sources`, checked by a test.
- [ ] A chapter with 0 shows no "Backed by" text, checked by a test.
- [ ] The rest of the block (reasons, outlets, "weren't recorded", escaping, 404s) passes unchanged.
- [ ] `scripts/test.sh tests/test_why.py tests/test_why_probes.py tests/test_web.py` ends with
      `== all checks passed`; CI on the pushed commit is the full run.

## After merge (Peter)
none

## Paid calls
none

## Invariants
EI-4: access to `/listen/{id}` and `/account` is unchanged; the existing 404 tests stay green.
