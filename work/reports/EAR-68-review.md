# EAR-68 review report

Verdict: PASS
Summary: `gets_local_segment` in `worker/pipeline.py` gates the traffic and weather fetch: the primary
listener always gets it with no database read, anyone else only with their own
`(listener_id, 'dc_traffic_weather')` row, and `config.local is None` is checked first. The change
is small and in one place that covers both the morning run and first-episode jobs. The tests count
real source requests on both paths and would fail if the gate were wrong. Moving the function out
of `local.py` because of a circular import was reported and is reasonable.

Findings:
- [Should fix] src/earbrief/worker/pipeline.py:36-40: the module docstring still says the local
  stage "runs only when `PipelineConfig.local` is set", which is no longer the whole rule. Fix: add
  "and only for the primary listener or a listener who chose `dc_traffic_weather`
  (`gets_local_segment`, EAR-68)" to that sentence.
- [Note] src/earbrief/worker/pipeline.py:139-146: the check ignores `topics.enabled`. If the catalog
  ever drops `dc_traffic_weather`, guests who had chosen it keep the segment. This is harmless today
  (see below: no guest can choose it), and the brief asks for exactly this query.
- [Note] src/earbrief/worker/pipeline.py:381: for a guest, a database error in
  `gets_local_segment` fails that guest's run instead of leaving the segment out. The primary
  can't hit this path (EI-11 holds), and the same connection would fail at the script stage anyway.
- [Note] tests/test_local_segment_listeners.py:33-44: the teardown deletes every `topics` row. This
  is safe only while no migration seeds the catalog. If one ever does, narrow the delete to the
  keys that `choose` inserted.
- [Note] docs/DESIGN.md:910-913 (orchestrator's wording): the rule is stated correctly and matches
  §18.4. But a bullet saying "is not Peter-only" sits oddly under the heading "What stays
  Peter-only". It would read better as its own sentence after the list.

Invariants checked: EI-4 (the query is scoped by `listener_id`; only the listener's own rows decide),
EI-11 (with `LOCAL_SEGMENT` unset, the segment is on for whoever qualifies and off means nobody; the
primary's path never queries), EI-3/EI-9 (no new provider path; the paid script call is unchanged),
EI-5 (only spec text changed; no public page touched), EI-10 (no migration), EI-8 (nothing logged).
All hold.

For the orchestrator: the opt-in half of this rule can't be reached yet. `onboarding_topics`
(src/earbrief/onboarding.py:89-93, `WHERE ... AND NOT local`) never offers `dc_traffic_weather`.
`save_topics` keeps only offered keys, and onboarding, `/account/topics` (web/app.py:1612) and the
API (web/api.py:550) all go through it. So in production only the primary gets the segment. That
satisfies the launch blocker safely, but README and public-site.md now describe a choice nobody
can make. docs/specs/onboarding.md:54 ("`local` topics ... stay Peter-only (§18.12)") and the
onboarding.py:9 docstring now contradict the new DESIGN §18.12. Suggest a follow-up story: offer
`local` topics under the region heading in onboarding, account and API (enabled, not beta), and
update onboarding.md:54. Before that, ask Peter whether he wants guests to be able to opt in at
launch.
