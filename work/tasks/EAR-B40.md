# EAR-B40: Prune the voice cache, and clear it on account deletion

Story: https://app.notion.com/p/440074d920fe8163a331d834b51fa678
Depends on: none

## Goal
`AUDIO_DIR/cache` stops growing for ever, and deleting an account removes its voiced texts.

## Context to read
- `docs/specs/audio-cleanup.md`, "The voice cache", and `docs/specs/account-deletion.md`, "The voice
  cache": the contracts. `docs/decisions/0029-voice-cache-lifetime.md`: why.
- `src/earbrief/audio_cleanup.py`, `src/earbrief/audio_deletions.py`, `src/earbrief/tts.py`
  (`TTSConfig`, `_voice`, `_write_atomic`), `src/earbrief/account.py` (`_delete_rows`),
  `src/earbrief/run.py` (`audio_cleanup_best_effort`, `audio_deletions_best_effort`),
  `src/earbrief/jobs.py` (the `drain` call), `src/earbrief/guards.py` (`uncached_tts_characters`).
- `migrations/versions/0027_account_deletion.py`: the pattern for the migration.
- `tests/test_audio_cleanup.py`, `tests/test_account_deletion.py`,
  `tests/test_account_deletion_probes.py`, and the privacy page's claims tests.
- README: "Cleanup" (near line 884) and "Account deletion".

## What to build
- Everything in the two spec sections: the touch on a hit, the prune, migration 0033, the queue and
  the drain.
- **Privacy page** (`web/templates/privacy.html`), two sentences, worded to be true of the code:
  - "How long we keep it": after the sentence on the latest 50 episodes, "The recorded clips we make
    them from are deleted within 8 days of their last use, unless an unfinished episode still needs
    them."
  - "Deleting your data": after the list of what is removed, "A recorded clip that also appears in
    someone else's episode stays, and any other leftover clips are deleted within 8 days of their
    last use."
  (Eight, because the cleanup runs once a day.) Change no other wording there. If a claims test pins
  the page's text, extend it to these sentences.
- README: the two sections, replacing "`cache/` is not pruned" and "never touches `cache/`".

If the new code fails: cleanup and drain run after every listener has published, or in the jobs
tick, and both are best effort, so the primary's episode is not affected. The touch in `_voice` runs
inside the build and must never raise.

Existing tests use cache files named `keep.bin`, `abc.mp3` and `k.mp3` and assert they stay. Those
names are not keys, so the tests must pass unedited.

## Out of scope
- S3 (the cache is not copied there). The keep counts for episodes and segments.
- `normalize_cache`. Any change to how a cache key is made.

## Done when
- [ ] A cache file unused for more than 7 days is removed; one used by a hit within 7 days stays,
      with a test that goes through the TTS stage.
- [ ] A file a `scripted` or `rendered` episode needs is kept at any age, including a dated `local`
      segment's.
- [ ] A second cleanup removes nothing; odd names, symlinks and other directories are untouched; an
      old `.partial` goes.
- [ ] Deleting an account and draining once removes its voiced segments' cache files, with
      `AUDIO_CLEANUP` unset; a file whose key another listener's segment has stays; a second drain
      removes nothing; a file that cannot be removed stays queued.
- [ ] Bad voice settings in web: the account is still deleted, and one line without text is logged.
- [ ] A failure in the cache part of the cleanup or drain leaves the older part working.
- [ ] Migration 0033 upgrades and downgrades with rows; the completeness test in
      `test_account_deletion.py` still passes.
- [ ] The privacy page has the two sentences and its tests pass.
- [ ] The narrowed suite passes: the new tests, the files above, the TTS, jobs, `test_fallback.py`
      and public-site claims tests.

## Running the checks
`caffeinate -i scripts/test.sh <one or two files>`, foreground, timeout 600000 ms, one run at a time.
`FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time to
`tests/durations.json`, then run `tests/test_shards.py`.

## After merge
In `docs/checklists/after-merge.md` (the orchestrator adds them): the first cleanup on the box frees
the old cache; Peter reads the two privacy sentences.

## Paid calls
None.

## Invariants
- EI-4: only names worked out from queued keys, and never another listener's.
- EI-6: a second run removes nothing, and a resume makes no new TTS call.
- EI-8: no script text in a log line or in the queue.
- EI-10: the migration only adds. EI-11: nothing here can fail a run or a deletion.
