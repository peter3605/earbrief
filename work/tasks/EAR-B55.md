# EAR-B55: Make topic changes count

Story: https://app.notion.com/p/444074d920fe8142869af7874e1610e8
Depends on: none

## Goal
A listener who adds or removes topics after sign-up hears it from the next episode. Everyone else, and the
primary always, gets exactly today's selection and scores.

## Context to read
- `docs/specs/topic-changes.md`: the contract. `docs/decisions/0035-topic-changes-count.md`: why.
- `src/earbrief/onboarding.py` (`save_topics`, `lock_listener`, `onboarding_topics`, `import_shows`)
- `src/earbrief/profile.py` (`blend`, `load`, `rated_segments`, `PRIORS`, `load_arms`, `_vector_literal`)
- `src/earbrief/script.py` (`script`, `_exploration`), `src/earbrief/bandit.py`
- `src/earbrief/worker/pipeline.py` (`run_pipeline`: `SpendGuard`, `save`, `keeps_reserve`, `_sync_topics_best_effort`)
- `src/earbrief/account.py` (`_LISTENER_TABLES`), `src/earbrief/rank.py` (`select_with_reasons`)
- `docs/DESIGN.md` §9.0 and §18.5; `docs/conventions.md`; `docs/specs/your-mix.md`, section "The page"
- README: "Topic changes" belongs beside the text near lines 1329 and 1352, which says the ranking ignores topics

## What to build
- Migration 0034 with `topic_changes` and `topic_vectors`; `topic_changes` in `_LISTENER_TABLES`.
- `src/earbrief/topic_mix.py`: recording a diff, `ensure_vectors`, the pure `adjusted`, loading a listener's
  adjustment, and the exploration demotion. Constants as in the spec.
- `onboarding.save_topics` records the diff. Its signature, return value and errors stay; no route changes.
- `run_pipeline` calls `ensure_vectors` before `script`; `script()` uses the adjusted vector and arms.
- Wording on Your mix (line and saved message) and sign-up step 1, as in the spec. Listeners never read "feed",
  "RSS" or "rule". Update the module docstring in `onboarding.py` that says ranking does not read the table.
- `docs/` is the orchestrator's; report anything there that is now wrong. README is yours.

If the new code fails, for the primary: it returns before any query or call, so their episode is as today. For
others: the old mix, the change kept, tried again at the next run. No failure may poison the run's transaction.

## Out of scope
- Writing the seed, learned vector, interests, arms, rules or `seeded_at` on a topic change; a parse call.
- `config/ranking.yaml`, any credibility rule, threshold or trust score; `rank.py` behaviour.
- The import race and OPML gaps (EAR-B57); delivery-time wording (EAR-B56); iOS; new settings or dependencies.

## Done when
- [ ] Frozen stories: for stories loaded from `tests/fixtures/frozen` (they carry no embeddings, so the test assigns
      fixed vectors with moderate cosines, 0.2 to 0.6, not orthogonal ideals), adding a topic brings in a story that was not
      selected, and removing one drops a story that was. Also at 60 and more ratings, where the seed is gone.
- [ ] End to end in the database: save topics through the web form, and through `PUT /api/v1/topics`, run the
      script stage with a fake client, and the episode's selection reflects an added and a removed topic.
- [ ] A listener with no changes, one whose saved list already differs from sign-up, and one who saves the same list
      reordered: same picks, same order, equal scores (`==`), and no model call. So does listener 1 after saving any
      topics; no row is written for them.
- [ ] After a change and an episode, `profile` (all columns), `preferences`, `bandit_arms` posteriors,
      `listen` signals and `seeded_at` are as an unchanged listener's would be; imported shows are still in `interests`.
- [ ] Off then on again with nothing rated between restores the original mix exactly. With ratings between, the row
      flips. A topic the catalog stops offering makes no row. Two saves at once on two connections leave a
      consistent list and rows.
- [ ] Ten saves then one episode: at most one embedding call; a second listener or episode with the same topics makes none. A
      changed description or embedding model makes one more.
- [ ] Usage is in `daily_spend` for that listener. With the script and TTS reserve not fitting, or the token budget
      spent, no call is made.
- [ ] Provider error, timeout, wrong count, wrong width, and a database error while loading or storing: the
      episode publishes with the old mix, topics and changes stay, and the next run applies them.
- [ ] A removed topic's `stated` arm is sampled at the "everything else" prior with its ratings kept; one whose words were
      typed at sign-up is not; stored arms do not change.
- [ ] Another listener's changes never affect this one's mix; deleting an account removes its `topic_changes`.
- [ ] Migration up and down on a database with listeners and topics.
- [ ] No topic, typed text or provider message in a log line (EI-8).
- [ ] README updated; the narrowed suite passes.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a time.
`FRESH_DB=1` in front clears rows left by a killed run. Cover the new tests plus onboarding, account, API topics,
your mix, profile, bandit, multi-listener, pipeline, script, fallback (`test_fallback.py`), jobs, account deletion and
migration tests. Add each new test file's measured time to `tests/durations.json`, then run
`tests/test_shards.py`.

## After merge (Peter)
Change topics on a real account and listen next morning (the orchestrator adds it to `after-merge.md`).

## Paid calls
None. Nothing sent to the script or judge model changes.

## Invariants
- EI-1: only the similarity input changes; no rule, weight, threshold or trust score.
- EI-3: fakes only. EI-4: every query scoped by listener; `topic_vectors` holds catalog text only.
- EI-6: a scripted or published episode is not touched. EI-8, EI-9: as in the spec.
- EI-10: additive migration, clean downgrade. EI-11: as above.

## Changes
- 2026-12-28, fix round 1: `topic_changes` gains `prev_changed_at` and `prev_rated_at_change`, and undoing a flip
  restores the older change (spec, "Tables" and "Recording"). Edit migration 0034 in place; it has never been
  deployed. Also fix the decision file's name in README and re-measure `test_topic_mix.py`'s duration.
- 2026-12-28, fix round 2: the review's blocker and docstrings; and the sign-up sentence moves out of the yellow
  panel into the line under the heading, replacing "You can change this any time." (spec, "Words on pages").
- 2026-12-28, after fix round 2: the one stale line in `onboarding.py`'s module docstring (line 8) moves to EAR-B57, which edits
  that module next. It is a comment only; both fix rounds are used.
