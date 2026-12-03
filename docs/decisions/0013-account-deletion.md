# 0013: Account deletion

Date: 2026-12-03. Story: EAR-60 (task EAR-60b). Spec: `docs/specs/account-deletion.md`.

## Decision

- **Audio goes through a queue the worker drains.** The web container mounts the audio read-only.
  Making it writable would let the public-facing container delete any episode file. Web queues the
  episode ids in `audio_deletions`; the jobs tick (every minute, once installed) and a step at the
  end of every morning run (independent of `AUDIO_CLEANUP`, which is off by default) remove the files. With neither timer change applied, files still go at the
  next morning run.
- **S3 follows the box with `--delete`.** The bucket is a copy the app never reads back, so making
  the hourly sync mirror the box is the simplest way to honour deletion. It also removes copies of
  episodes that EAR-65 cleaned from the box, earlier than the lifecycle rule would; nothing needs
  them.
- **Deletion refuses while episodes are being built.** It takes the episode-build lock with a try,
  so it never removes a listener in the middle of their own build (which would fail that listener's
  run with a foreign-key error). The cost is a "try again in an hour" message during the morning
  run.
- **Retired spend is stored as usage, priced on read**, like `daily_spend`, so a price change
  prices both the same way.
- **The admin and the primary listener cannot be deleted from the page.** Forwarded newsletters in
  `raw_items` belong only to that listener (EI-7), which is why `raw_items` can be the one exception.
- **No email on deletion.** The page confirms it; sending mail would need the address we are
  deleting.
