# Topic changes after sign-up

Story: EAR-B55. Decision: 0035. Module: `src/earbrief/topic_mix.py`.

## Tables (migration 0034, additive, clean downgrade)

- `topic_changes(listener_id -> listeners, topic_key -> topics, change text CHECK in ('added','removed'),
  changed_at timestamptz NOT NULL, rated_at_change integer NOT NULL, prev_changed_at timestamptz,
  prev_rated_at_change integer, PRIMARY KEY (listener_id, topic_key))`, with a CHECK that the two `prev_` columns are both
  null or both set. They hold what the row was before its last flip; that change was always the opposite one.
  Per listener: goes in `account._LISTENER_TABLES`, and every query is scoped by `listener_id` (EI-4).
- `topic_vectors(topic_key PRIMARY KEY -> topics, embed_model text, source_text text, embedding vector(1536),
  created_at)`. Catalog data, shared, no listener data. `source_text` is `"<name>: <description>"`. A row is fresh
  when both its model and text match today's; a stale one counts as missing and is replaced.

No backfill. A listener with no `topic_changes` row is untouched.

## Recording: `onboarding.save_topics`

Lock the listener's row first (`lock_listener`), so two saves cannot both diff against the same list. The lock is
`FOR NO KEY UPDATE`, not `FOR UPDATE`: the worker holds a foreign-key lock on that row for as long as a script takes, and
a save must not wait for it. Two saves, two sign-up submits and account deletion still wait for each other. Its return says
whether the listener has started. When started and not `PRIMARY`, compare the offered topics saved before with those
saved now, then replace the list as today:

- Newly on, with no row: insert `added`.
- Newly on, with a `removed` row and something rated since it: flip it to `added`, moving its old `changed_at` and
  `rated_at_change` into the `prev_` columns.
- Newly on, with a `removed` row and nothing rated since it: this undoes that change. If the `prev_` columns are set,
  restore them (`added`, with its own `changed_at` and `rated_at_change`) and clear them; else delete the row.
- Newly off: the mirror image.
- A topic no longer offered that drops out of the saved list is the catalog's doing, not a change: no row.
- The same set, in any order or with duplicates or unknown keys: no row is written or altered.
- `changed_at = now`, `rated_at_change = profile.rated_segments(...)` at that moment, reset when a row flips. So off and on again, or on and
  off again, with nothing rated between always gives back exactly the mix there was before. One level is enough: a
  restored row was made at a lower count, so the next toggle flips it and stores it again.
- An empty list is refused as today and records nothing. Sign-up saves (not started) record nothing.

Saving never calls a model. Return value, errors and routes are unchanged.

## Topic vectors: `ensure_vectors`, in the worker

In `run_pipeline`, when `script` is in the stages to do, after the script's spend guard and before `script`:

1. Return at once for `PRIMARY` or a listener with no changes.
2. If every changed topic has a fresh vector there is no call.
3. Otherwise embed, in one call, the changed topics plus every offered topic that lacks a fresh vector, with
   `config.normalize.embed_model` (the model stories are embedded with). First check that a small fixed estimate
   (2,000 tokens) still fits **with the script and TTS reserve kept** (`spend.allows`, as normalize does) and
   `budget.check()`; then charge the run's `TokenBudget` with the real usage, so it counts in `daily_spend` for both caps (EI-9).
   Limit the wait to 20 seconds.
4. Check count and width, upsert in key order inside a savepoint, then `save()`. Usage is recorded even if
   the vectors are refused or the write fails.

Any failure or a budget that does not fit: log the exception type only, and carry on. The next run tries again.

## The nudge: pure function, applied in `script()`

`adjusted(embedding | None, added: [(vector, fade)], removed: [vector]) -> embedding | None`

- With nothing added or removed, return the input object itself, not a re-normalized copy.
- `STEP = 0.35`, `MAX_ADDED = 1.0`. Vectors are unit length; `p` starts as the profile (zero when None).
- Removed, in topic key order: `p -= min(STEP, max(0, p·v)) * v`.
- Added: `d = STEP * sum(fade * v)`, scaled down to length `MAX_ADDED` if longer; `p += d`.
- `fade = max(0, 1 - (rated_now - rated_at_change) / SEED_FADE_SEGMENTS)`, at most 1.
- Return `p` normalized; if it is zero, return the input.

It is all or nothing: if any changed topic lacks a fresh vector, the old mix is used. `script()` uses the result
wherever it used `loaded.embedding`. The profile row is never written. Loading and computing happen in a savepoint; a failure is logged
by type and the old mix is used (EI-11).

## Exploration

For the same listener and only when the nudge applied: give each arm the mean vector of today's candidates whose
`topic` is that arm, and find the catalog topic with the nearest fresh vector. When that topic is `removed` and the arm's
prior is `stated` or `adjacent`, sample it at `alpha - prior.alpha + other.alpha`, `beta - prior.beta + other.beta`,
in memory. Trials, `disabled` and `graduated` are as stored. Leave alone an arm whose label words all appear in what the
listener typed at sign-up: the active setup text without lines that start `- <catalog name>: `.
The exploration day count and slots do not change.

## Words on pages

- Your mix, Topics line: "Turn topics on or off. Changes start with your next episode." The saved message says the
  same in the past tense: "Saved. Your next episode takes them into account."
- Sign-up step 1, the line under the heading: "Pick at least one. You can change them any time in Your mix, and changes
  start with your next episode." Said once: the yellow panel keeps its old words.

Do not promise a story on a topic: some mornings have none.
