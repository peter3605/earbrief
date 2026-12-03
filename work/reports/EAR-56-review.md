# EAR-56 review report

Verdict: CHANGES
Summary: A careful, well-tested change. The cap is checked before each run starts, the alert is kept to one per date in a table, each concurrent run gets its own connection and the primary still runs first and alone. Per-listener writes don't conflict, so concurrent runs can't block each other on a row lock. ffmpeg runs through `anyio.run_process`, so two encodes really do overlap. One problem: with both settings unset, the sequential run now decides differently when the day's stories are built, which changes reruns (EI-11).

Findings:
- [Blocker] src/earbrief/run.py:398 and `_built_stories` (run.py:422): with `LISTENER_CONCURRENCY` unset (1), `shared_done` now also turns True when a run *started* at `scripted`, `rendered` or `published`. Before this change it turned True only when `"cluster" in result.stages_run`. The old comment, still in the code at run.py:394-395, says a run that resumes past the stories or finds its episode published *skips* them, so the next listener builds them. Example rerun: the primary is already published and guest1 failed earlier. Before, guest1 ran with `shared=True` and re-ingested the feeds. Now it runs with `shared=False` on the 05:00 stories. That is a change with every new setting unset (EI-11, "exactly as before"). The implementation report does not list it as a deviation, and no test covers it: `test_unset_settings_run_every_listener_one_after_another_in_id_order` is a first run, where both rules agree. Fix: in `_main`, pick the rule by mode. With `limits.concurrency == 1`, keep today's `shared_done = shared_done or "cluster" in result.stages_run`. Use `_built_stories(result)` only when `limits.concurrency > 1`, where it decides when to switch to concurrent runs. Then add a test with concurrency unset: seed listener 1's episode for DAY as published (or run the morning once), set a guest's episode to `failed`, run `_main(DAY)`, and assert from the wrapped `run_pipeline` events that the guest started with `shared=True`. Add a matching test at concurrency 2 asserting that the guest gets `shared=False`.
- [Should fix] README.md:66: a bare `` `uv run pytest tests/test_run_concurrency.py` `` line hangs off the end of the global cap paragraph. Fix: end it "... covers it." as README.md:217-218 do, or remove it.
- [Note] run.py:526-541 (`run_concurrently`): an exception other than `PipelineError` or `OperationalError` in one task cancels its sibling mid-stage and leaves `_main` as an `ExceptionGroup`. That skips the outcome line, the alert and the cleanup. Today's loop also aborts on such an error, so this is not a regression. The tester raised the same point.
- [Note] run.py:556-574: the `global_cap_alerts` row is written before ntfy is sent, so with `NTFY_TOPIC` unset, or a failed send, that date never alerts again. The spec asks for this order.
- [Note] run.py:476: the cap-check failure logs `str(exc)`. A SQLAlchemy error includes the SQL and its parameters (the date and the listener id), but no secret or email. The alert path logs only the type, which is safer. Either is acceptable under EI-8.

Invariants checked: EI-4 (every per-listener query keeps its `listener_id`; `_GLOBAL_SPEND` is an aggregate shown to no listener), EI-6, EI-8, EI-9, EI-10 (the migration only adds a table, and its downgrade is tested on a database with rows) all hold. EI-11 does not hold (see the blocker). The primary is never capped and still runs first and alone.
For the orchestrator:
- docs/specs/run-concurrency.md says, in step 3, that a run which started past `cluster` counts as having built the stories. Step 4 says that with concurrency 1 the observable behaviour must be today's. The two conflict for reruns. Please amend step 3 so it applies only when `LISTENER_CONCURRENCY > 1`.
- DESIGN §18.9 says the global cap's daily total also counts `retired_spend`. `global_spent_cents` only sums `daily_spend`, which is correct today because the table doesn't exist yet. EAR-60's brief must extend `global_spent_cents` to add `retired_spend` for the date.

## Round 2

Verdict: PASS
Summary: The fix is small and correct. At concurrency 1 the loop is HEAD's again: every listener runs in order, each with `shared=not shared_done`, and `shared_done` turns True only on `"cluster" in result.stages_run`. `_built_stories` is used only above 1, as amended spec step 3 says. Nothing else in the change moved.

Earlier findings:
- [Blocker] EI-11 rerun rule: fixed (run.py:398-402). `test_a_rerun_with_unset_settings_lets_the_next_listener_build_the_stories` and `test_a_rerun_at_concurrency_two_skips_the_stories_for_the_next_listener` use the same scenario and expect opposite flags, so a rule that ignores the mode fails one of them. The tester confirmed both can fail.
- [Should fix] README.md:66: fixed, it ends "... covers it."
- The three notes stand, and none needs action.

New findings:
- [Note] run.py:389-390: the comment is HEAD's own wording. It is still right at concurrency 1, and the branch comments at 393-394 and 400 explain the concurrency-above-1 rule. So the comment is only incomplete, not misleading, and not worth a fix round on its own. If the file is touched again, change it to: "Each listener's run builds the day's stories until they are built (spec step 3: at concurrency 1 only a run that ran `cluster` counts)."

Invariants checked: EI-4, EI-6, EI-8, EI-9, EI-10, EI-11 all hold.
For the orchestrator: the earlier point about EAR-60 still stands: `global_spent_cents` must add `retired_spend` (DESIGN §18.9).
