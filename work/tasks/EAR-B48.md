# EAR-B48: Plan shared stories (document only)

No implementer and no tester: the orchestrator wrote the two documents, and the reviewer checks them.

## Files
- `docs/specs/shared-segments.md`, `docs/decisions/0034-shared-stories.md`, both marked **proposed**.

## Done when (from the board)
The two documents cover:
1. shared story text and audio and their keys;
2. the personal open, sign-off and order;
3. what happens to style notes, comparing selection only, two or three set versions, and full personal writing for the primary;
4. isolation of forwarded newsletters and `primary_only` sources (EI-4);
5. grounding, the judge, caps and deletion;
6. cost and run time at 10, 50, 100 and 500 listeners, with every estimate labelled;
7. a rollout behind a setting that is off by default;
8. the questions only Peter can answer.

No code and no paid calls. `docs/DESIGN.md` is not edited.

## What the reviewer checks
- Each item above is covered, and nothing reads as approved or built.
- Every statement about how the code works today is true. Check `src/earbrief` (script, judge, tts cache and pruning, publish, visibility,
  spend guard, account deletion) and the README's measured figures.
- The arithmetic in the tables follows from the stated assumptions. Recompute it.
- The proposal does not conflict with an invariant, or says so where it needs Peter's change.

## Changes
- **Round 1** (review): the three blockers, five should-fix items and the first two notes are fixed in the spec.
