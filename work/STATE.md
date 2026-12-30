# State

Run started 2026-11-30. The orchestrator rewrites this file after every task. After a compaction or a restart,
this file and `PLAN.md` are the source of truth, not the conversation.

## Summary

**Sixteenth run, finished 2026-12-30, two stories short.** Phase L: EAR-B49, EAR-B50 and EAR-B51 are done and In Review. **EAR-B52 is blocked** and
needs Peter to allow a third fix round; **EAR-B53 was not started**, because it depends on B52. No paid calls, no migration, secret or infra change.
The loop merged nothing. PR: **#3**.

- **EAR-B57-ci (28b2975):** fixes the page-render script that made CI red on 7bd7a5a, and so on `main`. No app code.
- **EAR-B49 (913c315):** the iPhone theme, three tabs, and a player that keeps playing (decision 0038).
- **EAR-B50 (22e8901):** Today and Earlier (decision 0039). It adds fields to two API replies. One part was split off as EAR-B50b, blocked.
- **EAR-B51 (659100f):** Now playing, and sources and why (decision 0040).
- **EAR-B52, blocked:** Your mix and Settings are built and the tester passed them, but the review found that a reply arriving after sign-out is not ignored
  when adding words or saving a time zone. The work is in stash aa8b21f. Until it lands, those two tabs keep their old screens in the new colours.
- **EAR-B53, waiting:** sign-in and sign-up. The brief, decision 0042 and the spec text are ready.
- **Checks on 659100f's code:** CI cannot run on PR #3 while it conflicts with `main`, so the suite ran here: all 12 Python shards ended
  `== all checks passed`. The iPhone suite did **not** pass: 385 passed, 1 failed, last line `== ios checks failed at: xcodebuild test`. The one failure is the real-player
  test, which fails because this Mac cannot play sound at all. Nothing was tried on a real phone.
- **Needs Peter** (`work/BLOCKED.md`, top): allow B52's third round; restart this Mac's audio and rerun that test; clear the PR conflict; confirm the EAR-B50b split.
- **After merge** (`docs/checklists/after-merge.md`): the EAR-B49, B50 and B51 items, all on a real phone.
- **Merge as one piece:** `main` already holds everything up to 7bd7a5a. First clear the conflict with the commands in `work/BLOCKED.md`, wait for CI to go
  green, then merge PR #3, outside 05:00 to 07:00 ET. The deploy changes only two API replies (`GET /episodes`, `GET /topics`); the iPhone app itself ships only when
  Peter builds it, and should follow the deploy. To fix `main`'s red CI sooner, 28b2975 can be cherry-picked on its own; that has not been tried.
- **For Peter's taste:** on Making in dark mode, the "Change your mix" row and the tab bar are the same colour.
- **On purpose unlike the drawings in Now playing:** the scrubber is one button per story plus a drag; there is a "Save to this phone" row; traffic and weather cannot
  be rated; a rating cannot be cleared; the "checked" sentence says "the reporting it came from".

**Fifteenth run, finished 2026-12-28.** Phase K: EAR-B55, EAR-B56 and EAR-B57 are done and In Review. Nothing is
blocked, nothing is stashed, no paid calls, no new secret or infra change. One migration, 0034. The run stops here as
asked; Phase L (run 16, the iPhone app) was not started. The loop merged nothing, and origin/main has nothing `loop/public`
lacks. PR: **#3**, still not a draft; the loop left it so.

- **EAR-B55 (49aa348, 311041a, eccfaba):** turning a topic on or off after sign-up now changes the episode, for everyone but
  the primary listener (decision 0035, migration 0034). The step sizes were reasoned, not measured on real episodes.
- **EAR-B56 (d45c226):** pages say "We start making your episode at 5am New York time every day." instead of promising 6am
  (decision 0036). Pictures in `docs/screens/EAR-B56/`.
- **EAR-B57 (988e522):** two podcast imports at the same moment both keep their shows, and a file with a DOCTYPE is refused in
  every encoding before it is parsed (decision 0037). Two fix rounds, both on the DOCTYPE; tester and reviewer PASS.
- **CI:** green on eccfaba (EAR-B55). Not finished on d45c226 (EAR-B56) when the run ended; this summary's push starts a
  run that covers everything. The full suite was not run locally, so check `gh pr checks 3` before merging. If it is red,
  restart the loop: it fixes that first.
