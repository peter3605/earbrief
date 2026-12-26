# Audio cleanup

Stories: EAR-65, EAR-B40 (the voice cache).

## What is removed from `AUDIO_DIR`
Run once per morning run, after every listener's pipeline has finished (`run._main`, after the
listener loop), for the run's date `D`:
- **Episode files:** `episodes/<id>.mp3` for a `published` episode that is not among its
  listener's latest `FEED_LIMIT` (50) published episodes, chosen exactly as the feed chooses them
  (`web/app.py` `_PUBLISHED`: same filter, same order; import the constant, don't copy it). An
  episode that is in its listener's feed is never touched.
- **Segment audio:** the directory `segments/<id>/` (and the files in it) for an episode whose
  `episode_date` is before `D - 7 days` and whose status is not `rendered`. Nothing reads segment
  files after publish, and a resume from `scripted` rebuilds them from `cache/` with no TTS call
  (`tests/test_tts.py` `test_lost_segment_files_come_back_from_the_cache`). A `rendered` episode
  resumes at publish, which skips TTS and needs its segment files, so they are kept (EI-6).
- **Voice cache (EAR-B40):** see below.
- Nothing else: in `episodes/` and `segments/`, never a file or directory whose name is not an
  episode id with a row in `episodes`; in `cache/`, only the names below; never anything outside
  these three directories.

## The voice cache (EAR-B40, decision 0029)
`cache/<key>.mp3` holds one voiced text; the key is a SHA-256 (`TTSConfig.segment_cache_key`).

- **Used** means written, or read by the TTS stage. On a cache hit, `tts._voice` sets the file's
  modified time to now (`os.utime`). If that fails it is ignored: voicing goes on (EI-11).
- **Removed** by the cleanup above, under the same `AUDIO_CLEANUP` switch: a regular file directly
  in `cache/` whose name is 64 lowercase hex characters and `.mp3`, or the `.<key>.mp3.partial` a
  killed write leaves, with a modified time more than `CACHE_KEEP_DAYS = 7` days before now (the
  clock, not the run's date). The age is read again just before the file is unlinked, so one used
  since it was selected stays. Symlinks and other names are never touched.
- **Kept whatever its age:** the key of any segment of any listener's `scripted` or `rendered`
  episode, worked out with the worker's `TTSConfig` (EI-6: a resume makes no new TTS call). If
  these keys cannot be worked out, no cache file is removed in that run.
- The cache step fails on its own: an error in it does not stop the removal of episode files and
  segment directories, nor the reverse. The summary line also counts cache files.
- A second run removes nothing more.

An account's deletion clears its voiced texts sooner: `docs/specs/account-deletion.md`.

## Setting
- `AUDIO_CLEANUP`: `1`/`true` enables it; default unset = off, nothing is deleted (EI-11). The box
  compose file (`box/docker-compose.box.yml`, worker service) sets it to `1`, so it is on in
  production after merge.
- The keep counts are not settings: 50 is the feed's `FEED_LIMIT`, 7 days a module constant.

## Failure and logging
- Best effort, like `sessionize_best_effort`: its own transaction with `SET LOCAL` lock and
  statement timeouts as that pattern uses; any exception (including one raised importing the module
  or the feed query it reuses: import it inside the guarded call) is caught and logged as one line;
  the run's exit code and every listener's episode are unaffected.
- A path that cannot be removed is skipped and counted as failed; the others are still removed. It runs after all publishes, so it
  can never delay or stop the primary's episode.
- Logs one summary line: episode files removed, segment directories removed, bytes freed (only
  what was actually removed), and failures. No file
  contents; ids are fine.
- Idempotent: a second run on the same date removes nothing more (EI-6).

## S3
The host timer copies `episodes/*.mp3` to `s3://earbrief-audio-426433020884/episodes/` with
`aws s3 sync` and no `--delete`, so removing a file on the box leaves its copy in S3. An S3
lifecycle rule expires `episodes/` objects instead (apps-infra change,
`docs/checklists/apps-infra/EAR-65.md`). The bucket is never read back by the app, so expiry cannot
break the feed. Segments and the cache are not in S3.

## Not covered
- `/listen/<id>` for an episode whose file was removed still renders; its audio is a 404, as for
  any missing file today.
