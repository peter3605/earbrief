# EAR-68: Give the DC traffic and weather segment only to the primary listener and listeners who picked it

Story: https://www.notion.so/42e074d920fe81839091c47bbf75c0f4
Depends on: none

## Goal
Today every listener's episode gets the DC traffic and weather segment whenever `LOCAL_SEGMENT` is
on. After this task the primary listener always gets it, another listener gets it only if they chose
the `dc_traffic_weather` topic, and with `LOCAL_SEGMENT=off` nobody does. This blocks launch: invited
listeners outside DC must not hear DC traffic.

## Context to read
- `docs/DESIGN.md` §18.4 (region topics are opt-in) and §18.12 (already updated by the orchestrator
  to say the rule above; do not edit DESIGN).
- `docs/specs/topic-catalog.md`, rules 7 and 8: `dc_traffic_weather` is the `local` topic.
- `src/earbrief/worker/pipeline.py` ~360-368: where `local_segment` is fetched, once per listener's
  pipeline run. Both the morning run (`run.py` `_run_listener`) and first-episode jobs
  (`jobs.py`, via `run._run_listener`) go through `run_pipeline` with `listener_id`, so one decision
  point in the pipeline covers both.
- `src/earbrief/listeners.py`: `PRIMARY`.
- `src/earbrief/onboarding.py` `chosen_topics` and the `listener_topics` table (migration 0025).
- `README.md` line ~731 (`LOCAL_SEGMENT` row) and `docs/specs/public-site.md` line ~135.

## What to build
- A small function (in `src/earbrief/local.py` or the pipeline, your choice) that says whether a
  listener gets the segment: `True` for `PRIMARY` without reading the database; otherwise `True` only
  when `listener_topics` has a row `(listener_id, 'dc_traffic_weather')`. Name the topic key once as a
  constant (reuse `topics.py` if it already has one).
- In `run_pipeline`, fetch the segment only when `config.local is not None` **and** that function is
  true. A listener who does not get it: no fetch, no `"local"` in `stages_run`, `result.local` stays
  `None`, and the script is written with `local=None` exactly as with `LOCAL_SEGMENT=off`.
- README `LOCAL_SEGMENT` row and the public-site spec line: say who gets the segment.

## Out of scope
- Sharing one fetch across listeners, changing what the segment says, its sources or its timing.
- Onboarding or the topic picker; any migration.

## Done when
- [ ] With `LOCAL_SEGMENT` on: the primary listener's run fetches the segment and passes it to the
      script even with no `listener_topics` rows at all (test).
- [ ] A second listener who chose `dc_traffic_weather` gets it; a second listener who chose other
      topics (including `dc_local` alone) does not, and their run makes no traffic or weather HTTP
      fetch (tests, in the morning run's multi-listener path).
- [ ] A first-episode job for a listener who did not opt in builds an episode without the segment
      (test through the jobs path).
- [ ] With `LOCAL_SEGMENT=off`, neither the primary nor an opted-in listener gets it (test).
- [ ] README `LOCAL_SEGMENT` row and `docs/specs/public-site.md` updated.
- [ ] Full local run passes: `scripts/test.sh --shard 1/5` ... `--shard 5/5`, each its own foreground
      call; quote every last line.

## After merge (Peter)
none

## Paid calls
none. The script prompt is unchanged; only whether `local` is passed varies.

## Invariants
- EI-4: whether a listener gets the segment depends only on their own `listener_topics` rows.
- EI-11: `LOCAL_SEGMENT` unset still means on for whoever qualifies; off still means nobody.
- Morning run: the primary listener's path never reads `listener_topics` for this, so a failure there
  cannot cost Peter his segment or his episode.