- **Needs Peter** (`work/BLOCKED.md`): one new question, whether the home page may keep "made for you each morning". Shared
  stories (EAR-B48's questions) are still open.
- **After merge** (`docs/checklists/after-merge.md`): the EAR-B55 and EAR-B56 items. EAR-B57 needs nothing.
- **Merge in four pieces**, in order, each with a merge commit, not a squash. The first three are run 14's, below; the third
  now **ends at a9ad71d**:
  1. The morning run, up to bf1b91d.
  2. The new look, up to 380f49c.
  3. The new pages, up to a9ad71d. To cut it: `git push origin a9ad71d:refs/heads/new-pages`, then a PR.
  4. **Topic changes and imports, everything after a9ad71d** (this run): merge PR #3 itself. After 07:00 ET, because it has
     migration 0034 and changes how guests' episodes are chosen. The next morning's log should end `status=published`.
- **For a later story:** the worker's profile update does not take the listener's lock, so an import saved at the same moment can
  use the old blended interests until the next update (it predates this run). Two stale lines: README near 1651 (only the primary
  runs `local`), and the `_NoDoctype` docstring in `opml.py`, which says it stops the parse.

**Fourteenth run, finished 2026-12-26.** Phase J: EAR-B54, EAR-B44, EAR-B45a, EAR-B45, EAR-B46, EAR-B47 and
EAR-B48 are done and pushed. Nothing is blocked, nothing is stashed, no paid calls, no migration, secret or
infra change. The run stops here; Phase K was not started. The loop merged nothing, and origin/main has nothing
`loop/public` lacks. PR: **#3**.

- **EAR-B54 (ee29eb5):** a private headline is never shown for a segment with no item.
- **EAR-B44 (1c641b9, CI fix in 8bb32ac):** sign-up in two steps.
- **EAR-B45a (b784cbe):** signed-in forms work in a real browser. They answer 403 on the live site today.
- **EAR-B45 (8bb32ac):** `/account` is Today: the player, the stories, More/Less like this.
- **EAR-B46 (c7fd0d9):** `/account/mix`, Your mix, replaces the topics and rules pages.
- **EAR-B47 (7fb4f9b):** every other page has the new look; listeners no longer see "feed", "RSS" or "rule".
- **EAR-B48 (69dac5a):** a proposed plan for shared stories. Document only.
- **CI:** green on c7fd0d9 (EAR-B46). Not finished on EAR-B47 when the run ended; the summary commit starts a new run that
  covers everything. Check `gh pr checks 3` before merging. If it is red, restart the loop: it fixes that first.
- **Needs Peter** (`work/BLOCKED.md`): shared stories, eight questions; the one changed legal term; topic edits after sign-up
  that do not change the episode; two small podcast-import gaps; an optional early merge of EAR-B45a; and, from EAR-B54, a
  read-only query about old MP3s.
- **After merge** (`docs/checklists/after-merge.md`): the EAR-B45a, B45, B46 and B47 items.
- **PR #3 is not a draft.** It was marked ready from Peter's account on 2026-12-16. The loop left it so.
- **Merge in three pieces**, in order, each with a merge commit, not a squash:
  1. **The morning run, up to bf1b91d.** After 07:00 ET. Has migration 0033 and two `/privacy` sentences to approve first.
  2. **The new look, up to 380f49c.** Any time after that morning looks right.
  3. **The new pages, everything after 380f49c** (this run). EAR-B44 and EAR-B46 must go together, so do not cut inside it.
  Commands and what to look for in the log are under the thirteenth run, below. To fix the 403s sooner, b784cbe can be
  cherry-picked to a branch from main on its own; that has not been tried.

**Thirteenth run, finished 2026-12-25.** Phase I: EAR-B38 to EAR-B43 are all done and In Review.
Nothing is blocked, nothing is stashed, no paid calls. The run stops here so Peter can look at the home
page before the look spreads; Phases J and K were not started. The loop merged nothing, and
origin/main has nothing `loop/public` lacks. Draft PR: **#3**.

- **EAR-B38 (58e4efb, 69e7cbd):** an unexpected crash in one listener's build no longer stops the others
  (decision 0027).
- **EAR-B39 (fa52ee6):** after the primary, the listener who has waited longest builds first, so the
  spend cap does not always stop the same people (decision 0028).
- **EAR-B40 (bf1b91d):** voice clips are deleted 7 days after last use, and when an account is deleted
  (decision 0029, migration 0033).
- **EAR-B41 (08de3da):** new colours, Schibsted Grotesk and shared page parts (decision 0030).
- **EAR-B42 (41193d0):** each story carries a section and length, on the web and in the API.
- **EAR-B43 (71dabc2):** the new home page. Pictures in `docs/screens/EAR-B43/`; spec
  `docs/specs/home-page.md`. Two fix rounds; tester and reviewer PASS.
- **CI:** green on 380f49c, which covers the whole run.
- **Needs Peter:** the run's five entries in `work/BLOCKED.md` are answered (2026-12-25). Still his to
  do: a new sample episode, from a non-primary listener's episode.
- **Merge in two pieces:**
  1. **The morning run, up to bf1b91d** (EAR-B37 to EAR-B40; B37 is not on main yet). Merge it after
     07:00 ET. It has migration 0033, and two new sentences on `/privacy` to approve first. To cut it:
     `git push origin bf1b91d:refs/heads/safe-mornings`, then open a PR from that branch and merge it
     with a merge commit, not a squash, so `loop/public` still lines up with main.
     The next morning's `earbrief-run` log should:
     - look as it does today and end `status=published`;
     - have one audio cleanup line counting voice-cache files, a large number the first time;
     - have no "build order not used", "voice cache cleanup skipped" or "database check failed".
       "connection refused, trying once more" is harmless if the listener still publishes.
  2. **The new look** (EAR-B41 to EAR-B43): **ends at 380f49c**, so later commits, run 14's included,
     stay out of it. To cut it: `git push origin 380f49c:refs/heads/new-look`, then a PR and a merge
     commit, as above. Any time after that morning looks right.
     No migration, secret or infra change. Pages other than the home page have the new colours and
     type but keep their old layouts until Phase J.
- **After merge:** the EAR-B37, B38, B40, B41 and B43 items in `docs/checklists/after-merge.md`.

**Twelfth run, finished 2026-12-15.** Phase H: EAR-B37 done. The draft PR is now **#3**
(`gh pr checks 3`); PR #1 is merged. origin/main has nothing loop/public lacks; the loop merged
nothing.

- **EAR-B37 (963101e), In Review.** Every action in `.github/workflows/` is on its Node 24
  release: checkout v7, setup-node v7, configure-aws-credentials v6, build-push-action v7,
  setup-buildx-action v4. amazon-ecr-login v2 already ran on Node 24 and is unchanged.
  - **setup-uv is pinned to the exact `v10.4.2`**, not a major (decision 0026): setup-uv has
    published no major or minor tags since v8.0.0, so `@v10` does not exist. The story's "pinned to
    a major" yields here to "current major on Node 24". Bumping it is now a manual edit.
  - Nothing else changed: same inputs, no new steps. Breaking changes from each major were read
    against our inputs (decision 0026's table). setup-uv no longer prunes its cache (v9); left as is.
  - Implementer DONE (narrowed run 9 passed, `== all checks passed`); no tester, per the plan;
    reviewer PASS. No paid calls.
- **CI on 963101e:** the PR's **image build passed with no annotations** (run 49720835851;
  the last image run on main had the "Node.js 20 is deprecated" warning). **CI and ci-gate were still
  running** when the run ended (the test job takes about 18 minutes, and the loop does not wait).
  The summary commit starts a new CI run. **Before merging:** `gh pr checks 3` must be green on the
  summary commit, and the CI run's annotations must show no Node 20 warning
  (`gh api repos/peter3605/earbrief/check-runs/<job id>/annotations`). If CI is red, restart the loop:
  it runs an `EAR-B37-ci` fix round first.
- **Needs Peter:** nothing new in `work/BLOCKED.md`.
- **After merge** (`docs/checklists/after-merge.md`, EAR-B37): watch the first `image.yml` run on
  main. The AWS sign-in, ECR login, push and SSM deploy only run on main, so the PR cannot prove
  them. If the AWS step fails, put `configure-aws-credentials` back to `@v4`.
- **Merge:** one piece, a979eca..the run's summary commit (`git log a979eca..origin/loop/public`):
  139b5b7 (plan), 963101e (EAR-B37) and the summary commit. Workflow-only: no runtime, migration,
  secret or infra change.

**Republished, 2026-12-10 (Peter, outside a run).** `peter3605/earbrief` is now public with a
scrubbed history; the old repo is the private, archived `peter3605/earbrief-archive`. Every commit
hash in this file before this note is from the old history; `git log --grep` finds the new one by
message. The draft PR is now **#1** (`gh pr checks 1`), not #60. Merge 3 is on main as eb74780.
Merge 4 ends at cf1d5e2 (EAR-B36); merge 5 runs from 5225398 (EAR-44) to the tip of `loop/public`.
`email-worker/.wrangler/` is now in `.gitignore`.

**Eleventh run, finished 2026-12-10.** Phase G: EAR-47d done. EAR-47 stays Blocked, as planned
(only its "Last session" changed on the board). The loop merged nothing; origin/main has nothing
new since the tenth run.

- **EAR-47d (b9b232f), committed as `EAR-47: ...`.** `GLOBAL_DAILY_SPEND_CENTS: "300"` now sits
  once in the shared `*settings` block of `box/docker-compose.box.yml`, not on `worker` and `tick`.
  So `jobs` (first episodes) has the same cap.
  - Only the cap moved. `jobs.py` parses `LISTENER_CONCURRENCY` via `RunLimits` but never uses
    it, and does not read `AUDIO_CLEANUP`; both stay on `worker` and `tick`, values unchanged.
  - `web`, `check`, `check-tick` and `oneshot` (`worker --dry-run`) now receive the variable but
    never read it.
  - EAR-47c's two tests run for `worker`, `tick` and `jobs`. README updated.
  - Implementer blocked once: its narrowed run was too wide for 600 s. Answered by narrowing to the
    three compose test files (no `src/` change). Then 107 passed, `== all checks passed`. No tester,
    per the plan; reviewer PASS (re-ran the same 107). No paid calls.
- **CI: not run.** GitHub Actions refused to start any job on b9b232f and 7db3309 (billing:
  failed payment or spending limit). The last green CI is df4ceb3. **Needs Peter:** fix billing,
  re-run CI on the summary commit (`work/BLOCKED.md`). Merge 5 waits for that green run.
- **After merge** (`docs/checklists/after-merge.md`): the EAR-59 "give `jobs` the cap first"
  warning is gone; the EAR-56 item says the cap is shared by every episode-building service.
  The other tenth-run items stand (three mornings at 0.86, no global-cap warning).
- **Merge 5:** 24fb932 through this run's summary commit: 24fb932, 16a87a5, 8e76f25, f6226d1,
  04be95c, fb52518, ebd1018, df4ceb3, b9b232f and the summary commit (`git log bf0371e..<summary>`).
  Merge it whole, once CI is green on the summary commit (`gh pr checks 60`). Runtime changes: the
  clustering default 0.86 and the 300-cent cap for `worker`, `tick` and `jobs`. No migration, no
  new secret, no infra change.

**Tenth run, finished 2026-12-10.** Phase F: both tasks done. EAR-47 stays blocked, as Peter
decided. The loop merged nothing. origin/main gained f61b051 (merge 3 of 5), plus e3da501
(ci-gate.yml) and 5894444 (launch-control.json), which touch no Phase F file. They were left
untouched.

- **EAR-44 (04be95c, on top of 24fb932), In Review. EI-1: `DEFAULT_THRESHOLD` is 0.86, Peter's
  choice** (decision 0024).
  - The eval's close-call step is gone. `metrics.md` reports the 0.95 rule's pick (0.90) as one
    line and names the threshold in use.
  - Re-clustering the snapshot gives 0.82 vs 0.86: multi-source stories 154 → 110.
  - `eval/cluster_pairs/README.md` has a "Decision" section. DESIGN.md changed only at Stage 3
    step 1 and open question 2.
  - One fix round: a CLI help string still said "recommended". Tester PASS (157 passed), reviewer
    PASS. No paid calls; replay unaffected.
- **EAR-47 (fb52518), still Blocked.** `GLOBAL_DAILY_SPEND_CENTS: "300"` is set for `worker` and
  `tick` in `box/docker-compose.box.yml`. The code default is unchanged: unset means no cap.
  - The public-site test whose premise was "no cap on the box" is replaced. New tests require a
    positive cap on both services and check that `run.py` reads it as 300.
  - Tester PASS (187 passed), reviewer PASS.
  - The review found that the `jobs` service reads the cap but does not set it. It is off today, so
    nothing breaks; the after-merge EAR-59 item now says to give `jobs` the cap before turning on
    `FIRST_EPISODE_JOBS`.
- **Needs Peter:** nothing new beyond the after-merge items. Both Needs Peter entries for this run
  are answered.
- **After merge** (`docs/checklists/after-merge.md`):
  - Watch the first three mornings at 0.86: stories, multi-source, eligible and segment counts,
    episode length, and any event airing twice. If episodes run short, set
    `CLUSTER_THRESHOLD=0.82`.
  - Check the first morning shows no global-cap warning.
  - Before turning on `FIRST_EPISODE_JOBS`, give `jobs` the cap.
  - EAR-47: after launch, three mornings of real listeners, then a new snapshot.
- **Merge 5:** 24fb932 through this summary commit. That is 24fb932, 16a87a5, 8e76f25, f6226d1,
  04be95c, fb52518 and the summary commit; `git log bf0371e..<summary>` lists them.
  - Merge it whole, so main never runs at 0.92.
  - Merge it only once CI is green on the summary commit: `gh pr checks 60`.
  - Runtime changes: the clustering default (0.86) and the box's spend cap (300). No migration,
    no new secret, no infra change.

**Ninth run, finished 2026-12-10.** Phase E: EAR-B36 and EAR-44 done; EAR-47's measurements are
committed and the story is blocked. Nothing was merged by the loop. origin/main has 3fc3915,
a36636c and 5894444, which loop/public lacks; it was left untouched.

- **EAR-B36 (bf0371e), In Review.** Every `scripts/*.sh` and `box/deploy-box.sh` is shellchecked in
  CI through `tests/test_shell_scripts.py`; CI fails if shellcheck is missing. CI is green on bf0371e.
- **EAR-44 (24fb932), In Review. EI-1 threshold change: `DEFAULT_THRESHOLD` 0.82 → 0.92.**
  - 198 cross-outlet pairs from the snapshot, 18 per 0.02 bin, with private items excluded. Two
    blind agent labellers agreed on 193; I settled 5. Precision is weighted by bin population.
  - Precision is 0.95 or more first at 0.90; 0.88 gives 0.930, so the call is close and the rule
    took 0.92.
  - Re-clustering in memory: multi-source stories 154 → 47 (110, 85 and 68 at 0.86, 0.88 and 0.90).
  - No paid calls; replay unaffected.
  - **Needs Peter:** confirm 0.92, or take 0.90. 0.92 is outside the sampled range, and 92% of
    stories need a second outlet to air.
- **EAR-47 (16a87a5), Blocked.**
  - What the snapshot supports, from 10 days and one listener: run cost median 19.86 cents, max 23.01
    (shared and per-listener cannot be split); per-listener stages median 79 s, max 117 s; whole run
    at most 1,038 s.
  - No code default changed.
  - Blocked: no day has a second listener (the story needs 3).
  - **Needs Peter:** add a test listener, take a new snapshot after 3 mornings, and decide on
    `GLOBAL_DAILY_SPEND_CENTS` (300 proposed).
- **After merge** (`docs/checklists/after-merge.md`): watch the first three mornings at 0.92 (story,
  eligible and segment counts, episode length, an event airing twice), and the EAR-47 listener step.
- **Merge 5:**
  - Safe: 2a08284 (plan) and bf0371e (EAR-B36, tests and docs only).
  - 24fb932 (EAR-44) changes production clustering. Merge it on its own, only after Peter answers
    the 0.92 question, and only once CI is green on it. Setting `CLUSTER_THRESHOLD` in
    `box/docker-compose.box.yml` overrides it without a code change.
  - 16a87a5 (EAR-47) is an eval script, tests and README only, with no runtime change; it can join
    with bf0371e once CI is green.
  - Check `gh pr checks 60` for 24fb932, 16a87a5 and the summary commit before merging.

**Eighth run, finished 2026-12-09.** One task, EAR-B33, done. Nothing merged by the loop.

- **EAR-B33 (5043803), In Review on the board.**
  - The judge gets each segment's spoken label, and its transitions rubric treats the labels as the
    transitions.
  - New: `scripts/record-replies.sh --missing-only` (spec `docs/specs/record-missing-only.md`).
  - One missing-only recording. Only the three judge calls went live. Every script reply is
    byte-identical to the previous recording. Cost: at most ~6.9 cents; the cap's count includes
    replayed tokens, so this overstates it.
  - Narrowed run: 130 passed. Tester PASS, reviewer PASS.
  - Fix round 1 (test-only): the new shellcheck test now fails in CI if shellcheck is missing. I
    checked that diff myself.
- **Stash 21e571d** (the first round's failed recording) is superseded. Peter cleared it and the four
  older stashes (EAR-62, 48, 46, 45) on 2026-12-09; there are no stashes now.
- **Blocked:** unchanged. EAR-44 and EAR-47 still need a snapshot.
- **Needs Peter:** answered 2026-12-09: yes, groomed as EAR-B36, for the ninth run with EAR-44 and
  EAR-47.
- **After merge:** nothing new. Watch the first mornings' transitions scores in the run log.
- **Merge 4:** a7d41ad (plan only) and 5043803 can join merge 4, after 6bacf17 and once CI on this
  summary commit is green. 5043803 has no migration, setting or infra change. In production it
  changes only the judge's prompt and input, and so the judge's scores. The rest is tests, fixtures
  and the local recording script.
- **CI:** 6bacf17 is green. 5043803 and this commit were pending when the run ended; check
  `gh pr checks 60` before merging.

**Seventh run, finished 2026-12-09.** Every task in Phase D of `PLAN.md` is `done` or `blocked`.
Nothing is merged; `origin/main` is at 3fc3915 (merge 1 of 4), unchanged by this run.

**Done:**
- EAR-64: staging (362e15c), In Review on the board. `deploy.sh` runs a fake-provider morning on the
  new image against `earbrief_staging` and deploys production only if it publishes and the feed
  serves the episode. It stays off until `/earbrief/staging/DATABASE_URL` exists. The infra part is
  Peter's: `docs/checklists/apps-infra/EAR-64.md` (login and database, two SSM parameters, the
  deploy document timeout from 900 to 1800 s, in that order).
- EAR-53 prep (e5a8b71): `docs/checklists/apps-infra/EAR-53.md`, the SES setup for
  earbrief.peterho.dev with a draft production-access request. Board story untouched.
- EAR-67 prep (e5a8b71): `docs/checklists/launch.md`, launch day in order. Board story untouched.

**Blocked:**
- EAR-B33: the re-recorded replies fail replay from live script-model variance, and a second
  `record-replies.sh` run needs Peter's OK (BLOCKED.md; resume with `git stash apply 21e571d`).
- EAR-44 and EAR-47: no pg_dump in `var/snapshots/`.

**Safe for the next merge** (on top of what is already on main, once CI is green on e5a8b71):
- 49c3238 and e5a8b71: plan and docs only.
- 362e15c (EAR-64) plus its CI fix (the commit after the summary): safe before the infra patch. With no staging parameter the deploy prints
  `staging: not configured ...` and runs as before. Merge it on its own and read that line in
  the first deploy's log. The workflow now waits up to 1860 s, but the document still stops
  at 900 s until the patch is applied, so a hung deploy fails as it does today.

**CI:** the push of the summary commit failed `build` at shellcheck: CI's newer shellcheck flags
SC2015 in step 0b, which the local 0.12.0 passed. Fixed in the EAR-64 CI round (brief
`work/tasks/EAR-64-ci.md`): two `&& ... || true` chains became `if` blocks, with no behaviour change
and 40 tests passing unedited. I checked the 6-line diff myself instead of running a separate test
and review round. **Merge EAR-64 together with this CI fix commit, never 362e15c alone.** CI for
the fix was pending when the run ended; check `gh pr checks 60` before merging.

## Earlier summary

**Fifth and sixth runs, finished 2026-12-09.** Every task in `PLAN.md` is `done` or `blocked`.
Everything is on `loop/public` in draft PR #60. Nothing is merged.

**Done (In Review on the board; "no story" = not on the board, see Needs Peter):**
- Fifth run:
  - EAR-69: test shards (5c78348).
  - EAR-68: DC traffic and weather only for the primary listener and those who picked it (8b75d77).
  - EAR-B28 part 2: the iOS player (0f461f7).
  - EAR-B29b: chart counts every signal (dd7c170).
  - EAR-B29c: DESIGN §9 and G2 (079998c).
- Sixth run:
  - EAR-B26d: 401 `unauthenticated` for a bad bearer on /api/v1, and the app signs out on it
    (9d45ee1).
  - EAR-B30 part 2: the iOS "Sources and why" sheet (2d50056).
  - EAR-B34: concurrent first Apple sign-in, key-fetch logging, the job timeout branch (b71f0fe).
  - EAR-B35: amber "late" and a hover outline on the publishing chart (0076e60).
  - EAR-B30c, no story: web wording "Backed by 1 source" (bcc4b10).
  - EAR-69b, no story: nine shards with 2x headroom, each 106-184 s at load 2-7 (6cade10). CLAUDE.md
    rule 14 now says 9.
  - EAR-69c, no story: test cleanup can no longer be broken by a stopped run's leftovers (439ddb3).

**Blocked:** only EAR-44, which still needs a production snapshot.

**Needs Peter (new, at the top of `work/BLOCKED.md`):**
- Groom EAR-B30c, EAR-69b and EAR-69c onto the board, or leave them as loop follow-ups.
- The Docker stop on 2026-12-09 is resolved.
- Older entries are unchanged, among them the DESIGN thumbs-only passages (EAR-B29c) and §18.1/§18.8
  (EAR-B32).

**CI:** green through 6cade10, which contains everything except EAR-69c. The runs for b71f0fe and
0076e60 were cancelled by later pushes; bcc4b10, which contains both, passed. The run for 439ddb3
(EAR-69c, tests only) and for this summary commit was still going when the run ended. Check it
before merging.

**After merge:** `docs/checklists/after-merge.md`. New items:
- B30b: check the "Sources and why" sheet on a device;
- B35: re-run axe on `/admin/metrics` in light and dark mode.

**Merging in pieces:** the pieces (a) to (g) listed below still stand. No migration was added after
a652676. Then:
- (h) `079998c`: the fifth run (shards, EAR-68, the iOS player, B29b, B29c).
- (i) `439ddb3`: the sixth run. The API's 401 change (B26d) and the app's sign-out on it ship
  together here. An app build from before B26d still treats a dead session as an error, which is
  harmless.

### Fourth run's summary

**Fourth run, finished 2026-12-05.** Every task in `PLAN.md` is `done` or `blocked`. The work is on
`loop/public` in draft PR #60. Nothing is merged.

**Done this run (In Review on the board, unless noted):**
- EAR-61b, EAR-57b, EAR-59b.
- EAR-B26, the JSON API with Sign in with Apple (4753a2c, 31e9c2e, 98125b5).
- EAR-B27, the SwiftUI app (31cece1, 88b1d13).
- EAR-B28 part 1, the listen-events table and route (ca0a3ec).
- EAR-B29, learning from app events (eca7283, plus the CI fix 838206c).
- EAR-B30 part 1, sources and why on the server, API and web (a652676).

**Blocked (`work/BLOCKED.md`, "Blocked tasks"):**
- EAR-B28b, the iOS player: one tracker bug is left, the gaps between chapters. The fix rounds are
  used up. Stash `dc2a3bd`. Needs your OK for a third round. EAR-B28 is Blocked on the board.
- EAR-B30b, the iOS "why" view: waits on B28b. Nothing is stashed. EAR-B30 is Blocked on the board.
- EAR-B29b, the seed-versus-learned chart counting signals: a permission guard refused the
  implementer's lint fix, so its tests never ran. Stash `09c8c3c`. Not on the board yet.
- EAR-44: still needs a production snapshot.

**Needs Peter (new this run, at the top of `work/BLOCKED.md`):**
- The B29b guard refusal.
- A third fix round for B28b.
- DESIGN §9 and G2 still describe thumbs only.
- 404 or 401 for a bad bearer token.
- B26a follow-ups.

Older entries are unchanged.

**CI:** option (b): a green CI run on a pushed commit stands in for the full local suite.
- The last green run is ca0a3ec.
- The runs for eca7283, 838206c and a652676 were cancelled by the next push. The run for this
  summary commit is the first full check of B29 and B30a. Check it before merging those pieces.

**After merge:** `docs/checklists/after-merge.md`:
- B27: signing, TestFlight and the device checks;
- B29: the App listening section;
- B30: "Sources and why" on `/account`.

**Merging in pieces:** see the third run's list below for everything up to 679045f. Then:
- (e) `98125b5`: the JSON API (EAR-B26). It has migration 0030, so merge it outside 05:00–07:00 ET.
- (f) `ca0a3ec`: the iOS app and the listen-events route (EAR-B27, B28a). This piece has a
  migration, so merge it outside 05:00–07:00 ET.
- (g) `a652676`: learning from app events and sources and why (EAR-B29, B30a). Merge it only after
  its CI is green.

### Third run's summary

**Third run, finished 2026-12-04.** Every task in `PLAN.md` is `done` or `blocked`. The work is on
`loop/public` in draft PR #60. Nothing is merged. (The first run's summary is in the Log, 2026-12-01.)

**Done this run (in review on the board):**
- EAR-51: the topic catalog.
- EAR-54 to EAR-60b: accounts with magic-link sign-in, the waitlist and invites, the global spend cap,
  the shared layout, onboarding, first episodes, the account pages, and account deletion.
- EAR-61 and EAR-66: the public site and the admin listeners view.
- EAR-B32, in two commits: each listener's time zone (6a3c203), then the hourly delivery tick
  (fb2fe7d). The tick is behind `DELIVERY_BY_TIME_ZONE`, which is off by default.

**Blocked (details in `work/BLOCKED.md`, "Blocked tasks"):**
- EAR-B26 (the iOS API): needs `pyjwt[crypto]`. Run `uv add 'pyjwt[crypto]'` on `loop/public`,
  commit, and set B26 back to `todo`. EAR-B27 to EAR-B30 wait on it and were not started.
  XcodeGen and xcodebuild are installed.
- EAR-61b (public site trust wording, split from EAR-61): confirm the split and groom it.
- EAR-44: still needs a production snapshot in `var/snapshots/`.

**Needs Peter (open entries in `work/BLOCKED.md`):**
- EAR-B32: DESIGN §18.1 and §18.8 still describe one 05:00 ET run.
- EAR-57: a metrics-page accessibility follow-up.
- Formula 1's feed has no entry dates.
- When the old `?t=` links stop working (EAR-60).
- EAR-59: a narrowed test expectation, and its follow-ups.
- Agent shell hygiene: wait loops left orphaned. I cleaned them up, and nothing is running now.

**After merge:** `docs/checklists/after-merge.md`. The largest item is EAR-B32's apps-infra change
(`docs/checklists/apps-infra/EAR-B32.md`), in this order:
1. Deploy.
2. Add the hourly timers.
3. On one day, outside 04:45–07:00 ET, set the flag and remove the ET timers. The silent-run alarm
   moves to `Job=tick` in the same step.

**Merging in pieces (all after cfb54b2):** the history is linear. To take a prefix, branch at a
commit and merge that branch.
- (a) `da25c5c`: the docs and legal drafts (EAR-62a, EAR-39b, EAR-45, EAR-46, EAR-48, EAR-62) and
  the topic catalog (EAR-51).
- (b) `964cc47`: accounts through account deletion (EAR-54 to EAR-60b). Keep deletion with accounts.
- (c) `4332ee8`: the public site (EAR-61) and the admin listeners view (EAR-66).
- (d) `679045f`: time-zone delivery (EAR-B32), with its CI fix. It changes nothing until the flag is set. Merge any piece that contains migration 0023 outside 05:00–07:00 ET (see after-merge).

## Now

2026-12-30: seventeenth run: EAR-B52, EAR-B53, EAR-B50b, then stop. EAR-B52 is done (8f21c72). EAR-B53 is done. **Next: EAR-B50b** (brief to write).
CI runs on PR #3 again (a3ca1bc). origin/main has nothing `loop/public` lacks.
Next free decision number: 0043; next migration 0035. iOS checks: `scripts/ios-test.sh`, not in CI.
Agents prefix test runs with `caffeinate -i`. EAR-B50b has no story on the board (checked 2026-12-30).

## Log

- 2026-12-30 EAR-B53 done, no fix rounds: sign-in, no-invite, no-listener, two sign-up steps and the connect screen (decision 0042). iOS 470 passed, `== ios checks passed`; review PASS. Its small points (sample launch check run twice, a wrong comment, Return on the paste field) go into EAR-B50b.
- 2026-12-30 EAR-B52 done in fix round 3: late replies after sign-out change nothing, a saved zone shows at once, the zone list offers only names the server takes, email spacing, Making row colours. iOS 444 passed, `== ios checks passed`; Python narrowed 820, `== all checks passed`; review PASS. The tester's one FAIL was a picture caught mid-spinner, retaken. Stash `EAR-B52 blocked` (aa8b21f) is superseded by the commit and can be dropped.
- 2026-12-30 seventeenth run started. Peter allowed B52's third round, confirmed the B50b split and cleared the PR conflict.
- 2026-12-30 EAR-B52 blocked after two fix rounds: tester PASS, review found late replies after sign-out not ignored. Stash aa8b21f. EAR-B53 is not started
  (it depends on B52); its brief, decision 0042 and spec text (`work/b53-spec-draft.md`, to append to `docs/specs/ios-app.md`) are ready.
- 2026-12-30 EAR-B51 done after two fix rounds (overflow at large text; the sheet's colour strip and a missing reload spinner). 386 iOS tests, `== ios checks passed`.
  Decision 0040. Differs from the drawing on purpose: a download row, the "checked" sentence, no clearing of a rating. Carry into B52: "Topics tab" comments
  (`TopicList.swift`, `TopicsModel.swift`), "In your own words" title cut at the largest text. Into B53: `.themedRows()` missing in `OnboardingView` and `SignInView`.
- 2026-12-29 EAR-B50 done after two fix rounds and a split (EAR-B50b, blocked, stash 7254ff3). Decision 0039. 347 iOS tests, 240 Python, tester and
  review PASS. To carry into EAR-B51: an old saved `missed` shows as today's (`TodayState.swift:44`, `TodayView.swift:33`); sample delivery words are not the server's.
- 2026-12-29 EAR-B49 done, no fix rounds (one follow-up: a failed stream can be played again). Decision 0038. 276 iOS tests, tester and review
  PASS, pictures compared. The review's `HomeView` point goes to EAR-B50, its sign-in form rows to EAR-B53.
- 2026-12-29 EAR-B57-ci: CI was red on 7bd7a5a and `main` (page render script only). Fixed in 28b2975. PR #3 now conflicts with `main`
  (squash merges), so no CI runs here until Peter merges `main` in (`BLOCKED.md`); full local shards at the end of the run instead.
- 2026-12-28 sixteenth run started: Phase L. "Made for you each morning" stays (Peter).
- 2026-12-28 fifteenth run started: Phase K.
- EAR-B55 done after two fix rounds (undoing a flip lost an older change; a save waited for a script being written). Narrowed suites
  green, CI stands in for the full run. One comment line (`onboarding.py:8`) moved to EAR-B57.
- EAR-B56 done, no fix rounds (three small wording corrections after review). Decision 0036. Narrowed suites green, CI stands in for
  the full run. Screenshots in `docs/screens/EAR-B56/`. The home page headline question is under "Needs Peter".
- EAR-B57 done (988e522), two fix rounds. The reviewer saw that raising at the DOCTYPE does not stop the parser, so entities were still
  expanded. Slicing the input (round 1) did not close it; putting back the byte search that my brief had removed (round 2) did.
- 2026-12-25 fourteenth run started: Phase J.
- 2026-12-25 EAR-B43 done (71dabc2). Fix round 1: non-finite numbers and null titles in `episode.json`, a gap above the footer in tall windows, the outlets claim test. Fix round 2: a stronger rating claim test, the marked row clears on an audio error. The tester once ran alongside the implementer by the orchestrator's mistake; that FAIL was void and it was rerun. Tester PASS, reviewer PASS. Known and left: while Chrome retries a cut download the row stays marked. No paid calls.
- 2026-12-24 EAR-B39 done. After the primary, longest wait builds first, ties by a hash of date and id (decision 0028); a refused concurrent connect is retried once; `DEFAULT_SHARDS` 9 to 12 because B38's and B39's test files were unrecorded. One fix round. No paid calls.
- 2026-12-24 EAR-B42 done. Section per story from `config/sections.yaml` (`docs/specs/story-sections.md`), in the player context, the episode detail and the list. Tester PASS (621, iOS checks passed), reviewer PASS, no fix round. An older EI-4 gap found by reading: logged under Needs Peter. No paid calls.
- 2026-12-24 EAR-B41 done. New tokens, Schibsted Grotesk self-hosted, shared parts (decision 0030). Two fix rounds: section colour hidden by `.card`, one-letter-wide headlines on the 375 player, then /admin overflow and two alignment items. Tester PASS after round 1, reviewer PASS; round 2 made after the review, 207 passed and checked in screenshots. Finals in `docs/screens/EAR-B41/`. No paid calls.
- 2026-12-24 EAR-B40 done. Voice clips are pruned 7 days after last use in the morning cleanup, and queued for removal on account deletion (`cache_deletions`, migration 0033, decision 0029). Tester 374 passed; reviewer PASS; its one should-fix (stream the segment read) made after review, 47 passed. No paid calls.
- 2026-12-24 CI on 58e4efb (EAR-B38) hung: `test_fallback.py` held a lock the new spend read waits on. Fixed in 69e7cbd (test setup only), CI green. Lesson: `test_fallback.py` belongs in the narrowed list of any `run.py` change.
- 2026-12-24 thirteenth run: EAR-B38 done. Crashes are contained for every listener in the morning run and the tick; real spend recorded; decision 0027. Tester PASS (287 passed, narrowed), reviewer PASS; no fix rounds. No paid calls.
- 2026-12-24 thirteenth run started: Phase I (EAR-B38 to EAR-B43).
- 2026-12-24 planning (plain session, not a run): stories EAR-B38 to EAR-B53 created on the board, design files added, runs 13 to 15 planned.
- 2026-12-15 twelfth run: EAR-B37 done (963101e). Actions bumped per decision 0026 (setup-uv exact v10.4.2: no major tags since v8). Versions read via `gh api` (releases + action.yml runs.using at each tag). Implementer DONE (9 passed, narrowed), no tester (plan), reviewer PASS; reviewer's after-merge item added. New draft PR #3. Image build green, no annotations; CI/ci-gate pending at end of run. No paid calls.
- 2026-12-10 eleventh run: EAR-47d done. GLOBAL_DAILY_SPEND_CENTS "300" moved into the shared *settings block (once), removed from worker and tick; jobs now has it. Only the cap moved: jobs.py never uses limits.concurrency and does not read AUDIO_CLEANUP. web, check, check-tick and oneshot (worker --dry-run) receive it but never read it. EAR-47c's two tests parametrized over worker, tick, jobs. Implementer BLOCKED once (narrowed run too wide for 600 s; answered by narrowing to 3 files, no src change); then DONE, 107 passed. No tester (plan); reviewer PASS. after-merge EAR-59 warning removed, EAR-56 item reworded. No paid calls.
- 2026-12-10 tenth run: EAR-47c done. GLOBAL_DAILY_SPEND_CENTS "300" on worker and tick; the public-claims premise test replaced by one requiring a positive cap on both, plus the tester's 300-through-RunLimits test. Tester PASS (187 passed, narrowed), reviewer PASS. Review note: the jobs service reads the cap but does not set it (off today); logged in after-merge.md under EAR-59. EAR-47 stays blocked.
- 2026-12-10 tenth run: EAR-44f done. DEFAULT_THRESHOLD 0.86 (decision 0024); choose_threshold reports the 0.95 pick (0.90) only; recluster 0.82 vs 0.86: multi-source 154 -> 110. Fix round 1: metrics CLI help still said "recommended". Tester PASS (157 passed, narrowed), reviewer PASS. No paid calls; replay unaffected.
- 2026-12-09 ninth run: EAR-B36 done: tests/test_shell_scripts.py shellchecks every scripts/*.sh and box/deploy-box.sh (globbed); old record-replies-only test removed. Tester PASS (59 passed, narrowed), reviewer PASS; one small fix round (SC1091 reason comment, path ids) checked by me.
- 2026-12-09 eighth run: EAR-B33 done (5043803): missing-only mode built, one missing-only recording (judge calls only), tester and reviewer PASS, one test-only fix round.

- 2026-12-09: EAR-64 CI round: shellcheck SC2015 in step 0b (CI's shellcheck is newer than local 0.12.0); fixed with if blocks, tests unedited.

- 2026-12-09: EAR-64 done after one fix round (review blocker: SSM read before AWS_REGION was set, which would have failed every deploy). Tester 68 passed on the narrowed run; reviewer PASS. Infra checklist written; after-merge entry added.

- 2026-12-09 seventh run: started. Added Phase D to PLAN.md. var/snapshots/ absent: EAR-44 stays blocked, EAR-47 marked blocked (left as it is, per Peter).
- EAR-B33 blocked: built and its tests pass, but the one allowed recording drew a tech-and-politics script keeping 3 of 6 stories (replay min 4). Live script-model variance, not the judge change. Stash 21e571d; Needs Peter asks for a second recording.

- 2026-11-30: run started. origin/main has nothing loop/public lacks. No PR yet. var/snapshots/ absent (EAR-44 will block).
- EAR-37 done: notes open with feedback + player links using the request's token. Fix round 1: README test command only (reviewer had passed). DESIGN §8 example puts the feedback link last; fix in EAR-45.
- EAR-39 done: candidate_outcomes table (0018), candidates.py, `admin why`. Fix round 1 folded in: whole log build under the savepoint, listener id in the warning, new outcome `dropped_script`, caps recorded when the loop skips (spec updated). Accepted label-only edges: topic_floor-then-cap logs the cap; grounding-fail-then-validation-drop logs dropped_grounding. TTS drops leave the row `picked`: decide in EAR-66's brief whether TTS updates rows. Migration 0018 was edited before commit; local loop DB needs FRESH_DB=1 once.
- EAR-38 done: New York Post NFL/NBA/NHL and Pro Football Talk added at 0.80 (proposed). Tester found laundering holes (feeds of one publisher counted separately; credit "ESPN" ≠ "ESPN NFL"), fixed per decision 0001: `sources.publisher` (migration 0019) and credits mapped through a feed→publisher alias map, so counts only fall. Two fix rounds. Nits left: README lines ~183-186 don't say credits are also mapped (fold into the next README touch); `test_a_source_without_a_publisher_is_its_own_outlet` is weak (covered by a tester test). docs/v0-notes.md is not in this worktree.
- EAR-40 done: MEDIA_SIGNING_KEY (unset = as today) signs /audio and /chapters per docs/specs/media-urls.md; feed enclosure, podcast:chapters and player emit ?s=; uvicorn access log redacts s. HEAD on /audio stays 405. Fix round 1: docs and test placement only. Needs Peter: SSM key (apps-infra/EAR-40.md), Caddy URI logging question.
- EAR-41 done: ingest sends one ntfy alert per source it auto-disables, after all source rows are written, via `alert_best_effort`; any alert failure is logged, never raised. Passed first round. Nits for the next README/ingest touch: README ~826 test command `-k disable` should be `uv run pytest tests/test_ingest.py`; the alert text says "after 5 consecutive failures" (constant) rather than `outcome.fail_count`. Alerts go out before the caller commits (accepted).
- EAR-42 done: follow_up weight 0.10 (decision 0002): a story whose parent this listener thumbed up (latest rating wins, parent aired in an earlier episode) gets the bonus; `Weights.follow_up` defaults 0 so old ranking files score as before; no-profile scores now scale by 1/0.70 (order unchanged). Review found replay leakage (later ratings counted): fixed with a `rated_before` cutoff on the loaders. Two fix rounds. DESIGN §7 wording is a Needs Peter entry. Open: README has no Stage 4 (rank) section; worth one when a story touches ranking docs.
- EAR-43 done: sections from the source's first topic via `config/sections.yaml` (default "the news"); code prepends `In <section>: ` after grounding and the judge; the open is model-written and code-checked (date, every section, handoff), falling back to a template; the lead is the most important pick with 2+ independent sources (decision 0003, departs from DESIGN §4 until EAR-45). Replies re-recorded once (34,325 tokens, ~6.9 cents). Two fix rounds: a rejected judge rewrite no longer marks the template as used; the kept-path log names the reason. Open: the judge still scores "transitions" though code now speaks the labels (Needs Peter entry); the open check doesn't reject a section that doesn't air; `_judged` checks a kept rewrite's open twice (tidy-up). The tester ran `uv run pytest -k rewrite` once outside scripts/test.sh (no DB; noted).
- EAR-44 blocked: no production snapshot in var/snapshots/ (BLOCKED.md). Nothing built or stashed.
- EAR-45 blocked: the implementer's `scripts/test.sh` was refused by the permission check ("Undermining Oversight"), so the change is untested; not retried. Work stashed as `EAR-45 blocked` (8c141fca9902098da2fe698dceb416666cdddc00): DESIGN v0.3, demo step 8, one web test, brief and report.
- EAR-46 blocked: the orchestrator wrote DESIGN §18 (public product), and §2/§5.1. The tester failed it twice: EI-11 defaults and a dependency, fixed; then an unfinished suite run, plus small fixes. Then the first review asked for changes: a blocker on §18.4's single-source wording, and should-fixes in §18.9 and §18.6/18.8. Fix rounds were spent and there was nothing separable to split. Stashed as `EAR-46 blocked` (889ae268a74b15879936793bae8a1c4bfaec9226). Blocks EAR-54, 56 and 57, and through them 55, 58, 59, 60, 61, 66 and Phase C. Doable now: EAR-48, 50, 51, 62, 65.
- EAR-48 blocked: docs/source-terms.md built (36 rows, 11 tests, suite 1261 passed; run by the orchestrator because testers' runs were cut off at turn end). Tester failed round 1 (ESPN MLB replacement was the same publisher) and round 2 (NBCUniversal quote was from the account section); review then asked for changes (aggregator replacement candidates, stale Method). Stashed as `EAR-48 blocked` (a46e4df2e22c908b44c4e7e6ee1f97e80c94df5c). Blocks EAR-51. The implementer reworded NPR notes ('went unread') to dodge a tester check whose label map lacked NPR; NPR was in Method all along, and the tester widened the check.
- EAR-50 done: email items private to the primary (raw_items.listener_id, migration 0020); each listener's view of a story (visible members, representative item, counts) computed at candidate load; segments.item_id read by the feed, feedback, admin, chapters, /listen and profile (spec private-items.md, decision 0004). One fix round: a visible canonical item stays the representative. The orchestrator ran the suite (1265 passed) because the tester's runs were cut off. The review passed with a should-fix (a spec gap): a non-owner still gets the stored last_seen_at and embedding. Added as EAR-50b (plan change), with a Needs Peter entry to groom it.
- EAR-50b done: for a story with a member hidden from the listener, last_seen_at comes from the visible members (window-checked in load_candidates) and embedding from the representative; the primary is unchanged (tests). No fix rounds; 1272 passed. Note: the tester also ran its four new tests directly with `uv run pytest` once (against the scripts/test.sh-only rule); its numbers come from scripts/test.sh. No board story, so the board was not touched.
- EAR-62 blocked after two fix rounds (stash f3dfa49): pages, footer, AI disclosure after the judge (plan change: no re-recording needed), access-log redaction. Remaining: a ruff format line and one claim assertion. Found an EI-8 breach live in production logs (Needs Peter). The implementer claimed a suite pass in round 2 that had not run; the tester caught it.
- EAR-65 done: the morning run cleans up old episode files and segment directories on the box (`AUDIO_CLEANUP`, off when unset and on in the box compose file). Rendered episodes are kept, so a failed publish can resume. The S3 expiry is in the apps-infra checklist. One fix round. Nits: the constants in run.py sit under the sessionize comment, and the unused `other_size` test helper takes two paths it never uses.
- Marked blocked, without starting them: EAR-51 (needs EAR-48); EAR-54 to 61 and 66 (need EAR-46); Phase C. One BLOCKED entry covers them all, and the board is unchanged.
- Second run (2026-12-01): pushed 314b69e, cfb54b2; CI green. EAR-44 stays blocked (no snapshot).
- EAR-62a done: uvicorn access log writes the client as `-` and `t=`/`s=` values as REDACTED (by decoded name); `web` entry point installs the filter before uvicorn.run; spec docs/specs/access-logs.md. Passed first round (1302 passed). Tester added a test through real uvicorn (in memory). Reviewer should-fixes carried into EAR-62's brief: assert 200 in `test_real_requests_leave_no_credential_or_client_address_in_the_access_log`; media.py docstring should mention the log filter. Note: the address is replaced only for 5-arg records (holds for uvicorn 0.53). The tester ran `pytest` directly once (dev DB, rolled back) against the scripts/test.sh-only rule.

- EAR-39b done: deleted `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap` (Peter approved); the stronger `..._is_not_selected_not_source_cap` test still covers the case. Passed first round (1301 passed).
- EAR-45 done (2026-12-02): stash 8c141fc applied (decision 0002's §7 wording was already in it); first suite run, 1303 passed. Review round 1 blocker: step 8 said fetches were logged per episode "and nothing more", but listens.py writes a row per request; fix round 1 corrected step 8 and DESIGN §5, §5.1, §8. The orchestrator fixed the "podcast apps" wording (Apple Podcasts, EAR-25) itself. A tester run ended on an API error after adding one step-8 test (only adds checks; kept and noted in the brief). Review round 2 PASS. For EAR-61's brief: index.html line ~144 ("Listening ... are stored") and the diagram at ~183 ("range-served, requests logged") still use older wording. G2's 70% now measures thumbs-up share (after-merge note for Peter). §14 lists SES as available though nothing uses it yet (EAR-54 will).
- EAR-46 done (2026-12-02): stash 889ae26 applied on EAR-45; one §5.1 conflict, both kept. The orchestrator made Peter's four accepted edits and three notes, plus the tester's beyond-brief points (jobs only try the advisory lock; none starts from 04:45 ET; 15-minute job limit; `retired_spend` fed from `daily_spend` only; `--listener primary`). DESIGN v0.4. Suite 1304 passed; review PASS round 1 of this run. Carry into briefs: EAR-59, what the morning run does when the lock is held, and a "morning run finished" marker set even when the run fails or never starts (or jobs stay queued all day); EAR-54/55, `listener-<id>` needs the id before insert (nextval), since name is required and unique; EAR-60, the deletion test must check `users.listener_id` is set to NULL (it is itself a listener_id column).
- EAR-48 done (2026-12-02): stash a46e4df applied; implementer made the four changes (aggregators dropped, ESPN NBA "Replace with: no candidate yet.", never-aggregators header line, Method updated, NPR five attempts). Tester PASS (1321 passed; added three tests), review PASS round 3. Carry into EAR-49/EAR-51 briefs: `_KNOWN_CANDIDATES` and the ESPN NBA check in tests/test_source_terms.py freeze today's table, so a change to the table must update those tests; EAR-51 follows DESIGN §18.4 (a story carried only by outlets below 0.85 never passes), not the story note. Nit: `test_no_candidate_yet_is_exact_and_only_for_espn_nba` checks only the ESPN NBA part.
- EAR-62 done (2026-12-02): stash f3dfa49 applied on EAR-62a; media.py conflict resolved to 62a's version; ruff format; the `openai not` assertion split; /privacy states no backup period (spec changed); `LEGAL_CONTACT_EMAIL` has no default; 62a's two should-fixes made. Tester PASS (1382 passed). Review round 1 blocker was in the orchestrator's Caddy checklist: Caddy logs response headers, and three 303 redirects carry the raw feed/admin token in `Location`; fixed with `resp_headers>Location delete` and a check step. Implementer fix round 1: filter restore in a test, Last updated 2 December on both pages. Review round 2 PASS. The checklist also drops the query string on /audio and /chapters (Caddy 2.8+ `multiple`; Peter checks the version). For a later task: move the access-log tests in tests/test_legal_pages.py into tests/test_access_log.py (a move, not a deletion).
- Third run (2026-12-02): Peter answered EAR-51's entry (NASA and FDA at 0.90 approved; the test change accepted; health beta shown as "FDA approvals and recalls" or left out of onboarding, for EAR-58's brief; replace-row topics stay until EAR-49, and us_politics goes if NPR News and PBS Politics are both dropped, for EAR-49) and added the build-governor exception to CLAUDE.md rule 11. CI green on eaf9398.
- EAR-51 done: config/topics.yaml (15 topics), topics.py loader enforcing the spec's rules 1-8 (outlets by publisher, SINGLE_SOURCE_MIN_TRUST imported), migration 0021 (topics, topic_sources), `sources sync` loads topics (invalid file or DB error exits 2 with nothing changed; missing file skipped), the morning run syncs them in a savepoint, `sources check --max-age-days`. NASA and FDA press releases added (primary 0.90, approved). Test round 1 FAIL (name collisions in sync; the accepted test change); fix round 1; tester round 2 PASS after two governor refusals (waited 300s each). Review PASS with one should-fix (impl report lost its new-sources list); fix round 2 report-only; review round 2 PASS. The orchestrator corrected decision 0005 (deploy does not run sync) and after-merge.md. Notes: config/sources.yaml comments still say "proposed, EAR-52" (EAR-52 rewords); Formula 1 fails `check --max-age-days` (no dated entries; BLOCKED note); a renamed-away topic's stored name becomes "(freed) <key>".
- EAR-54 done: users, signin_links, sessions and rate_events (migration 0022); accounts.py; mailer.py (smtplib with a fake; `from_env` needs all four settings); sign-in routes behind "sign-in is on" (mailer, LISTEN_SALT and PUBLIC_BASE_URL), with a POST-only confirm, the `earbrief_session` cookie renewed on use, a 404 /account placeholder and `admin add-user`. Two fix rounds. Round 1: `normalize_email` now rejects control characters (NUL gave a 500 that logged the email). Round 2, from the review: the mail goes out in a background task after the commit (timing oracle), `hide_parameters=True` on the web and admin engines (now in conventions.md), and rate_events cleanup per scope (spec changed). The tester's full runs were cut off twice by early hand-back; resuming the same tester finished them (not counted as fix rounds). Carry to EAR-55: invite links use `signin_links.purpose='invite'`; the waitlist form needs its own rate scope through `accounts.allow`.
- EAR-55 done: waitlist (public, same answer for every email, no mail on join, non-beta topics only), `invite_next` under an advisory lock capped by MAX_ACTIVE_LISTENERS (default 10; active users with a listener plus live invites), invite links (14 days), lapsing computed from invited_at, activation on any link use creating an unstarted `listener-<id>` with a profile row. Migration 0023 adds `listeners.started_at` and the morning run skips unstarted listeners (decision 0007). One fix round (review should-fix): /admin's waitlist is bounded to 200 with a full count. Notes: an EAR-54 test's setup gained `invited_at` (assertion unchanged); the tester ran pytest once directly on its probe file before the full scripts/test.sh run (rule note). Carry to EAR-58: start the listener (`started_at = now`) and create its feed token at the subscribe step; redirect an activated, unstarted user from /account to onboarding.

### EAR-56 (2026-12-02)

- Spec `docs/specs/run-concurrency.md`, decision 0008, migration 0024 (`global_cap_alerts`).
- The run order is now: the primary alone; then one listener at a time until the day's stories
  are built; then up to `LISTENER_CONCURRENCY` at once (default 1, the box sets 2), each on its own
  connection.
- `GLOBAL_DAILY_SPEND_CENTS` (unset means no cap) is checked before each non-primary listener
  starts. A skipped listener gets a `pipeline_runs` row with `failed_stage='global_spend_cap'`.
  One ntfy alert is sent per date.
- Fix round 1 (review): spec step 3 now applies the started-past-cluster rule only when
  concurrency is above 1 (EI-11). That was my spec's error.
- Timing with fake providers, 10 listeners: 47.8s at concurrency 1, 32.4s at 2.
- **Carry-forwards:**
  - EAR-59's jobs call `guards.global_cap_reached`.
  - EAR-60 must extend `global_spent_cents` with `retired_spend` for the date (DESIGN §18.9).
  - Optional: the comment at `run.py:389-390` could mention the concurrency-above-1 rule.
- EAR-57 done: `base.html` and `static/earbrief.css` (no framework, no fonts, no HTMX: decision 0009); every page extends base, with no inline CSS; `noindex` by default, and `no-referrer` everywhere; `/setup` in plain words with a "Model detail" disclosure; the structure and contrast tests and the probes; `scripts/render-pages.py`. Two fix rounds. Round 1: the disclosure triangle, `overflow-wrap`, tightened label checks and small tidy-ups. Round 2: put back `.status` and `table { overflow-wrap: normal }`. Screenshots and axe are in `docs/screens/EAR-57/`. Carry into EAR-58: give each `.table-wrap` `tabindex="0"`, `role="region"` and an `aria-label` (axe scrollable-region-focusable). Needs Peter: a follow-up story for the metrics page's accessibility (chart fills, svg names, empty th). Reviewer notes: `/setup` still says "Exploration priors" and "graduated", which EAR-60 could reword; the spec's contrast list could name `--control` on `--bg`.

### EAR-58 (2026-12-03): onboarding
Built to `docs/specs/onboarding.md` (decision 0010): three pages (topics, your own words with an
optional OPML file, subscribe), migration 0025 `listener_topics`, `src/earbrief/onboarding.py`, and the
`.table-wrap` keyboard fix carried from EAR-57. Beta topics are left out (Peter's rule on health).
Review round 1 PASS with one should-fix (logic out of routes into `onboarding.complete` and
`onboarding.prechecked`); fix round 1 done; tester PASS (1691 passed, `== all checks passed`);
review round 2 PASS. After a new feed link, the old one works for 7 days (`feed_tokens.GRACE`).
After-merge: phone walkthrough, the three app buttons on real devices, the first episode next morning.
Carry into EAR-59: a lock so a double-tapped "Continue" cannot seed twice or make two model calls;
onboarding's model calls are outside the daily spend cap (`guards.global_cap_reached`); the
subscribe-page "first episode tomorrow" line. Carry into EAR-60: delete `listener_topics` before
the listener; link the new-feed-link form from the account page and hide it when the feed is off.

### EAR-59 (2026-12-03): first-episode jobs
Built to `docs/specs/first-episode-jobs.md` (decision 0011): migration 0026 (`jobs`, `morning_runs`),
`src/earbrief/jobs.py` (`python -m earbrief.jobs run-next`, one job a tick, quiet window 04:45 ET
until the morning run finishes or 08:00, try-lock, 15-minute deadline, no retries), the morning run's
`EPISODE_BUILD_LOCK` (waits up to 20 min, then runs with an alert) and marker, `check_published`
leaving out late joiners, the double-submit guard, `GET /onboarding/first-episode` and polling, and
the `jobs` compose service. Off until Peter applies `docs/checklists/apps-infra/EAR-59.md` and sets
`FIRST_EPISODE_JOBS: "1"` on web. Review round 1 PASS with two should-fix items plus timeout spend;
fix round 1 done; tester PASS (1743 passed, `== all checks passed`); review round 2 PASS. Needs Peter:
one narrowed test assertion (see BLOCKED.md). Carry into EAR-60: delete `jobs` rows before the listener.

- EAR-60 done (2026-12-03), split from account deletion (EAR-60b; decision 0012). Built: `src/earbrief/account.py` (latest_episode, rules, add_rules, set_rule, new_feed_link); `/account` (player partial or first-episode state message), `/account/topics`, `/account/rules` (add, rate-limited at 5 an hour, and toggle), `/account/feed` with `POST /account/feed-link` (rotates the link and shows it once, no-store); `/feedback` and `/listen` by session when there is no `t` (a present `t` still decides; an invalid `t` → 404); a same-origin check on session POSTs; shared partials for the player and subscribe content; README. One existing test changed on purpose: `test_a_session_cookie_alone_opens_none_of_the_token_routes` dropped /feedback and /listen (DESIGN §18.2). Review round 1 PASS with two should-fix items; fix round 1 (one session helper, `onboarding.topic_groups`, `_run` no longer calls the model twice when it raises, comment placement); the tester added a worker-thread test that fails on the old code; tester PASS (1820 passed, `== all checks passed`); review round 2 PASS. Reviewer notes, no action: `POST /feedback/rules` still calls `preferences.set_active` directly. Needs Peter: when the `?t=` links end.

- EAR-60b done (2026-12-03): account deletion. Migration 0027 (`retired_spend`, `audio_deletions`); `global_spent_cents` adds retired spend; `account.delete_account` in one transaction under `pg_try_advisory_xact_lock(EPISODE_BUILD_LOCK)` (busy → 409), refusing the admin, the primary listener and a user with no listener; every listener/user-keyed table except `raw_items` emptied (an information_schema-driven test fails for any new such table); the user row kept as `deleted`; the audio queue drained at each `jobs run-next` tick and at the end of every morning run (independent of `AUDIO_CLEANUP`); `/account/delete` with a typed confirmation. Spec clarified twice by the orchestrator (the morning drain does not depend on `AUDIO_CLEANUP`; a transaction-scoped lock). Tester PASS, review PASS with one should-fix (the lock was released before commit); fix round 1; tester PASS (1856 passed, `== all checks passed`); review round 2 PASS. After merge: `docs/checklists/apps-infra/EAR-60b.md` (`--delete` on the S3 sync) and a test deletion. Cosmetic: the rollback test makes `conftest.py:98` print an SAWarning at teardown.
- EAR-61 done (split): `/` product page with inline waitlist form, `/how-it-works`, OG tags + PNG, header/footer nav. Fix round 1: claims must hold with default settings (first-episode sentence conditional on FIRST_EPISODE_JOBS; global cap, fallback provider, email-ingest claims removed). Fix round 2: thin-day topic wording, absolute-word rule added to the spec. Tester round 3 failed on grounding wording (the local segment, open and sign-off are not grounded); split to EAR-61b and removed in two word-deletion passes (the second from review round 2); review round 3 PASS. Refusals: implementer pytest, my kill of stale watcher loops, tester pkill (all logged).
- EAR-66 blocked: the implementer built `/admin/listeners` (1908 passed) but weakened `tests/test_admin_auth.py` because my spec wrongly said `/admin` links with the token. The corrective restore was refused by the guard; the work is stashed as `85fde247`. The after-merge item for EAR-66 stays in the checklist, marked pending.
- EAR-66 unblocked: Peter allowed restoring `tests/test_admin_auth.py`. Stash applied and dropped; implementer resumed on the `## Changes` block.
- EAR-66: the guard refused the restore again when the implementer ran it. Waiting for Peter to run `git checkout HEAD -- tests/test_admin_auth.py` or add a permission rule. The work stays in the tree.
- EAR-66: Peter restored `tests/test_admin_auth.py` to HEAD. The implementer was resumed for steps 2 to 4.
- EAR-66 done: `/admin/listeners` (listener_report.py, 4 queries) with the token in no page body. Tester PASS (1913 passed, 5 probe tests added); reviewer PASS. Known limit, chosen by the spec: the sort links carry no token, so following one gives 404 until `?t=` is added back by hand. A possible follow-up for Peter.
- Phase C started. EAR-B32 split into B32a (time zone stored and asked) and B32b (hourly tick behind `DELIVERY_BY_TIME_ZONE`, off by default). Decision 0015, spec `docs/specs/time-zone-delivery.md`. Both commit under EAR-B32; the board goes In Review after B32b. Now: EAR-B32a.
- 2026-12-03 20:46: Stopped five wait-loop shells left by earlier sessions (EAR-60b, EAR-61 and one of the orchestrator's), 10–13 h old. Each ran `while pgrep -f "scripts/test.sh"`, and that pattern matches the loop's own command line, so the loop could never end. Only the EAR-B32a full run is left. Agents keep the rule: no pgrep/ps wait loops.
- 2026-12-03: EAR-B32a done. Tester PASS (1943 passed, `== all checks passed`; added tests/test_time_zones_probes.py). Reviewer PASS with one should-fix: the account form with no `time_zone` field resets the zone to ET. That fix moves into EAR-B32b's brief, because the reset only matters once the tick ships. Decision 0015's wording now matches the alias exclusion. Committed under EAR-B32. The board stays In Progress until EAR-B32b.
- 2026-12-03: EAR-B32b: implementer DONE (2018 passed after the tester's probes). Tester PASS. Reviewer CHANGES:
  - Blocker: removing the ET timer leaves the `earbrief-run-silent` alarm watching Job=run, which nothing reports any more.
  - Should-fix 1: the tick works out who is due before taking the build lock.
  - Should-fix 2: the rollout order is not "any order".
  - Should-fix 3: doc wording.
  I fixed the blocker and should-fix 2 and 3 myself (doc text only): the apps-infra checklist was rewritten with part A (timers) and part B (remove the ET timers, alarm to Job=tick), plus after-merge, decision 0015, the spec and the README. Should-fix 1 is with the implementer as fix round 1.
- 2026-12-04 EAR-B32b fix round 1 moved the due check after the lock (`_due_after_wait`). Tester round 2 FAILED: a crash outside a PipelineError left no `pipeline_runs` row, so a tick that had waited for the lock built that listener again. Fix round 2 writes a failed row (outcome "error") and catches `SQLAlchemyError` in the recheck; the full suite passed. Tester round 3 PASS (2026 passed, `== all checks passed`). Reviewer round 2 PASS. Committed as EAR-B32 part 2.
  Low-risk notes, not changed:
  - If writing the failed row times out on a lock, a waiting tick retries that listener.
  - The "error" row records 0 tokens.
  - The name `shared_stage_runs.finished_at` is misleading.
- 2026-12-04 CI red on 6e7d7e1: `test_a_single_primary_is_reported_in_todays_short_form` depended on the real date, because migration 0023 defaults `started_at` to now(). Fix round EAR-B32-ci was test-only (the test now sets `started_at` itself). Tester PASS (`== all checks passed`). Reviewer PASS. Added an after-merge line: merge 0023 outside 05:00-07:00 ET.
- EAR-61b done: `/` and `/how-it-works` say code checks each news story's names and numbers against the headlines, summaries and names gathered from its sources and drops a failing story; the traffic and weather segment is described as written by code from NWS and DC road-closure data; the script stage names the writing model, the checking code and both fixed-text fallbacks; the judge scores "when it can". 4+ claims tests with premise tests added, none changed. Two fix rounds, all three test failures were spec wording errors (fallback sign-off on a spent budget, "source articles", fixed sign-off only via the reframe fallback). Needs Peter added: who gets the DC traffic and weather segment (DESIGN §18.4 vs §18.12; code gives it to everyone). Reviewer's optional note for the next wording touch: "the headline, summary and names held for that story" matches the code exactly.
- EAR-57b done: light chart tokens in `.page--metrics` darkened to reach 3:1 on bg and surface (dark `--none` too); every metrics `<svg role="img">` has a fixed aria-label (no numbers; "last 30 days" accepted as the fixed window); the waitlist action `<th>` holds a visually hidden "Action". Six tests in test_web_layout.py (three by the tester, which catch an unchecked new token). No fix rounds. Axe browser re-run moved to after-merge. Needs Peter: late/missed colour closeness, hover opacity under 3:1.
- 2026-12-05 EAR-59b done: an unexpected error in a first-episode job now records the run's whole spend (stage in flight included) via `_account_for_failed_run(outcome='error')`; spec step 11 added. Tester PASS (2055 passed), reviewer PASS. Review note (timeout branch lacks the outer guard) logged in BLOCKED.md.
- 2026-12-05 Plan change: EAR-B26 split into B26a (auth, me, deletion, schema), B26b (topics, rules, episodes, ratings, feed link), B26c (onboarding). Listening events endpoint moves to B28. Decision 0016, spec docs/specs/api.md.
- 2026-12-05 EAR-B26a done (part 1 of 3): apple.py (pyjwt RS256, iss, aud, sha256 nonce, injectable key fetch with a 60 s refetch guard), migration 0030 users.apple_sub, apple_signin and link_apple (Apple never creates accounts), the /api/v1 router (bearer only), seven routes, a shared request_signin_link for web and API, the schema at /api/v1/openapi.json and docs/api/openapi.json, README section. Fix round 1: a bad bearer gets 404 (EI-4), not 401; the 401 proposal is logged for Peter. Tester PASS (2162 passed), reviewer PASS. Follow-ups logged in BLOCKED.md.
- 2026-12-05 Read README.md for this run: the case study, the web service, the JSON API, alarms and delivery. Not read: the pipeline stage sections (180-764), which no Phase C story touches. B26b brief written; implementer running.
- 2026-12-05 EAR-B26b done (part 2 of 3): src/earbrief/episodes.py (published_episode, list_episodes, episode_segments, rate_segment; the web player, feedback and rating routes now call it), nine routes (topics, rules, episodes, rating, feed link). Tester PASS (full run `== all checks passed`), reviewer PASS, no fix rounds. Carried to B26c: make RatingIn strict (JSON `true` is accepted as 1 today).
- 2026-12-05 Plan change: EAR-B27 split into B27a and B27b; B28 now depends on B27b. Decision 0017 (iOS 17.0 minimum, no packages, xcodeproj not committed, bundle id placeholder dev.peterho.earbrief), spec docs/specs/ios-app.md. Xcode 26.6, XcodeGen and an iOS 26.5 simulator are installed.
- 2026-12-05 EAR-B26c done (part 3 of 3): onboarding.interpret_setup and submit_about (web and API share them), POST /api/v1/onboarding/about, GET /api/v1/onboarding/first-episode, RatingIn takes only integers 1 and -1 (before-validator). Tester PASS (2253 passed, `== all checks passed`; added a real two-connection race test), reviewer PASS, no fix rounds. Reviewer's should-fix (onboarding imports the private account._run; make it a public run_async) logged in BLOCKED.md follow-ups (B27a touches no Python). EAR-B26 story In Review.
- 2026-12-05 EAR-B27a done (part 1 of 2): ios/ XcodeGen project (iOS 17, Swift 6, no packages), APIClient over all 18 /api/v1 routes, Keychain token store, AuthModel, LinkToken, the Apple nonce helper, RootView, SignInView, SettingsView; scripts/ios-test.sh. Tester PASS (59 iOS tests, `== ios checks passed`; `== all checks passed`), reviewer PASS, no fix rounds. Reviewer's should-fix (Apple cancel shows an error) carried into B27b via the spec. Spec now says a non-confirm URL is accepted only with host `earbrief`. CI green on 98125b5.
- 2026-12-05 EAR-B27b: spec section written (docs/specs/ios-app.md "B27b") and brief work/tasks/EAR-B27b.md, both uncommitted. Spawning the implementer was refused by the build governor (machine at capacity, 4/1 slots). The prescribed `sleep 300` was refused by the harness, which only offers a polling loop that rule 13 forbids, so the run stopped cleanly. To resume: start a run; it picks up EAR-B27b (todo) with the brief as written.
- 2026-12-05 Retried EAR-B27b on Peter's "try now": the governor refused again (4 of 1 build slots held, run queue). Not started; plan back to todo.
- 2026-12-05 EAR-B27b done (part 2 of 2): onboarding (topics, own words with OPML and time zone, subscribe links matching onboarding.app_links, first-episode polling), home tabs Episodes/Topics/Rules/Settings, new feed link in Settings, AuthModel.refresh(), Apple cancel shows nothing. One fix round after a PASS review with two should-fixes (silent refresh failure; toggle revert could hit the wrong rule or crash), plus polling now retries after a transport error (orchestrator's decision, spec updated). Tester PASS (113 iOS tests, `== ios checks passed`; `== all checks passed`), reviewer PASS. EAR-B27 story In Review.
- 2026-12-05 EAR-B28 split in two: B28a (app_listen_events, ingestion, POST /api/v1/listen-events) and B28b (the iOS player). Decision 0018, spec docs/specs/listen-events.md. B29 now depends on B28a only (it reads the table, not the app). EAR-B28 story In Progress.
- 2026-12-05 EAR-B28a: the implementer is DONE apart from the full run. Tester FAIL on the suite item only (full scripts/test.sh hit the 600000 ms cap at about 47%, with no failures; load about 4.5 with nothing running). Every other item is proven, and the tester added tests/test_listen_events_probes.py. Run stopped cleanly: the code stays in the working tree, and only the orchestrator's files are committed. To resume: rerun the tester on EAR-B28a (full run), then the reviewer, then commit as "EAR-B28: In-app player part 1: ... (part 1 of 2)".
- 2026-12-05 Peter said "try again". Tester round 2 (full run only): FAIL again, past the cap at 44% (1,019 of 2,273 tests, all passing), load about 4.5. Still stopped; options (a) to (c) are in BLOCKED.md.
- 2026-12-05 Peter chose option (b): green CI stands in for the local full run. Agents run a narrowed scripts/test.sh and quote its last line; CI is checked at the start of each task (BLOCKED.md, Answered). Resuming EAR-B28a at review.
- 2026-12-05 EAR-B28a done (part 1 of 2): migration 0031 app_listen_events, listen_events.ingest, POST /api/v1/listen-events (60 batches an hour, 1 to 100 events, rejected one by one, de-duplicated per listener by client UUID), explicit deletion with the account, openapi.json. Tester: every item proven, plus tests/test_listen_events_probes.py; the full suite is left to CI. Reviewer PASS. Carry to B29: if B29 builds EventIn itself, reject chapter_index < 0 in ingest (review note 1). openapi shows the episode_id maximum as a float (cosmetic, left as is).
- 2026-12-05: EAR-B28b fix round 2: the implementer's iOS suite hit the 600 s cap twice; earlier full runs finished well inside it, so this is treated as a hang the round brought in. Sent back to find it; it may add an argument passthrough to scripts/ios-test.sh for single-class runs.
- 2026-12-05: EAR-B28b fix round 2: the implementer's runs went over the cap because of build time, not a hang; the full iOS suite now takes about 90 s. Test round 3 FAIL: chapter gaps (600 ms) make `played(to:)` repeat complete/start. No fix rounds left and not separable, so it is blocked: stash dc2a3bd, gap rule added to the spec, Needs Peter asks for a third round.
- 2026-12-05: EAR-B29 started. The board has In Progress. Decision 0019 and spec docs/specs/app-signals.md are written, and so is the brief. Needs Peter: DESIGN §9 text.
- 2026-12-05: EAR-B29 passed testing (211 passed in the narrowed run) and review (PASS; the docstring fix was applied). Committed and pushed. EAR-B29b was added: the chart still counts thumbs only and has no listener filter.
- 2026-12-05: EAR-B30 started, with the board at In Progress. It is split into B30a and B30b. Decision 0020, spec segment-why.md and the B30a brief are written.
- 2026-12-05: EAR-B29-ci: the app_listen_events guard test (B28a) failed on eca7283 because B29 added the designed readers signals.py and metrics.py. The expected list now names those four modules, still checked by exact equality (reviewer: not a weakening). Peter: note that the guard's list changed.
- 2026-12-05: EAR-B30a done: tester PASS (425 narrowed), reviewer PASS after fix round 1 (why moved out of episode_segments so listen-events ingest never computes it; README nullable-field wording).
- 2026-12-06 EAR-69 done: `scripts/test.sh --shard N/M` (decision 0021): `scripts/shards.py` (greedy by recorded durations in tests/durations.json, size fallback, strict N/M parsing), shard 1 runs lint/format/alembic/Worker, other shards check the migration head; recording hook in conftest (inert unless set); tests/test_shards.py (union for M=1..8) and tests/test_shards_script.py (stubbed tools). DEFAULT_SHARDS = 5; CLAUDE.md rule 14 and README updated. One fix round (review: env scrub before parsing, `01/5`). Tester round 2: all five shards `== all checks passed`, 2396 passed, 6:04–7:36 each. Note: shards 1–3 are past the 7-min target; re-record or go to 6 shards if any nears 9 min. Full local runs are possible again from here.
- 2026-12-06 EAR-68 done: `gets_local_segment` in pipeline.py (primary always, no DB read; others need a `dc_traffic_weather` row in listener_topics; LOCAL_SEGMENT=off first), so the morning run and first-episode jobs both follow it. `LOCAL_TOPIC` in topics.py. Tests: tests/test_local_segment_listeners.py (counts real source requests). DESIGN §18.12 and onboarding.md:54 edited by the orchestrator. Tester: all five shards `== all checks passed` (shard 3 took 8m37s, near the cap: re-record durations or go to 6 shards soon). Review PASS; Needs Peter: guests cannot opt in yet (onboarding offers no local topics).
- 2026-12-06 EAR-B28b done (third fix round, Peter-allowed): stash dc2a3bd applied (after-merge.md conflict kept both sides). `ListenTracker` gained a private `owner(at:)`, so a gap position belongs to the next chapter for played/seeked/resumed, and a chapter end gives one complete+start. Tester added TesterB28bRound4Tests (13, incl. 300 random sequences): ios-test `== ios checks passed` (213 passed), shard 1/5 `== all checks passed`. Review PASS; spec listen-events.md clarified (paused/closed stop the open chapter; title may lag in a gap). Notes left: "previous chapter" pressed in a gap emits a skip for the next chapter (tiny effect on skip counts). Stash entry dropped. No iOS job in CI: the iOS part is only checked locally.
- 2026-12-06 EAR-B29b done: stash 09c8c3c applied; implementer wrapped the two metrics.py lines with Edit (Peter's permission), narrowed run 87 passed. Shard 3/5 hit the 600 s cap under load (shard 2/5 took 9m38s), so the tester ran an 8-way split: all 8 `== all checks passed`, 2413 passed; 1/8 (tests/test_jobs.py alone, plus lint/alembic/Worker) took 9m48s. Review PASS. Added EAR-69b (default shard count and shard 1's overhead). Stash entry dropped.
- 2026-12-06 EAR-B29c done (doc-only, orchestrator wrote it): DESIGN G2, the follow_up_bonus line and sentence, the §9 signal table (two app rows, thumb wins), and the profile update block, all per 0019. Review PASS. Needs Peter: other stale thumbs-only passages (bandit reward ~556 and six more), with proposed wording in BLOCKED.md.
- 2026-12-06 Plan change: EAR-69b moved ahead of EAR-B26d (it has no dependents; every later task needs a full local run that fits under the cap). Decision 0021 `## Changes`, brief work/tasks/EAR-69b.md. No board story: a Needs Peter entry asks Peter to groom it.
- 2026-12-09 EAR-B26d done: `api_user` answers 401 `unauthenticated` + `WWW-Authenticate: Bearer` (new code, distinct from `invalid_token`; spec api.md, ios-app.md, decision 0016 Changes). iOS: APIClient clears the token and fires one hook on 401 `unauthenticated` from any bearer call; AuthModel signs out. Fix round 1: linkApple/deleteAccount showed "Something went wrong" on the sign-in screen; fixed. Tester added tests/test_api_b26d_probes.py. All 5 shards `== all checks passed` (load ~5 by then), ios `== ios checks passed`. Review PASS. Notes for EAR-B34's brief: `tokens.clear()` clears the token held now, not the one the failed call sent (race after a fresh sign-in); AuthModel's new catches rely on the client hook having run `onSessionEnd`.
- 2026-12-09 EAR-B30b implemented (spec segment-why.md "B30b: iOS"; decision 0020 Changes: an info button, because a row tap jumps to the chapter). ios-test `== ios checks passed`. Shards 1-3/5 `== all checks passed`. 4/5: one ffmpeg-PATH error (env). 5/5: Docker daemon down. The run stopped (rule 11).
- 2026-12-09 EAR-B30b done (resumed after the Docker restart): tester 5/5 shards `== all checks passed`, ios-test 239 `== ios checks passed`; the ffmpeg error did not recur (environment). Tester added TesterB30bTests.swift. Review PASS. Notes: empty "Why it was picked" header when recorded with no reasons; a malformed `why` fails the whole episode decode (spec only asks null/missing leniency). Plan change: added EAR-B30c, since the web template prints "Backed by 1 independent source" and a 0-count line, against the spec.
- 2026-12-09 EAR-B34 done: accounts.apple_signin, where the lock waiter that finds its own sub signs in and a `users_apple_sub_key` unique violation is caught in a savepoint before step 1 repeats (api.md step 4); apple key-fetch warning naming only the exception type or HTTP status; jobs timeout branch guards the spend record and still settles failed/timeout. Tester 5/5 shards green, added tests/test_b34_probes.py. Review PASS. Follow-up (nit, fold into the next task touching these files): the "Covers:" docstrings in tests/test_api.py and tests/test_apple.py do not list the new tests; and `_blocked_signin` should pg_terminate_backend its connection on timeout.
- 2026-12-09 EAR-B35 done: `--serious` is #b06f00 in both modes (about 4.1:1 on bg and surface; OKLab 0.138 and 44° from missed red); chart hover draws a 1.5px `var(--muted)` outline on bars and all status cells, with no fade (`--muted` keeps the existing token-allowlist test unchanged). Tester added two tests; all five new tests fail on the old stylesheet. Narrowed run `== all checks passed`. Review PASS. After merge: axe re-run in after-merge.md.
- 2026-12-09 EAR-B30c done: the web sources line reads "Backed by N independent sources", "Backed by 1 source" for one, and no line for 0 (the spec's web bullet was clarified to match the iOS `sourcesLine`). The implementer's first pass narrowed an assertion to "Backed by "; it now checks the exact line per chapter count, which is stricter than before. Narrowed run `== all checks passed`. Tester and review PASS. No board story (a Needs Peter entry asks Peter to groom it).
- 2026-12-09 EAR-69b done (resumed at load 2-4): stash 590ba47 re-applied; a conflict in tests/test_jobs.py with B34's new test was resolved by putting it in test_jobs_more.py (52=52 by AST). Tester's 9 shards took 106-182 s; fix round 2 gave test_schema's cleanup probe its own topic row (it depended on a leftover 'world' topic). 2486 passed. Review PASS. CLAUDE.md rule 14 now says 9 shards. conventions.md gained a layout row for `_more`/`_support` test files. Plan change: added EAR-69c for the review's two should-fix items (the `committed` wipe in test_run_concurrency.py; cleanup of users' sessions and sign-in links) plus B34's nits.
- 2026-12-09 EAR-69c done: `clear_other_listeners` (tests/conftest.py) also clears leftover users' sessions and sign-in links, bounded so it never walks through raw_items, items or stories: round 1's recursive version deleted listener 1's rows on a shared story, and the tester caught it. The `committed` wipe uses it. The B34 Covers docstrings are updated, and `_blocked_signin` terminates its backend on timeout. Fix round 1 (brief Changes: the cycle test, written this task, expects a refusal). Tester: all 9 shards `== all checks passed` (109-181 s). Review PASS; a note says the test_schema.py:394 comment still says "recursive". No board story (Needs Peter).
- 2026-12-09 EAR-44 done (split into 44a tooling and sample, 44b threshold, one commit). 198 cross-outlet pairs from the snapshot, 18 per 0.02 bin. Two blind agent labellers agreed on 193; I settled 5 (analysis or follow-up beside a report counts as `different`). Weighted precision is 0.95 or more first at 0.90, and the pick is close (0.930 at 0.88), so `DEFAULT_THRESHOLD` is 0.92 under Peter's rule. Re-clustering in memory: multi-source stories 154 → 47 (110/85/68 at 0.86/0.88/0.90). Needs Peter: confirm 0.92 or choose 0.90. No paid calls; script replay unaffected. Tester PASS (added a random-fixture fidelity test and a committed-files guard); review PASS after a docs-only fix round. after-merge item added.
- 2026-12-09 EAR-47 measured, then blocked. `eval/run_costs.py` (read-only, reusing the EAR-44 guard) and a README section with what 10 one-listener days support. Median run cost is 19.86 cents (max 23.01); cost cannot be split into shared and per-listener. Per-listener stages take median 79 s (max 117 s); the whole run takes at most 1,038 s. No code default changed. `GLOBAL_DAILY_SPEND_CENTS` 300 is proposed under Needs Peter. Blocked: no second listener on any day. Fix rounds: 1 (tester: a false "no run reused" sentence, plus empty-stage and unfinished runs) and 2 (review: the primary is outside `MAX_ACTIVE_LISTENERS`, so the figures are for eleven runs).
- 2026-12-25 Peter answered run 13's five entries (`work/BLOCKED.md`). Added EAR-B54 (board and plan) as the first Phase J task, added the 1280 wrap note to EAR-B47, set Phase J to `todo`, and fixed the second merge piece's end at 380f49c. Docs only; nothing built or merged.
- 2026-12-25 EAR-B54 done. Every place that falls back to a story's canonical item applies the one visibility rule and shows "Story N" when it fails. No fix round; tester PASS (722 narrowed), reviewer PASS. One Needs Peter entry: a read-only count of old MP3s that might carry a private headline.
- 2026-12-25 EAR-B44 done. Sign-up is two steps (decision 0031): topics and free text with an episode preview, then the podcast app and the private link. Fix round 1 took nine differences from the design and four review points; retest PASS (520 narrowed), review PASS. Seen at 375 and 1280, light and dark (`docs/screens/EAR-B44/`). The polling script has no automated test and was not run in a browser. Must go out in the same merge as EAR-B46.
- 2026-12-26 CI on 1c641b9 (EAR-B44) failed: the one stylesheet was 34,808 bytes against the 32 KB test. Fixed by splitting it into a shared file and one per area (decision 0033); the limit is unchanged and now checked per page and per file. Tester and reviewer PASS. Committed with EAR-B45.
- 2026-12-26 EAR-B45a done (b784cbe). Split from B45: every signed-in form was refused with 403 in a real browser, on `main` too, because our pages send `no-referrer` and browsers then post `Origin: null` (decision 0032). Seen working in Chrome; a foreign origin is still refused. Tester and reviewer PASS.
- 2026-12-26 EAR-B45 done. `/account` is Today (player, story rows, More/Less like this), settings moved to `/account/settings` (`docs/specs/today-page.md`). Two fix rounds: a focus ring too faint in dark mode, then a stronger row test and README text. Tester PASS, reviewer PASS; the round-2 changes were tests and docs only and were not re-reviewed. Seen at 375 and 1280, light and dark (`docs/screens/EAR-B45/`). No paid calls.
- 2026-12-26 EAR-B46 done. `/account/mix` replaces the topics and rules pages (old addresses redirect) and takes the podcast import. Fix round 1 (tester): an export in an unreadable encoding was a 500, in sign-up and `/setup` too. Fix round 2 (review): an import restarted the exploration schedule by moving `profile.seeded_at`; the spec had missed it. Tester PASS (340 in the last round), review PASS. Seen at 375 and 1280, light and dark (`docs/screens/EAR-B46/`). No paid calls.
- 2026-12-26 EAR-B47 done. Sign-in, waitlist, podcast app, deletion, feedback, privacy, terms and admin take the new look (`docs/specs/remaining-pages.md`). Fix round 1 (tester): "It matches a rule you set." was still shown to listeners; now "It matches something you asked for." Fix round 2 (review): `/privacy` and `/terms` had not taken the reading layout, which my look check missed. Tester PASS (370 in the last round), review PASS, axe 0 problems. Screenshots in `docs/screens/EAR-B47/`. No paid calls. Optional tidy: the "a block per story" comment in `earbrief.css` sits above the wrong rule.
- 2026-12-26 EAR-B48 done. Document only, both parts marked proposed: `docs/specs/shared-segments.md` and `docs/decisions/0034-shared-stories.md`. Review round 1 found three errors in my draft (who gets the local segment, a cap rule that broke EI-11, a key that missed attribution flags); all fixed, round 2 PASS. No code, no paid calls. For a later story: README near line 1651 says only the primary runs `local`, stale since EAR-68.
- 2026-12-28 planning (plain session, not a run): Peter's answers recorded in `BLOCKED.md`; stories EAR-B55 to EAR-B57 created on the board as Phase K, run 15; the iPhone phase is now Phase L, run 16, and its stories say topic lists come from the API. Nothing built. CI was not checked.
