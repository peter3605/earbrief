# EAR-65 review report

Verdict: CHANGES
Summary: A small, well-tested module that selects and removes old episode files and segment directories, wired into `run._main` best effort behind `AUDIO_CLEANUP`. Selection reuses the feed's own query, ignores symlinks and unknown names, and the run-level tests are solid. There is one real bug, and it comes from a false premise in the spec: removing segment audio "whatever its status" breaks the resume of a `rendered` episode.

Findings:
- [Blocker] src/earbrief/audio_cleanup.py:85-93 (spec docs/specs/audio-cleanup.md:12-15): segment directories are selected for every status, including `rendered`. `RESUME_AT["rendered"] == "publish"` (worker/pipeline.py:108-116), so the resume skips TTS, and `publish._segment_files` (publish.py:364-377) raises `PublishError("... is missing; run the TTS stage again")`. The cache rebuild the spec relies on (`test_lost_segment_files_come_back_from_the_cache`) works only from `scripted`. If a publish failed and the date is retried more than 7 days later, it no longer resumes: someone has to reset the status by hand (EI-6, "stages checkpoint so a failed stage resumes"). Fix: add `AND status <> 'rendered'` to the segment query, and say in the docstring and README why rendered episodes keep their segments. In tests/test_audio_cleanup.py:133, change `unpublished_old` to `status="scripted"`, and add a `rendered` episode older than the cutoff whose directory is asserted kept. This needs the spec line changed first (see below).
- [Should fix] src/earbrief/run.py:246-259: the step does not follow the conventions' worker best-effort pattern ("their own transaction, lock and statement timeouts"). Its SELECTs can wait with no limit behind a lock (for example a migration's ACCESS EXCLUSIVE at deploy), which holds the worker container open after the run. Fix: use `engine.begin()` and `SET LOCAL lock_timeout` / `statement_timeout`, with module constants `AUDIO_CLEANUP_LOCK_TIMEOUT` / `AUDIO_CLEANUP_STATEMENT_TIMEOUT` as sessionize does (run.py:213-215).
- [Should fix] src/earbrief/audio_cleanup.py:97-111: `remove` is not honest about failures. `rmtree(..., ignore_errors=True)` counts a directory as removed and its bytes as freed even when the delete failed. A single `unlink` error stops the loop part-way, and the run then logs "audio cleanup skipped" although some files are already gone. Fix: for each path, try `unlink` / `rmtree` without `ignore_errors` and catch `OSError`. Count only the paths that were removed, add a `failed` count to `Removed` and to the summary line, and add a test where one path cannot be removed (e.g. monkeypatch `Path.unlink` to raise for one path).
- [Note] src/earbrief/audio_cleanup.py:33: the worker now imports `earbrief.web.app` (FastAPI, Jinja, every route module) at import time of run.py. The spec asked for exactly this import. Still, an import-time error in web code now stops the morning run, and the routes module becomes a library. Moving `_PUBLISHED` / `FEED_LIMIT` into a small shared module that both import would be cleaner (later story).
- [Note] audio_cleanup.py:70-83: a `published` episode with `audio_url IS NULL` is outside `_PUBLISHED`, so its file is selected even if it is the latest one. This matches the spec ("exactly as the feed chooses"), and publish always sets `audio_url`.
- [Note] audio_cleanup.py:86-93: the segment query returns every episode older than the cutoff on every run, and each one costs a stat. That grows linearly with listeners times days. It is harmless at today's scale.

Invariants checked: EI-3, EI-4 (counts only in the log; per-listener feed query scoped), EI-5, EI-8, EI-9, EI-10 (no AWS call, no migration), EI-11 (off when unset, cannot change the exit code) hold. EI-6 does not hold: resume of `rendered` episodes (Blocker above).
For the orchestrator: docs/specs/audio-cleanup.md:12-15 is wrong that segment removal is "safe whatever its status". `rendered` resumes at publish, which needs the segment files. Change it to "any status but `rendered`" before the fix round. Also, the brief's "After merge (Peter)" items (apply docs/checklists/apps-infra/EAR-65.md, check the summary line, check `du`) are not in docs/checklists/after-merge.md yet. The apps-infra checklist reverses the "archive is the point" decision in earbrief.tf, and it says so. That is Peter's call.

## Round 2

Verdict: PASS
Summary: All three round 1 findings are fixed, and the fixes follow the corrected spec. Old segment directories of `rendered` episodes are kept, the step runs in its own transaction with lock and statement timeouts, and `remove` counts honestly and keeps going past a path it cannot remove. The import of `earbrief.audio_cleanup` moved inside the guarded call, so an import error in the web code can no longer stop the morning run, which also resolves the round 1 note about that import.

Round 1 findings:
- [Blocker] rendered segments: fixed (audio_cleanup.py:88-94 `status <> 'rendered'`; spec, README and tests updated, including a test through `_main`).
- [Should fix] timeouts: fixed (run.py:249-269 `engine.begin()` + `SET LOCAL`, with a real lock-timeout test).
- [Should fix] honest removal: fixed (audio_cleanup.py:102-125, `failed` in `Removed` and the summary line, test at tests/test_audio_cleanup.py:430).

Findings:
- [Note] src/earbrief/run.py:75-79: the new `AUDIO_CLEANUP_*` constants sit between the sessionize comment and the `SESSIONIZE_*` constants, so that comment now reads as if it describes them. Moving them below the sessionize pair would read better. No action required.
- [Note] tests/test_audio_cleanup.py:455-457: the helper `other_size` takes two paths and uses neither; its value is computed from the fixtures. It is harmless.

Invariants checked: EI-3, EI-4, EI-5, EI-6, EI-8, EI-9, EI-10, EI-11 all hold.
For the orchestrator: the brief's "After merge (Peter)" items for EAR-65 are still not in docs/checklists/after-merge.md.
