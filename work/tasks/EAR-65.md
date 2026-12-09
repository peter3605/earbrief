# EAR-65: Clean up old audio on the box and in S3

Story: https://www.notion.so/429074d920fe814fa823e1b5e8d784a6
Depends on: none

## Goal
The morning run removes audio files no feed or resume needs (episodes beyond each listener's latest
50, segment audio older than 7 days), so the box's disk stops growing with every listener and day.

## Context to read
- `docs/specs/audio-cleanup.md`: the contract. Follow it exactly.
- `src/earbrief/web/app.py`: `FEED_LIMIT` (~145), `_PUBLISHED` (~322).
- `src/earbrief/tts.py` (~397-415, ~557-567): the audio layout and the existing stale-segment unlink;
  `src/earbrief/publish.py` (~106): the episode file path.
- `src/earbrief/worker/run.py`: `_main` (~264-318), `sessionize_best_effort` /
  `profile_update_best_effort` (~203-243): the best-effort pattern; how settings are read there.
- `box/docker-compose.box.yml`: the worker service's environment.
- `tests/test_tts.py` (`config` fixture, ~64; ~186, ~223) for tmp_path audio tests.
- `README.md`: the settings table and the audio section.

## What to build
- A module (e.g. `src/earbrief/audio_cleanup.py`) that selects and removes files per the spec, with
  the selection a function you can test without deleting (returns the paths), and the removal
  separate.
- Called from `run._main` after the listener loop, best effort, only when `AUDIO_CLEANUP` is on.
- `AUDIO_CLEANUP: "1"` in the box compose worker environment.
- README: the setting, what is kept, and the S3 rule (link the apps-infra checklist).

## Out of scope
- `cache/`, any S3 or AWS call, apps-infra, any change to the feed, pages or publish.

## Done when
- [ ] Selection, on a tmp audio dir and a database with two listeners: listener 1 has 52 published
      episodes (files for all) and listener 2 has 3; only listener 1's two oldest episode files are
      selected; every episode in either feed is kept; test.
- [ ] An unpublished episode's file, a file with no `episodes` row, a non-numeric name, and anything
      in `cache/` are never selected; test.
- [ ] Segment directories of episodes dated before `D - 7 days` are selected (published or not);
      those dated `D - 7` or later are kept; test the boundary.
- [ ] The selected files are removed and nothing else changes on disk; a second run on the same date
      removes nothing (EI-6); test.
- [ ] With `AUDIO_CLEANUP` unset, a run deletes nothing; set, it does; test.
- [ ] A cleanup that raises does not change the run's exit code or any episode's status, and is
      logged as one line; test.
- [ ] After cleanup, `/feed.xml` for each listener lists the same episodes as before; test.
- [ ] README updated; `scripts/test.sh` passes.

## After merge (Peter)
- EAR-65: apply `docs/checklists/apps-infra/EAR-65.md` (S3 expiry) if you agree. The morning after
  deploy, the worker log has the cleanup summary line; `du -sh /opt/earbrief/audio/segments` stops
  growing after a week.

## Paid calls
none

## Invariants
- EI-6: a rerun removes nothing more.
- EI-10: no AWS call; the S3 rule is Peter's.
- EI-11: unset means nothing is deleted; cleanup runs after every publish and cannot fail the run.

## Changes
Fix round 1 (review CHANGES, work/reports/EAR-65-review.md). The spec was corrected; follow
`docs/specs/audio-cleanup.md` as it now stands.
- Blocker: keep the segment directories of `rendered` episodes, whatever their date. Adjust the
  test that selected one (the reviewer names it) and add a test that a rendered episode's old
  directory is kept.
- Run the cleanup in its own transaction with `SET LOCAL` lock and statement timeouts, as
  `sessionize_best_effort` does.
- Import `earbrief.audio_cleanup` (and through it `earbrief.web.app`) inside the guarded call, so an
  import error is caught like any other; test.
- `remove`: catch `OSError` per path, count only real removals and their bytes, add a failed count
  to the summary line, and continue past a failure; test with a path that cannot be removed.
- Run `scripts/test.sh` to completion and quote its final line.
