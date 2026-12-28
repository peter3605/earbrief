# 0029: Voiced texts last 7 days after their last use, and go with the account

Story: EAR-B40. Date: 2026-12-24.

## Decision
- A cache file goes 7 days after it was last used, unless a `scripted` or `rendered` episode needs
  it. "Last used" is the file's modified time, which a cache hit refreshes.
- Deleting an account queues the cache keys of its segments in a new table, `cache_deletions`. The
  worker removes those files unless another listener's segment has the same key.

The contracts are in `docs/specs/audio-cleanup.md` and `docs/specs/account-deletion.md`.

## Why
- **Modified time, not a table of uses:** the cache is files, and a hit is one place in the code. A
  repeated text such as the sign-off is used daily and so stays.
- **Keys worked out by the web app at deletion, not a key stored on each segment:** web and worker
  read the same voice settings. A stored key would be missing for every existing segment, and for one
  voiced in a run that then rolled back.
- **Keys queued, not texts:** the queue must not keep what the listener asked us to delete.
- **A table of its own:** `audio_deletions` is keyed by episode id, and a second kind of row there
  would need a wider change than an added table (EI-10).

## Cost
If the voice settings change, files made under the old ones are not matched at deletion. The 7-day
cleanup removes them, and the privacy page says so.
