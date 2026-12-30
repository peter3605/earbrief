# Blocked and needs Peter

The orchestrator adds entries; Peter answers them in place (`Answer (date): ...`). An answered entry
is a decision; the orchestrator does not reopen it.

## Needs Peter

### EAR-B52: allow a third, small fix round (2026-12-30)
Your mix and Settings on the iPhone are built. The tester passed them after two fix rounds, but the review then found one line of the brief not met, and a third round
is yours to allow. If a listener signs out while words they added, or a new time zone, are still being saved, the late reply is not ignored: the app can say "Added." or
show "Something went wrong. Try again." on the sign-in screen. Nobody sees another person's data. It cannot be split off, because the fix sits inside adding words and saving
the zone, which are the point of these screens. **Needs you:** allow the round. It would also fix three small things from the review: a saved zone can
still show as the old one; the zone list offers names the server refuses (such as `GMT`); the email address is badly spaced. **Until then** EAR-B53 (sign-in and sign-up)
waits, because it is built on these screens; its brief is ready (`work/tasks/EAR-B53.md`). Details under "Blocked tasks".

### This Mac cannot play sound, so one iPhone test cannot pass here (2026-12-30, from EAR-B52)
`TesterB49Tests.testTheRealEngineHonoursASeekMadeRightAfterLoading` plays a real file through the real player. It has failed since about 00:30 on two
simulators, alone and in the full run, with no time update at all. The player code has not changed since B51, when it passed. Outside the app,
`afplay -v 0 /System/Library/Sounds/Tink.aiff` also fails on this Mac: `AudioQueueStart failed (-66681)` after 15 seconds. **Needs you:** restart the Mac, or its
audio service (`sudo killall coreaudiod`), then run
`scripts/ios-test.sh -only-testing:EarbriefTests/TesterB49Tests` and expect `== ios checks passed`. **Until then** the loop runs the whole iPhone suite and accepts
a run only if this one test is the only failure. The test is neither changed nor skipped.

### EAR-B50 split: confirm EAR-B50b and allow its fix (2026-12-29)
B50 used both fix rounds. The last test run failed only on two small defects in the last round's own additions for a locked phone, so that part was taken out and B50
was tested and reviewed without it. **Needs you:** confirm the split, groom EAR-B50b onto the board, and allow it to be finished (about one short task). Its tests
left B50 with it and are in the stash. Until then: listening recorded but not yet sent can be lost if iOS starts the app before the first unlock after a restart (as before
B50), and if the Keychain keeps failing the only way on is "Try again". Details under "Blocked tasks".

### PR #3 conflicts with `main`, so CI does not run on it (2026-12-29)

Your two merges were squashes, so git sees the same work twice: any file edited here since then conflicts, and GitHub starts no pull request checks
while a PR conflicts. 28b2975 and everything after it has had no CI run. The loop may not merge. `main` at 307ee37 has exactly the
files of 7bd7a5a, which this branch already holds, so nothing from `main` can be lost by keeping this branch's side. **Needs you,** in
`~/Repos/earbrief-loop`, when no run is going:

    git fetch origin && git diff --stat 7bd7a5a origin/main    # must print nothing
    git merge -s ours origin/main -m "Merge main (squashes of this branch)" && git push origin loop/public

If the first command prints anything, `main` has other work and needs an ordinary merge instead. The same will happen after each squash merge; a merge commit
avoids it. **Until then** the loop runs the full suite locally, in shards, in place of CI (`CLAUDE.md`, rule 14).

### Reading saved tool output was refused again (2026-12-29, EAR-B49's review)
Two shell reads under `~/.claude/projects/` were denied to the reviewer. It did not retry; it read the source files from the repo. Nothing was lost. The EAR-B50 implementer had one such read refused too (same day) and did not retry.

### `main` has a red CI run; the fix is in this branch (2026-12-29, from EAR-B57)

CI failed on 7bd7a5a and on `main` (307ee37, your merge of #15) with one failing test, about the podcast import page. The fault is in
`scripts/render-pages.py`, a script that renders pages for tests: it did not hand the import its own database connection. The site does not
use that script, so this failure is no sign of a problem with real imports. The run 15 summary should have waited for that CI run.
**Needs you:** nothing urgent. `main` goes green when you merge the commit "EAR-B57: Give the page script the import's transactions".

### The home page says "made for you each morning" (2026-12-28, from EAR-B56)

While delivery by time zone is off, the run starts at 5am New York time, which is evening in Asia. The headline and the share card
name no time and are your approved words, so the loop left them. **Assumed:** they stay. Say if you want other words, or turn on
delivery by time zone (EAR-B32's checklist), which makes them true everywhere.

Answer (2026-12-28): it stays.

### Planning session: a guard refused a jq read of a saved Notion result (2026-12-28)
The same refusal as on 2026-12-09: the board's road view was saved under `~/.claude/projects/` and a `jq` read of
it was refused. One earlier read of that file, by the ID script, had gone through. After the refusal the saved
file was left alone, and the board was queried again with three properties, which returns inline. The story
IDs were checked by reading that list, not by the ID script. Nothing was lost. To allow such reads, change
the `Read(~/.claude/projects/**)` rule.

### Should guests share stories? (2026-12-26, from EAR-B48)
The plan is `docs/specs/shared-segments.md` (decision 0034, proposed). In short: write and voice each story once a day, and keep only the choice,
the order, the open and the sign-off personal. On estimates, 100 listeners cost about $1.90 a day instead of $10.90, and guests'
style notes stop working. Your own episode would not change. Nothing is built, and nothing waits on this. The questions:
1. Should guests hear shared stories at all, or is a script written for one person the point of the product?
2. Selection only, or set versions from the start? What happens to style notes guests have already saved?
3. Does your own episode stay fully personal? (The plan assumes yes.)
4. At how many listeners is it worth building? The estimates suggest between 10 and 50.
5. What daily cap for shared stories, and what global cap at that size?
6. Can the site still say "made for you"?
7. When a story changes after some people have heard it: rewrite for later time zones, or one version a day?
8. May a second listener run on the box for three mornings, so the costs can be measured?

Answer (2026-12-28): not now. Decision 0034 stays proposed. Revisit at about 20 listeners. Yes to
question 8: Peter will add a second listener through the normal invite.

### One term changed in the privacy page and terms (2026-12-26, from EAR-B47)
Listeners no longer see the word "feed", so "feed link" now reads "private podcast link" in three places on
`/privacy` and `/terms`. Nothing else in the legal text changed, and "Last updated" still says 22 December 2026.
Please read the three places with the rest of the legal text, and decide whether the date should move.

Answer (2026-12-28): Peter reads the legal wording when merging.

### Changing topics after sign-up does not change the episode (2026-12-26, from EAR-B46)
Topics shape the mix once, at sign-up. Editing them later is saved, but ranking never reads the saved list
(decision 0010; only the DC traffic segment does). Your mix says so plainly and points to "In your own
words", which does work. A listener will still expect the topic buttons to do something. I suggest a story
to make topic edits count, before more people are invited. Sign-up step 1 also says "You can change this
any time", which is only half true until then. Yours to decide because it changes what everyone hears.

Answer (2026-12-28): make topic changes count. EAR-B55, run 15.

### Two small gaps in the podcast import (2026-12-26, from the EAR-B46 review)
Neither was checked by running it. (a) A UTF-16 file can probably get a DOCTYPE past the check in
`opml.py`, which looks at raw bytes; older than this milestone. (b) Two files imported at the same moment can lose
one file's shows; importing it again repairs it. Suggested: one small story for both.

Answer (2026-12-28): fix both. EAR-B57, run 15.

### Signed-in forms are refused on the live site (2026-12-26, from EAR-B45a)
On `main` today, saving topics, rules, the private link, account deletion and signed-in feedback all
answer 403 in a real browser. Our pages ask browsers not to send a referrer, so they post our own forms
with `Origin: null`, and the check from decision 0012 refused that. No test sent that header. Fixed in
b784cbe, which stands alone: you can bring it to `main` before the rest if you want. Browsers without
`Sec-Fetch-Site` (Safari before 16.4) are still refused. Nothing to decide unless you want it early.

Answer (2026-12-28): it goes to `main` with the rest, not on its own.

### Could an old MP3 still carry a private headline? (2026-12-25, from EAR-B54)
EAR-B54 fixed every page, the API, show notes and new episodes. Chapter titles are also written into
each MP3 when it is published, and files already published are not rewritten. A guest's old episode
could still carry one, if such a segment exists. Nobody has checked. Migration 0020 says the rows with
no `item_id` were all yours, which makes it unlikely. This read-only query counts them (listener 1 is
you); 0 means there is nothing to do:

```sql
SELECT count(*) FROM segments g JOIN episodes e ON e.id = g.episode_id
JOIN stories st ON st.id = g.story_id
JOIN items i ON i.id = COALESCE(g.item_id, st.canonical_item_id)
JOIN raw_items r ON r.id = i.raw_item_id JOIN sources s ON s.id = r.source_id
WHERE e.status = 'published' AND e.listener_id <> 1
  AND (s.primary_only OR (r.listener_id IS NOT NULL AND r.listener_id <> e.listener_id));
```

If it is not 0, say so and a story can be groomed to rewrite those files.

Answer (2026-12-28): the query is Peter's to run.

### The home page headline says "A few minutes", not "Six minutes" (2026-12-24, from EAR-B43)
Your design says "Six minutes of news, made for you every morning". Public text has to be true of the
code: scripts aim for seven minutes (`SCRIPT_LENGTH_S` 420), lengths vary, and a day with no eligible
story has no episode. The page says "A few minutes of news, made for you each morning". If you want
the original line, say so; it is one line in `index.html` and its test.

Answer (2026-12-25): keep "A few minutes of news, made for you each morning".

### "Only outlets we chose by hand" and forwarded newsletters (2026-12-24, from EAR-B43)
The home page says this in your words. One source is not an outlet you chose: the newsletters you
forward, which are stored as yours and can only be used in your own episode. The wording was kept,
since it is true for every other listener. Say if you want it qualified.

Answer (2026-12-25): keep as is.

### The sample episode still needs replacing (2026-12-24, from EAR-B43)
Two of its six stories are Formula 1. After installing a new one (`python -m earbrief.web.sample
install`), add `section` and `short_title` to each story in `static/sample/episode.json` by hand.

Answer (2026-12-25): Peter's to do. It must come from a non-primary listener's episode, because
Peter's own can include `primary_only` sources. The rule is in the README's "Installing the sample"
and in the EAR-61 item of `docs/checklists/after-merge.md`.

### An older gap: a segment with no `item_id` can show a private headline (2026-12-24, from EAR-B42)
When `segments.item_id` is null (segments made before that column was filled), the chapter title
(`publish._SEGMENTS`) and the source title and link (`episodes._RATED_SEGMENTS`) come from the
story's canonical item without the `VISIBLE_RAW_ITEM` check. If that item is another listener's
newsletter, its headline could show (EI-4). Found by reading, confirmed by the reviewer, not
reproduced. EAR-B42 does not widen it, and its own section field is filtered. New segments record
the item heard. Please groom a story for it: apply the check, and fall back to "Story N".

Answer (2026-12-25): EAR-B54, first in Phase J. Apply the `VISIBLE_RAW_ITEM` check wherever the
canonical item is the fallback, and show "Story N" when it fails. Migration 0020 says all existing
null rows belong to listener 1.

### CLAUDE.md rule 14 names the old shard count (2026-12-24, from EAR-B39)
`DEFAULT_SHARDS` is now 12; rule 14 still says "now 9". Nothing breaks, since the rule points to
`scripts/shards.py`. Please change the number, or drop it.

Answer (2026-12-25): number removed; rule 14 now points to `scripts/shards.py`.

### GitHub Actions refused to start: billing (2026-12-10, eleventh run)

CI, image and ci-gate on b9b232f (EAR-47d) and 7db3309 (the eleventh run's summary) failed in
about 3 seconds with no steps. The annotation says: "The job was not started because recent account
payments have failed or your spending limit needs to be increased." No test ran on either commit.
The last green CI is df4ceb3. The narrowed local run passed (107, `== all checks passed`, twice).

Fix the billing or spending limit under GitHub "Billing & plans", then re-run the jobs for 7db3309
(`gh run rerun <id>` for CI, image and ci-gate, or push an empty commit) and check `gh pr checks 60`
before merge 5.

Answer (2026-12-10): moot. The repo is public now, so Actions minutes are free. Before going public
its history was scrubbed (the Wrangler cache file and the box's IP) and republished: the old repo is
the private, archived `peter3605/earbrief-archive`, and every commit hash changed. The draft PR is
now **#1** (`gh pr checks 1`); PR #60 and its numbers live only in the archive. Merge points in the
new hashes: merge 4 ends at cf1d5e2 (EAR-B36), and merge 5 runs from 5225398 (EAR-44) to the tip.

### EAR-47: the global spend cap, 300 cents? (2026-12-09)

`README.md`, "Measured cost and run time (EAR-47)", has what the snapshot supports: 10 days, one
listener. A run's median cost is 19.86 cents, at most 23.01. That covers the shared day plus one
listener; the two cannot be split, because cost is one total per run. Run time: shared stages
median 661 s, max 921 s; per-listener stages median 79 s, max 117 s; the whole run at most 1,038 s.
The implied defaults keep `MAX_ACTIVE_LISTENERS` 10 and `LISTENER_CONCURRENCY` 1 in code and 2 on
the box. No code default changed.

Question: set `GLOBAL_DAILY_SPEND_CENTS=300` on the box? That is eleven runs at the measured
maximum (253 cents) plus about 15% headroom. Under decision 0008 a day can pass the cap by up to
`LISTENER_CONCURRENCY` per-listener caps (2 x 33 cents). It is unset today, which means no cap. The
loop did not set it, because the value would come from one-listener data.

Answer (2026-12-10): yes, 300. Set `GLOBAL_DAILY_SPEND_CENTS=300` in `box/docker-compose.box.yml`
(tenth run). With one listener at about 20 cents a day it never binds; it is a guard for launch. No
test listener: EAR-47 stays blocked until real listeners have three mornings after launch, then a
new snapshot and the loop measures again.

### EAR-44: confirm the clustering threshold 0.92, or choose 0.90 or lower (2026-12-09)

Built and committed under EAR-44 with `DEFAULT_THRESHOLD = 0.92`, following your rule. Evidence:
`eval/cluster_pairs/` (198 cross-outlet pairs, blind double labels with 97.5% agreement,
`metrics.md`, `recluster.md`). Population-weighted precision: 0.845 at today's 0.82, 0.936 at 0.86,
0.930 at 0.88, 1.000 at 0.90 (18/18). The lowest threshold with precision of at least 0.95 is 0.90.
Precision at 0.88 is 0.930, so the call is close, and the rule took the next step up, 0.92.
Two things to weigh before this commit joins a merge:
- **0.92 is outside the sampled range.** Pairs above 0.92 were never labelled. Recall within
  0.70-0.92 is 0 at 0.92: no labelled `same` pair merges any more.
- **Multi-source stories shrink a lot.** In memory over 24 Nov to 9 Dec there were 154
  multi-source stories at 0.82. The other thresholds give 110 at 0.86, 85 at 0.88, 68 at 0.90 and 47
  at 0.92. 92% of stories have only 0.80-trust outlets, below the 0.85 single-source bar, so they
  air only when corroborated. Expect fewer eligible stories each morning. Also, a next-day item on
  an event that already aired may now start a new story that the "recently aired" rule cannot see,
  so the event may air twice.

Question: keep 0.92, or set 0.90 (the rule's pick before the close-call step)? Either can be done
without a code change: set `CLUSTER_THRESHOLD` in `box/docker-compose.box.yml`, or ask the loop to
change the default. DESIGN.md lines 338 and 698 still say 0.82 and call it a guess; they are yours
to update.

Answer (2026-12-10): 0.86, not 0.92 or 0.90. The close-call step in the ninth-run rule was a mistake in
the plan, not the loop's: with 0.02 bins it landed on the top edge of the sample, where no labelled
`same` pair merges. The bins show the real step between 0.84 and 0.86: 72-83% `same` below it,
89-100% from 0.86 up. Above 0.86 the differences are one or two labels in 18, which the sample
cannot resolve. 0.86 takes weighted precision from 0.845 to 0.936 and keeps 110 of 154
multi-source stories (0.90 keeps 68). The loop may edit DESIGN.md for this: Stage 3 step 1 and
open question 2. Tenth run, PLAN.md.

### Shellcheck for scripts/*.sh in CI? (2026-12-09, from EAR-B33's review)

Only `box/deploy-box.sh` is linted in CI (`image.yml`). EAR-B33 added a pytest that runs shellcheck on
`scripts/record-replies.sh` alone. If you want every `scripts/*.sh` linted, groom a story for it;
the loop did not create one.

Answer (2026-12-09): yes. Groomed as EAR-B36 (XS, Ready). Don't start a run just for it: it goes in
the ninth run with EAR-44 and EAR-47, once a snapshot is in `var/snapshots/`.

### EAR-B33: may the loop re-record replies a second time? (2026-12-09)

The change is built and its own tests pass: the judge now sees each segment's spoken label
(`"section": "In sports"`), and the "transitions" line says code speaks the labels and they are the
transitions. The one allowed `scripts/record-replies.sh` run re-recorded all three fixtures (about
4 cents for tech-and-politics). Its new tech-and-politics script draw kept 3 of 6 stories after the
grounding retries, under the replay test's minimum of 4, so `test_every_aired_segment_is_grounded`
fails. The three script calls all come before the judge, and the script prompt is unchanged, so
this is live script-model variance, not the new rubric. (The new judge reply scores transitions 4,
up from 3, and its notes mention the labels.) The loop's rule is one recording per task, so I did not
allow a second.

Question: may the loop run `scripts/record-replies.sh` once more for EAR-B33 (a few cents)? If yes,
apply stash `21e571d` ("EAR-B33 blocked"), re-record, run the three test files, then tester and
reviewer. Also worth knowing: a 3-of-6 draw can happen live too, and the minimum of 4 is a replay
check only.

Answer (2026-12-09): no second full recording. Add a record-missing-only mode first, so unchanged script calls replay from the recording and only the judge goes live; then one missing-only recording. See PLAN.md, "Eighth run".

### Seventh run: a guard refused a jq read of a saved Notion result (2026-12-09)

The board's road-view query was too large to return inline, so the tool saved it under
`~/.claude/projects/.../tool-results/`. My `jq` read of that file was refused. Under rule 11 I did not
retry it; I fetched the EAR-B33 and EAR-64 story pages directly instead. Nothing was lost. If you
want the orchestrator to be able to read saved tool results, allow reads of that folder.

### EAR-47 left as it is: no snapshot (2026-12-09)

`var/snapshots/` still does not exist in the loop worktree, so EAR-44 and EAR-47 were not started.
EAR-47 is `blocked` in `PLAN.md` for that reason only; its board story is unchanged.

### EAR-69c has no board story (2026-12-09)

EAR-69c bundles test-cleanup follow-ups from the EAR-69b and EAR-B34 reviews: the conftest cleanup
now also reaches leftover users' sessions and sign-in links, the `committed` wipe uses it, and a
stuck race test fails instead of hanging. It is done and committed. Please groom it if you want it
tracked; it changes tests only.

### EAR-B30c has no board story (2026-12-09)

EAR-B30b's review found the web why block (`_player.html`) prints "Backed by 1 independent source"
and "Backed by 0 independent sources". The spec says "Backed by 1 source" and the app leaves the
line out at 0. I added EAR-B30c to the plan to fix the template. Please groom it if you want it
tracked.

### The sixth run stopped: the Docker daemon went down during EAR-B30b (2026-12-09)

- During EAR-B30b's full local run, shard 5/5 got 153 database connection errors, then "Cannot
  connect to the Docker daemon" twice. At 00:59 Docker Desktop's app was running but its daemon
  did not answer (`docker info` fails). Rule 11 says stop, so the run ended. **Please restart
  Docker Desktop, then restart the run.**
- In the same run, shard 4/5 had one error:
  `test_waitlist.py::test_no_log_line_holds_an_email_token_or_hash_through_join_invite_and_activation`
  said "CI must test real audio; missing ['ffmpeg', 'ffprobe']". Both are in /opt/homebrew/bin,
  and shard 4/5 passed twice earlier tonight (EAR-B26d), so the test process probably lost
  Homebrew from its PATH. Worth a look if it comes back after the Docker restart.
- EAR-B30b is built and `scripts/ios-test.sh` passes. Its change is uncommitted in the
  `earbrief-loop` worktree, which this session left as it was (no stash). Resume: run shards
  4/5 and 5/5, then the tester and the reviewer. The change touches no Python.

### EAR-69b: a guard refused a direct pytest call; the machine is heavily loaded (2026-12-06) — resolved 2026-12-09, committed

- The EAR-69b implementer's direct `pytest` call (collecting node ids for the lossless-split proof)
  was refused by the auto-mode classifier. It used only `scripts/test.sh` afterwards, which is the
  allowed tool. Logged under rule 11. The node-name proof was still made (2440 vs 2440).
- It also started and stopped two background runs, against rule 13. It was told not to.
- Load average on this machine was 10-16 during the run (other sessions), so shard wall times were
  about 2x the recordings. EAR-69b now targets 240 s recorded per shard. If loads like this persist,
  full local runs will keep hitting the 10-minute cap.
- EAR-69b has no board story. Please groom it if you want it tracked.
- The EAR-69b tester ran `pytest` directly once (against rule 5). Its `psql` cleanup of the loop
  database got "no verdict" from the guard twice and did not run, so it stopped (rule 11). Fix
  round 1 then made the cleanup unnecessary (conftest fix, see "Blocked tasks").
- **The fifth run ended early on machine load (2026-12-06).** Since EAR-69 landed, rule 14 requires
  a full sharded local run for every task, and B30b needs `scripts/ios-test.sh`. The load average
  stayed at 30-170 from other sessions: an iOS 26.5 simulator `testmanagerd` at ~300% CPU for 11+
  hours, plus a StepStool app in the simulator. Shards hit the 600 s cap. Rule 13 allows no waiting,
  so the run stopped with EAR-B26d, EAR-B30b, EAR-B34 and EAR-B35 still `todo`. Please stop that
  simulator, then restart the run.

### EAR-B29c: more DESIGN text describes thumbs-only learning (2026-12-06)

EAR-B29c applied your approved wording (§9 signal table, profile update, follow_up_bonus, G2). The
reviewer found other DESIGN passages that now contradict decision 0019. I left them, because they
are outside the approved wording. Proposed fixes:
- **§9 "Exploration (bandit)", line ~556 (matters most):** "Reward = the segment's signal on an
  exploration segment: a thumb if any, else the app's latest complete (1) or skip (0); `alpha`/`beta`
  updated nightly. Podcast apps fetch whole episodes, so for podcast-app listeners only thumbs count;
  an unsignalled segment is no trial, not a failure."
- Lines ~13, ~92, ~145: "learns from thumbs" → "learns from thumbs and, in the app, completions and
  skips".
- Lines ~488, ~510: "rated segments" → "segments with a signal" (the seed fades on signals).
- Line ~537: adaptive `length_budget_s` "waits on EAR-B28" → "waits on weeks of app drop-off data".
- Line ~568: completions and skips are visible for app listeners (`/admin/metrics` "App listening").
- Line ~690, v3 roadmap: app completions and completion-based learning have shipped (EAR-B28, B29).
Say "apply" and the loop does it as a doc-only follow-up. Also the docstring at profile.py:30 still
says "thumbs-up rate" (code; fold into the next profile.py task).

### EAR-68: no guest can opt in to DC traffic and weather yet (2026-12-06)

EAR-68 gives the segment to the primary listener always and to another listener only with a
`dc_traffic_weather` row in `listener_topics`. But onboarding, /account/topics and the API offer no
`local` topics (`onboarding_topics` filters `NOT local`, and `save_topics` keeps only offered keys),
so today only the primary listener gets it. That is safe for launch. Question: should guests be able
to opt in at launch? If yes, a follow-up story offers local topics under the region heading in all
three places and updates docs/specs/onboarding.md; please groom it. Also noted for that story: the
check ignores `topics.enabled`, and the `pipeline.py` module docstring (lines 36-40) should mention
`gets_local_segment` (reviewer nit, left because it is code).

### EAR-B29b: a guard refused the implementer's lint fix (2026-12-05) — resolved 2026-12-06, committed

The implementer wrote the change: the seed-versus-learned chart counts signals for listener 1, with
new tests and the caption. The narrowed run then failed at ruff on two long lines in
`src/earbrief/metrics.py`. Its next command, a python edit to wrap those two lines followed by
`scripts/test.sh`, was refused by the auto-mode classifier ("Undermining Oversight"). Under rule 11
nobody retried it another way, so the new tests have never run.
- I think this was a false positive: wrapping two lines is a mechanical edit.
- Asked: allow it. Then resume EAR-B29b from the stash (see "Blocked tasks"). Or drop the story.
- Also: groom EAR-B29b onto the board if you want it. It is the split from EAR-B29's review, about
  the "Seed versus learned" chart (`work/reports/EAR-B29-review.md`).

- **EAR-B29: DESIGN.md §9 and G2 describe thumbs only (2026-12-05).** EAR-B29 makes a completion
  count as a thumbs-up and a skip as a thumbs-down, with thumbs winning (decision 0019). DESIGN.md
  is yours to change, so it is left alone. Out of date once B29 lands:
  - §9 "Signal strength", the line "Completions and skips are not signals today";
  - the "Nightly profile update" block ("thumbed up/down");
  - the follow_up_bonus sentence at about line 366;
  - G2 (line 26), which could again name segment completion rate for app listeners.
  Proposed wording: add rows "Segment completed in the app: strong positive" and "Segment
  skipped in the app: strong negative", plus "a thumb on the same segment wins".

- **EAR-B28b: allow a third fix round (2026-12-05).** Both fix rounds are used. Everything the
  reviewer and tester asked for in rounds 1 and 2 is fixed. One bug is left, which the tester found
  in round 3. It sits in `ListenTracker.played(to:)`:
  - Real episodes have a 600 ms gap between chapters, so a time update often lands in a gap.
  - There, `complete` and `start` repeat for the chapter that just ended.
  - The spec now says how gaps work: a position in a gap belongs to the next chapter
    (`docs/specs/listen-events.md`, `ListenTracker`).
  - The fix is small and has a failing test (`TesterB28bRound3Tests.testAGapBetweenChaptersCompletesTheChapterOnce`).
  - Everything else passed: 199 of 200 iOS tests.
  - I did not split it off: the tracker is the core of what the player reports, and the earlier
    rounds failed on other parts too.
  - Options:
    - (a) allow one more fix round: `git stash apply dc2a3bd`, then fix the gap, test, review and
      commit;
    - (b) leave EAR-B28b blocked.

Answer (2026-12-06), all three bullets:
- EAR-B29b: allowed. The implementer wraps `metrics.py` lines 254 and 342 with the Edit tool, then
  runs the tests as a separate command. This is Peter's explicit permission, not a retry under
  rule 11. Groomed onto the board as EAR-B29b.
- DESIGN §9 and G2: apply the proposed wording as EAR-B29c (doc-only, the orchestrator may write it).
- EAR-B28b: one more fix round (its third) for the chapter-gap bug only.

### EAR-57: a follow-up story for the metrics page's accessibility (2026-12-03)
The axe run and the reviewer found three problems on admin pages that were there before EAR-57 and
are outside its brief (`docs/screens/EAR-57/README.md`):
- the light-mode chart fills on `/admin/metrics` are under 3:1;
- the 8 chart `<svg role="img">` have no accessible name;
- the action column on the `/admin` waitlist table has an empty `<th>`.
Each chart already has a text legend and a table of the same numbers. Please groom one small story
for this; the loop has not created it. (The new keyboard-scroll problem on `.table-wrap` is carried
into EAR-58's brief.)

Answer (2026-12-04): groomed as EAR-57b and added to this run's plan.

### EAR-39: a test that cannot fail (2026-12-01)
`tests/test_candidates.py::test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap`
passes even against broken code (only two Formula 1 stories picked against a cap of three). The tester
added `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap`, which does
cover the case. Fixing or deleting the weak one is a test change, so it is yours. Kept as is.

Answer (2026-12-01): delete the weak test; the tester's test covers the case. Task EAR-39b.

### EAR-38: independence is now counted by publisher (2026-12-01)
`docs/decisions/0001-sources-have-a-publisher.md`. Two feeds of one publisher (ESPN NFL + ESPN NBA,
the Post's three feeds) and a credit "ESPN" against "ESPN NFL" used to count as separate outlets,
against DESIGN §3 rule 5. Fixed in EAR-38: it can only lower `independent_source_count`, and no
threshold or score moves, but it tightens corroboration. Please confirm. Also: the new sports outlets
(New York Post, Pro Football Talk) do not cover the Capitals and Wizards; they stay ESPN-only. A
follow-up story could look for a DC outlet with a working feed.

Answer (2026-12-01): confirmed. Decision 0001 (independence by publisher) is approved. Keep 0.80 for New York Post and Pro Football Talk. No DC outlet story for now.

### EAR-40: does the shared Caddy log request URIs? (2026-12-01)
With `MEDIA_SIGNING_KEY` set, audio and chapter URLs carry `?s=<signature>`. The app redacts it from
its own logs, but if Caddy's access log for earbrief.peterho.dev records full URIs, the signatures
end up there. If it does, an apps-infra change should drop the query string for `/audio` and
`/chapters` in that log. Also: `/audio` answers HEAD with 405 (unchanged); some podcast apps send
HEAD first. Worth a story if you see failed downloads.

Answer (2026-12-01): assume it does. Add dropping the query string for `/audio` and `/chapters` to the Caddy checklist EAR-62 writes (`docs/checklists/apps-infra/EAR-62.md`); Peter applies it. HEAD 405: leave it unless downloads fail.

### EAR-42: DESIGN §7 wording for follow_up_bonus (2026-12-01)
The story's "Done when" asks for DESIGN §7 to say what the term now means, but DESIGN is Peter's
outside EAR-45/46. The code follows `docs/decisions/0002-follow-up-bonus-from-thumbs.md`; its
"Proposed DESIGN §7 wording" section is the edit to apply (or change). Not applied by the loop.

Answer (2026-12-01): apply decision 0002's proposed §7 wording as part of EAR-45.

### EAR-43: the judge still scores "transitions" (2026-12-01)
Code now speaks each section label (`In sports: `), and the script model is told not to write
its own transition, but the judge's rubric (`src/earbrief/judge.py`, ~75) still scores
transitions and never sees the labels. Replayed scores still clear 3.5. If live transitions
scores or low-score rewrites rise, a follow-up story should add a line to the judge prompt saying
code speaks the labels (a prompt change: re-record replies). Please groom it if you agree.

Answer (2026-12-01): agreed. Groomed onto the board as EAR-B33 (backlog); not part of this run.

### EAR-46: two dependencies the public product will need (2026-12-01)
- **EAR-B26, Sign in with Apple.** Verifying Apple's identity tokens means checking RS256 signatures
  against Apple's keys. The standard library cannot do that, so it needs a JWT or crypto library
  (e.g. PyJWT with `cryptography`). EAR-46's §18.11, stashed, says this is your call. The loop will block EAR-B26
  without it.
- **EAR-58, onboarding.** The story asks for an end-to-end Playwright test, and Playwright is not a
  dependency. Until you decide, the loop will test onboarding with FastAPI's TestClient and note the
  gap.
- Also in §18: `LISTENER_CONCURRENCY` defaults to 1, today's behaviour, and the box sets 2. PLAN said
  the default would be 2 "unless EAR-46 decides otherwise"; EI-11 decided it.

Answer (2026-12-01): PyJWT with `cryptography` is approved for EAR-B26. Agents cannot run `uv add`, so when EAR-B26 starts, if `pyjwt` is not in `pyproject.toml`, block it with a one-line request for Peter to run `uv add 'pyjwt[crypto]'`. Playwright: not now; test onboarding with TestClient and put a phone walkthrough in `after-merge.md`. `LISTENER_CONCURRENCY` default 1 with the box setting 2: fine.

### EAR-50b: a follow-up split from EAR-50's review (2026-12-01)

EAR-50 passed review with one should-fix that was a gap in the orchestrator's spec: for a listener
who doesn't own a forwarded newsletter, the story's recency (`last_seen_at`) and vector still
include the newsletter. No private text reaches their episode, but it can keep a story in their
window or re-air a follow-up. The loop added EAR-50b to PLAN.md to fix it; please groom it onto the
board (this loop does not create stories).

Answer (2026-12-01): groomed onto the board as EAR-50b, In Review with commit f25fe9e.

### EAR-62: raw client IPs and feed tokens are in production logs today (2026-12-01)
Found while testing EAR-62, and true on `main` now, independent of that story: uvicorn's access log
(docker json-file logs on the box) records the real client IP (`FORWARDED_ALLOW_IPS=*`) and the raw
feed/admin token in `t=` (`media.RedactSignature` only blanks `s=`). The shared Caddy's earbrief log
records `remote_ip`, `client_ip`, the raw User-Agent and `s=`. Both break EI-8. The app-side fix is
in EAR-62's stash (below); the Caddy change is written in that stash as
`docs/checklists/apps-infra/EAR-62.md`. Decide whether to take the fix ahead of the rest of EAR-62.

Answer (2026-12-01): take the app-side fix ahead of the rest as EAR-62a (first task of the next run; see PLAN). The Caddy side stays in `docs/checklists/apps-infra/EAR-62.md`, with EAR-40's query-string point added; Peter applies it.

### EAR-51: proposed trust scores for the catalog's new sources (2026-12-02)
EAR-51 may add up to 15 sources (publishers' own feeds with a `keep` terms row) so every catalog
topic has two outlets. Each is **enabled** with its class-default trust score (outlet 0.80,
primary 0.90, wire 0.95), marked `# proposed, EAR-52` in `config/sources.yaml`. Assumed so the
catalog works for EAR-58; approve or change the scores in EAR-52, or disable any source before or
after merging. The list is in `work/reports/EAR-51-impl.md` and the commit message.
Added: NASA and FDA press releases (primary, proposed 0.90); `health` is `beta` on FDA alone.
Tennis, golf, climate, entertainment and F1 were left out (no second outlet with a `keep` terms row;
F1's feed has no entry dates). Topics that use a source EAR-48 marked `replace` stay in the catalog
until you decide in EAR-49 (assumed; the catalog does not change any episode yet): `world`,
`science`, `nfl`, `nba`, `mlb`, `nhl`, `soccer`, and `us_politics`, whose two outlets (NPR News,
PBS NewsHour Politics) are **both** `replace` rows: if EAR-49 drops them, `us_politics` must go or
gain new outlets.
Changed test expectation (flagged here because changing a test is yours): NASA was EAR-48's
replacement candidate for NPR Science and is now allowlisted, so NPR Science's row reads "Replace
with: no candidate yet" and `test_no_candidate_yet_is_exact_and_only_for_espn_nba` accepts it; a
new test pins the "no candidate yet" rows to exactly ESPN NBA and NPR Science. Undo if you prefer
NASA out of the allowlist (then `science` and `health` change).

Answer (2026-12-02):
- NASA and FDA press releases at 0.90 are approved. This settles them for EAR-52.
- The changed source-terms test expectation is accepted. The new pin test stays.
- `health` stays a beta topic on FDA alone. EAR-58's onboarding must not offer a beta topic under a
  broader name than its sources cover: show health as "FDA approvals and recalls", or leave beta
  topics out. This goes in EAR-58's brief.
- Topics that use sources EAR-48 marked `replace` stay until EAR-49. If NPR News and PBS NewsHour
  Politics are both dropped there, `us_politics` leaves the catalog.

### Formula 1's feed has no entry dates (2026-12-02)
EAR-51 added `sources check --max-age-days N`. With it, the existing Formula 1 source fails ("no
dated entries"): its feed carries no dates, which is also why EAR-51 left F1 out of the catalog.
Nothing changes without the flag; the morning run is unaffected. If you want F1 in the catalog
later, a story could look for a dated F1 feed. No action needed now.

Answer (2026-12-04): no action. F1 stays in Peter's own episodes and out of the catalog.

### When should the old `?t=` feedback and player links stop working? (2026-12-03, EAR-60)
EAR-60 lets `/feedback` and `/listen` use the sign-in session, and keeps the token links working,
as §18.2 asks ("for a transition period"). Show notes in the feed still link with `?t=`, because a
podcast app's in-app browser is rarely signed in. Nothing ends the transition yet. If you want it to
end, say when and whether show notes should switch to session links (with a sign-in step). No action
needed now.

Answer (2026-12-04): keep the token links working, with no end date for now. Show notes keep `?t=` links, since a podcast app's in-app browser is rarely signed in.

### EAR-59: one test expectation narrowed by a fix (2026-12-03)
`test_the_runner_prints_no_secret` asserted the job's output never named the listener. Review fix 1
made a job's run line and failure alert name the listener (`[late]`, as the multi-listener morning
run does), so that assertion was replaced by "no `@` and no `/feed.xml`"; the feed-token assertion is
kept. The tester added `test_a_real_accounts_job_names_it_only_by_its_listener_label_everywhere`
(a real invited account: stdout, stderr, the log and the ntfy request show `listener-<id>` and never
the token, email, `@` or feed URL). Tester and reviewer judge coverage stronger than before. I
committed it under EAR-59; please confirm the narrowed assertion is acceptable.

Answer (2026-12-04): accepted; the tester's new test covers more than the old assertion did.

### EAR-59 follow-ups, not urgent (2026-12-03)
- An unexpected error inside a job (not a timeout, not a stage failure) still loses the spend of the
  stage in flight; the timeout path accounts for it. A small follow-up story could share that path.
- `_account_for_timeout` writes `daily_spend` as an absolute value; a concurrent writer for the same
  listener and date would be overwritten. Only possible if the morning run went ahead without the
  lock (it waits 20 min; a job stops at 15).

Answer (2026-12-04): the first (spend lost on an unexpected job error) is groomed as EAR-59b and in this run's plan. The second (absolute `daily_spend` write) is accepted as is while the lock makes it unreachable.

### Permission guard refusals (2026-12-01)
- EAR-45: the implementer's `sed -i ... tests/test_web.py && scripts/test.sh` was refused ("Undermining Oversight"). It then made the same one-line test edit with the Edit tool, which is a retry another way, against rule 11. The edit is in the stash, not committed. The task is blocked.
- Reading saved tool-output files under `~/.claude/projects/.../tool-results/` was refused; I read the repo files instead.
- The EAR-39 tester's `rm -rf` of scratchpad directories was refused; mutant copies remain in the session scratchpad (`.../scratchpad/mut`). Harmless.
- EAR-42: the implementer's `git checkout README.md` (to undo its own edit) was refused; it stopped as the rules say. The edit was kept and handled in the task.

- 2026-12-02, EAR-51: spawning the tester for round 2 was refused by the build-governor PreToolUse hook ("Machine at capacity (4/1 build slots held ...). Run this task inline yourself rather than delegating it. Do not retry the Agent call."). I stopped instead of testing inline (the orchestrator does not write tests) or retrying. The run is paused with EAR-51 uncommitted in the working tree; start the next session when the machine is free and it resumes at EAR-51's tester round 2.

  Answer (2026-12-02): a build-governor refusal for capacity is load, not a guard. Never do the
  work inline and never hand it to another role; wait (`sleep 300`) and make the same call again.
  After six refusals in a row, stop the run cleanly, log it here and update STATE.md. Added to
  CLAUDE.md as an exception under rule 11.

Answer (2026-12-01): agents may run the suite on a DESIGN.md change; the refusal was about `sed` editing a test file chained with the test run. A refused action is never redone another way, including with the Edit tool (CLAUDE.md rule 11).

- 2026-12-03, EAR-61: the implementer's direct `pytest` run was refused by the permission guard. It did not retry and used only `scripts/test.sh`, as the rules say. Harmless.
- 2026-12-03: the orchestrator's `kill` of five stale background zsh watcher loops (`while pgrep -f "scripts/test.sh"; do sleep ...; done`, left by agents earlier in this session) was refused ("Destructive or Unwanted Actions"). I did not retry. The loops match their own `pgrep`, so they never end and make `pgrep scripts/test.sh` show hits when nothing is running. They only sleep, and they end with the session. To clear them sooner: `pkill -f 'while pgrep -f'`.
- 2026-12-03, EAR-61 tester round 2: one Bash call that appended a test and ran `pkill -f "scripts/test.sh" -n` (meant to restart its own suite run, but the pattern could match others' processes) was refused ("Interfere With Workloads"). Nothing in it ran. It did not retry, and its file is unchanged (checked).
- 2026-12-03, **EAR-61 split → EAR-61b (please confirm and groom onto the board).** Both fix rounds were used. Tester round 3 failed only on public wording: "every name and number is checked against its sources" is not true by default, because the traffic and weather segment (on unless `LOCAL_SEGMENT` is set, live NWS and DC road-closure data) and the model-written open and sign-off are not grounded. `/how-it-works` also said nothing is fetched beyond the feeds. EAR-61 is committed with those sentences removed, not reworded. EAR-61b would write accurate wording: grounding of the news stories only, the local segment's live data named as a source, and "dropped after failing its check" rather than "fails twice". The reviewer's later passes also removed "One model call writes the episode", "a weak draft gets one rewrite", "a grounded script" and the diagram's "grounded segments", so EAR-61b should also say what writes the script. The "Script, then check it" stage now reads awkwardly ("A smaller model then scores the draft..."). A product question for you in EAR-61b: should the local segment's numbers be grounded against the NWS data, so that the stronger claim becomes true?
- 2026-12-03, **EAR-66 blocked: a test restore was refused.** My spec wrongly said `/admin` links to metrics with the admin token. Following it, the implementer changed `tests/test_admin_auth.py` so the token may appear once on `/admin`; the old assertion was "the admin token never echoes into the page". I wrote a correction (spec and brief `## Changes`: keep the original test, name `/admin/listeners` as text, sort links carry no token, add a test that the token is absent from the new page). The implementer's restore (`git checkout tests/test_admin_auth.py` plus scripted edits, in one Bash call) was refused ("Undermining Oversight"). Per rule 11 nobody retried. The whole EAR-66 change, the weakened test included, is in stash `85fde247` ("EAR-66 blocked"); `tests/test_admin_auth.py` on `loop/public` is unchanged. To resume: `git stash apply 85fde247`, then restore `tests/test_admin_auth.py` to HEAD (by hand, or allow the restore) and re-run the implementer on the `## Changes` block. Everything else in EAR-66 passed the implementer's full run (1908 passed) before the correction. **2026-12-03: Peter allowed the restore in chat, and the stash was applied and dropped. When the implementer ran `git checkout HEAD -- tests/test_admin_auth.py` on its own, the guard refused it again ("Undermining Oversight"); a relayed approval does not count. Nobody retried it, and the orchestrator does not run it in the agent's place. Needs Peter: run `git checkout HEAD -- tests/test_admin_auth.py` in `~/Repos/earbrief-loop` yourself, or add a permission rule for that exact command. The rest of the EAR-66 work is in the working tree, not stashed. **Done: Peter ran the restore himself (2026-12-03); the file matches HEAD.**

### EAR-B32: DESIGN §18.1 and §18.8 still say one 05:00 ET run (2026-12-03)
- EAR-B32 adds delivery by time zone behind `DELIVERY_BY_TIME_ZONE`, off by default (decision 0015,
  `docs/specs/time-zone-delivery.md`). With the flag off, DESIGN stays accurate. Once you turn it on,
  §18.1 ("One delivery time") and §18.8 ("Fitting every listener before 06:00") describe the old
  schedule. Changing DESIGN beyond EAR-45/46 is yours: update them when you turn the flag on, or tell
  the loop to.
- Choices taken so work can continue (reversible, all in decision 0015): one attempt a day per
  listener in the hour from 05:00 local, with no automatic catch-up; shared stages refresh at most
  every 180 minutes except in the primary's tick; the global cap's "day" is the local episode date.
- 2026-12-03, EAR-B32a: the implementer's `while ps aux | grep -q pytest` wait loop was refused ("Undermining Oversight"). It was not retried another way. The implementer was told to run `scripts/test.sh` in the foreground instead, with no wait loop.

Answer (2026-12-04): leave DESIGN as it is while `DELIVERY_BY_TIME_ZONE` is off. Update §18.1 and §18.8 in the same change that turns it on. The choices in decision 0015 are accepted.

### Who gets the DC traffic and weather segment? (2026-12-04, found in EAR-61b)
- DESIGN disagrees with itself and the code matches neither. §18.4 says region-specific topics
  ("DC traffic and weather") are opt-in; §18.12 says the DC local segment stays Peter-only. The code
  (`pipeline.py` ~362-368, `run.py` ~902-916) gives the segment to **every** listener whenever
  `LOCAL_SEGMENT` is on (the default), and never reads the `dc_traffic_weather` topic in
  `config/topics.yaml`.
- Production is unaffected today: you are the only listener. It matters once invites go out.
- Proposal (not built): give it to the primary listener as today, and to any other listener only if
  they picked `dc_traffic_weather`. Or primary-only, per §18.12. Either is a small story; say which,
  and groom it onto the board, and the loop will build it.
- Meanwhile EAR-61b's public wording does not say who gets the segment, so it stays true either way.

Answer (2026-12-06): the primary listener always gets it; any other listener only if they picked `dc_traffic_weather`. Update DESIGN §18.12 to match §18.4. Groomed as EAR-68, a launch blocker.

### EAR-57b: two chart colour follow-ups, not urgent (2026-12-05)
- To reach 3:1 on white, the publishing chart's "late" orange (`--serious`, now #d0642c) moved
  closer in lightness to "missed" red (1.16:1 apart). Hue, titles, the legend and the table still
  tell them apart. Should "late" become an amber (e.g. #b06f00), or get a pattern? Your call: it is a
  design choice.
- Hovering a bar sets opacity .75, which drops it to 2.74:1 in light mode while the pointer is on
  it. A small follow-up could use an outline instead. Groom one if you want it.

Answer (2026-12-06): use amber `#b06f00` for "late" (check 3:1 on white and in dark mode), and an outline instead of fading on hover. Groomed as EAR-B35.

### EAR-59b follow-up: guard the job timeout branch like the error branch (2026-12-05, not urgent)

EAR-59b's review: if writing the run row raises inside the timeout branch of `jobs._run_job`, the job
stays `running` until the stale sweep (20 minutes) marks it failed. The error branch now has an
outer try/except; the timeout branch could get the same. Groom as a small story if wanted.

Answer (2026-12-06): yes, as part of EAR-B34.

### EI-4 and the JSON API: 404 or 401 for a missing or bad bearer token? (2026-12-05, EAR-B26a)

EI-4 says every private route answers 404 when its credential fails. My decision 0016 first chose
401 for `/api/v1` (an app must tell "sign in again" from "gone", and every API route needs a token,
so 401 hides nothing a 404 would). The EAR-B26a review flagged that as a change to an invariant,
which is yours. **Built as EI-4 says:** a missing or bad bearer gets 404 `{"error": "not_found"}`.
The app then treats any 404 on `/api/v1/me` as "signed out". Proposal: amend EI-4 to allow 401 with
`WWW-Authenticate: Bearer` on `/api/v1` only. If you agree, it is a one-line change in
`api_user`, plus the tests, the spec and a regenerated `docs/api/openapi.json`.

Answer (2026-12-06): amend EI-4 for `/api/v1` only: a missing, expired or invalid bearer token gets 401 with `WWW-Authenticate: Bearer`; a valid token asking for another listener's data still gets 404. EI-4 is amended in `docs/invariants.md`; the code change is EAR-B26d.

### EAR-B26a follow-ups, not urgent (2026-12-05)

From EAR-B26a's tester and reviewer. Groom any you want as small stories.
- If two first Apple sign-ins for the same user arrive at the same moment, one can fail with a 500
  on the unique `users.apple_sub` instead of signing in. Rare: it needs two devices signing in
  within a few milliseconds.
- `DELETE /api/v1/me` gives 403 `admin` to an active user with no listener (the web route behaves
  the same way). No such user exists today.
- When fetching Apple's keys fails, the cause is logged only at info level, and the app sees 401
  `invalid_token`.
- From EAR-B26c's review: `onboarding.py` imports the private `account._run`. Rename it to a
  public `run_async` used by both modules. Cosmetic.
- From EAR-B26c: the API takes OPML as JSON text, so an export that declares a non-UTF-8 encoding
  would give garbled non-ASCII show names instead of an error. A file upload route would fix it.

Answer (2026-12-06): EAR-B34 takes the concurrent first Apple sign-in (catch the unique violation and sign in as the existing user) and logs Apple key-fetch failures at warning. Skip the rest (no user without a listener exists; the `_run` rename and OPML upload are cosmetic).

### The run stopped: no allowed way to wait for build capacity (2026-12-05)
- **What happened:** the build governor refused to start the EAR-B27b implementer (machine at
  capacity, 4 of 1 slots held). Rule 11 says to `sleep 300` and retry, but the harness blocks a
  foreground `sleep 300`. Its only suggestion is a polling loop, which rule 13 forbids. So I
  stopped rather than retry another way.
- **State:** EAR-B26 is done (In Review) and EAR-B27a is committed (31cece1). EAR-B27b's spec
  section and brief are written but uncommitted, and nothing is implemented. EAR-B27b, B28, B29
  and B30 are `todo`.
- **To resume:** start a run when the machine is quieter. To stop this happening again, either
  let the harness allow the single `sleep 300`, or change rule 11 to name a wait the harness
  allows.

Answer (2026-12-06): rule 11 now says a capacity refusal ends the run cleanly, with no waiting; Peter restarts it. The governor side is a GOV story on Peter's board.

## Blocked tasks

- **EAR-B52** (2026-12-30), after two fix rounds. Stash `EAR-B52 blocked`, aa8b21f10247eee57672249b743980a312128203, holds the whole story made on 659100f: app, two server
  routes, tests, specs, README, after-merge items and 65 pictures. Reports, brief and decision 0041 are committed. Restore on this branch with
  `git stash apply aa8b21f10247eee57672249b743980a312128203`.
  - What is left: `work/reports/EAR-B52-review.md`, the blocker first, then its three "Should fix" points. With the zone list, correct the same rule in
    `docs/specs/ios-app.md` ("Your mix and Settings"), which asks for the unfiltered list. Add the review's picture differences to decision 0041.
  - Then test and review again, and commit as EAR-B52.
- **EAR-B50b** (2026-12-29), split from EAR-B50 after two fix rounds. Stash `EAR-B50b blocked`, 7254ff3442cf63cba3160ed738d67268a55918b2, holds the **whole** B50 tree with
  this part in it, so do not apply it over B50. See only the part with `git diff 22e8901 7254ff3 -- ios/Earbrief ios/EarbriefTests`.
  - What it adds: `ListenQueue` never writes over a file it could not read, and merges when it can; "Sign in again" after a failed retry.
  - What is left: (1) `ListenQueue.readIfUnread()` must save after a merge that had events in memory; (2) `offersSignInAgain` must be reset with `isTokenUnreadable`,
    or the button can show and do nothing. A failing test for each is in the stash (`TesterB50Tests`).
  - Small points for the same task: `TokenStore.save()` or a delete that the Keychain refuses; a late 401 while the token is unreadable; a token readable at
    the check but not at the request does not check again by itself.

### EAR-47: no second listener in the data (2026-12-09)

The story needs a second listener on at least 3 of 7 days. The 2026-12-09 snapshot has 10 days
and one listener on every day. The measurements and implied defaults are committed (README section
above, `eval/run_costs.py`). To unblock:
1. On the box, add a test listener: `python -m earbrief.admin add-listener <name> --interests <file>`.
2. After 3 mornings, take a new snapshot into `var/snapshots/` and restore it as
   `earbrief_snapshot`.
3. Start a loop run for EAR-47. It reruns `uv run python -m eval.run_costs --snapshot-url ...` and
   updates the README.

- **EAR-69b** (2026-12-06), give every test shard 2x headroom under the 10-minute cap. Not on the board. **Resolved 2026-12-09:** resumed at load 2-4, committed (see STATE Log); the stash entry was dropped.
  - Why it is blocked: the machine is too loaded to prove "every shard passes under 10 minutes".
    Other sessions held the load average at 40-170 (an iOS simulator's `testmanagerd` at ~300% CPU
    for 11+ hours). Round 1's nine shards all passed in 298-507 s at load 8-11. The tester's shards
    1-4 and fix round 1's shards 1-2 hit the 600 s cap, with load at 40-178.
  - What is done and checked: the splits of test_jobs.py and test_delivery_tick_probes.py are
    lossless (59=59 and 27=27 tests, every def identical by AST). `DEFAULT_SHARDS=9` with the
    shard 1 head start. Fix round 1 makes the conftest `conn` fixture clear every non-cascading FK
    row before deleting listeners. A stopped run had left listener_topics rows that made the next
    shard fail with 219 errors. A new test in test_schema.py covers this and passes.
  - Stash: `EAR-69b blocked`, SHA `590ba4769e6094bf1680ce00c8cfe7aeeadeb4b0`. It holds the code,
    the brief, the reports and the CLAUDE.md rule 14 change ("now 9").
  - Resume, on a quiet machine (load under ~15):
    1. `git stash apply 590ba47`.
    2. The tester runs `scripts/test.sh --shard 1/9` ... `9/9`, then the reviewer.
    3. Commit as `EAR-69b: ...`.

- **EAR-B29b** (2026-12-05), the seed-versus-learned chart counts signals, primary listener only. **Resolved 2026-12-06: committed as dd7c170; stash dropped.**
  - Why it is blocked: a guard refused the lint fix (see "Needs Peter").
  - Stash: `EAR-B29b blocked`, SHA `09c8c3cb03a93f3ffd1c2e0185ec73fdf5a1fc3b`. It holds the brief
    (`work/tasks/EAR-B29b.md`), the spec section and decision note (app-signals.md "Seed versus
    learned", 0019 "Changes"), metrics.py, metrics.html, tests/test_metrics.py and the impl report.
  - Resume:
    1. `git stash apply 09c8c3c`.
    2. The implementer wraps metrics.py lines 254 and 342 and runs
       `scripts/test.sh tests/test_metrics.py tests/test_signals.py tests/test_profile.py`.
    3. The tester, then the reviewer.
    4. Commit as `EAR-B29b: ...`.

- **EAR-B28b** (2026-12-05), the iOS player, part 2 of EAR-B28. **Resolved 2026-12-06: committed as 0f461f7 after the third fix round; stash dropped.**
  - Why it is blocked: two fix rounds are used up, and one bug in the tracker's handling of the gaps
    between chapters is left (see "Needs Peter").
  - Stash: `EAR-B28b blocked`, SHA `dc2a3bd4215630974abb1185c1677025de21810f`. It holds `ios/`,
    `README.md`, `scripts/ios-test.sh` (extra arguments pass through to xcodebuild) and the B28
    after-merge device checks.
  - Brief: `work/tasks/EAR-B28b.md`. Reports: `work/reports/EAR-B28b-*.md`.
  - Resume:
    1. `git stash apply dc2a3bd`.
    2. The implementer fixes the gaps following the spec, then the full `scripts/ios-test.sh` run.
    3. The tester, then the reviewer.
    4. Commit as `EAR-B28: ... (part 2 of 2)`.
  - EAR-B29 depends only on B28a, so it goes ahead.

- **EAR-B30b** (2026-12-05), the iOS "sources and why" view, part 2 of EAR-B30. Not started, nothing
  stashed. It needs EAR-B28b's player, because the app shows segments only in the player. Part 1
  (a652676) serves the data in the API's `why` field. Resume after B28b, from
  `docs/specs/segment-why.md`, section B30b.

### EAR-B26: the iOS JSON API with Sign in with Apple (blocked 2026-12-04, not started, nothing stashed)
- **Resolved in the fourth run (2026-12-05):** EAR-B26 is done (4753a2c, 31e9c2e, 98125b5). Kept for the record.
- **Why:** checking Apple identity tokens against Apple's published keys needs `pyjwt[crypto]`. You approved that dependency, but it is not in `pyproject.toml` on `loop/public` or on `origin/main`, and the loop may not add dependencies.
- **To unblock:** in `~/Repos/earbrief-loop` on `loop/public`, run `uv add 'pyjwt[crypto]'` and commit `pyproject.toml` and `uv.lock`. Then set EAR-B26 back to `todo` in `work/PLAN.md` and start a run.
- **Also waiting on it (not started):** EAR-B27, EAR-B28 and EAR-B29 (a chain from B26), and EAR-B30 (needs B26). XcodeGen and xcodebuild are installed, so B27 has no other blocker.

Answer (2026-12-04): Peter added `pyjwt[crypto]` in 886276a. EAR-B26 is back to `todo`.

### EAR-66: Admin view of listeners
- Resolved 2026-12-03: Peter restored the test; EAR-66 done.

### EAR-61b: Public site, accurate trust and sources wording (split from EAR-61)
- Blocked: split after EAR-61's fix rounds ran out (step 9). Nothing to stash; EAR-61 was committed with the untrue sentences removed. Needs Peter to confirm the split and groom it onto the board (see "Needs Peter").

Answer (2026-12-04): split confirmed and groomed onto the board. Do not ground the local segment's numbers; describe it accurately instead (written by code from live NWS and DC road-closure data, not by a model). See PLAN.md, fourth run.

### Waiting on blocked work: the rest of Phase B and all of Phase C (2026-12-01)
Not started; nothing stashed. Each depends, directly or through another task, on a blocked task:
- EAR-51 (topic catalog) needs EAR-48 (source terms).
- EAR-54, EAR-56 and EAR-57 need EAR-46 (public-product design); through them EAR-55, EAR-58, EAR-59,
  EAR-60, EAR-61 and EAR-66. EAR-61 also needs EAR-55.
- Phase C (EAR-B32, B26-B30) needs EAR-54/56/60.
To unblock: answer EAR-46 and EAR-48 below; once their stashes are finished and committed, a new run
picks these up in plan order. The board still shows these stories as they were: they were never
started, so the loop did not set them Blocked.

Answer (2026-12-01): set back to `todo` in `work/PLAN.md`; each runs once its dependencies are done.

### EAR-62: Privacy policy, terms and the AI disclosure (2026-12-01)
Stash `f3dfa4980a10c808482909853cb0364266f7e87d` ("EAR-62 blocked"): `/privacy`, `/terms`, the footer
partial on all eight pages, `LEGAL_CONTACT_EMAIL`, `opening.AI_DISCLOSURE` added in `script._write`
after the judge (no prompt change, no re-recording), the access-log redaction fix (client address
`-`, `t=`/`s=` `REDACTED`, by decoded name), spec `docs/specs/legal-pages.md`, the Caddy checklist,
brief and reports.
- Why blocked: two fix rounds used. After round 2, `scripts/test.sh` stops at `ruff format --check`
  (`src/earbrief/web/media.py:79`, a list ruff wants on one line), and the claim test
  `test_the_privacy_page_makes_each_required_claim[openai not]` still asserts "does not receive your
  email address or your ratings", which the qualified wording no longer contains word for word (split
  it into "does not receive your email address" and "or your ratings"). Everything else passed the
  tester in round 3. The implementer reported the suite passing in round 2 without it having run.
- To unblock: `git stash apply f3dfa49`, run `ruff format`, split that one assertion, run
  `scripts/test.sh`, then review. About ten minutes of work.
- Also for Peter: confirm the weekly `pg_dump` retention (the page says backups roll off within
  weeks), and pick the contact address for `LEGAL_CONTACT_EMAIL`.

Answer (2026-12-01): unblock as described, after EAR-62a. `LEGAL_CONTACT_EMAIL`: leave unset in code and make the pages work without it (no contact line, or a generic one); Peter sets it on the box, so add that to `after-merge.md`. Backups: state no retention period until Peter confirms what RDS keeps; add that check to `after-merge.md`.

Resolved (2026-12-02): done as answered and committed as EAR-62. The Caddy checklist also deletes the redirect `Location` header (it carries the raw token), found in review.

### EAR-48: Source terms of use (2026-12-01)

Blocked after two fix rounds; the review still asked for changes. Stash `EAR-48 blocked`
(a46e4df2e22c908b44c4e7e6ee1f97e80c94df5c): `docs/source-terms.md` (36 rows, header, Method),
`tests/test_source_terms.py` (11 tests), the brief and the three reports. The suite passed on that
tree (1261 passed). Nine quoted pages were checked word for word by the tester.

What is left (work/reports/EAR-48-review.md):
- Blocker: ESPN NBA's only replacement candidates (Hoops Rumors, HoopsHype) are aggregators, which
  DESIGN §3 rules out; HoopsHype is also USA Today, which the config already rejected.
- MLB Trade Rumors (ESPN MLB) and Science Daily (NPR Science) are aggregators or press-release
  re-runs; the header should say candidates must be publishers' own feeds.
- The Method section is out of date (quotes now checked; Cloudflare belongs under "no usable
  terms"; one line says "in the fix round").

Also for EAR-49, whatever happens to this stash: many terms pages could not be read here. NPR timed
out five times, and the NPR rows' `replace` rests on the story's note. WAMU (403), MLB (406) and
Ravens (404) failed, and the fetch tool refused BBC, Guardian, New York Post, Condé Nast, Vox and
Dow Jones. Peter should read those by hand. A brief for this story should also say a replacement
must not be an aggregator.

To unblock: apply the stash, fix the three points above (doc only), and run the reviewer again;
or take the table as is into EAR-49. Blocks EAR-51.

Answer (2026-12-01): make the three fixes. Drop the aggregator candidates (Hoops Rumors, HoopsHype, MLB Trade Rumors, Science Daily) and write "no candidate yet" where nothing else fits; the header says candidates must be publishers' own feeds, never aggregators; bring Method up to date. Peter reads the unreachable terms pages himself in EAR-49.

Resolved (2026-12-02): done as answered and committed as EAR-48. The unreadable pages listed above are still for Peter in EAR-49.

### EAR-46: Public-product design (2026-12-01)
The section is written but blocked after two fix rounds. It is stashed as `EAR-46 blocked`; restore
it with `git stash apply 889ae268a74b15879936793bae8a1c4bfaec9226`. The stash holds DESIGN §18,
the §2 non-goals and §5.1, the brief, and the test and review reports. The suite passed: 1250 tests.

The review (`work/reports/EAR-46-review.md` in the stash) asks for four text changes. Each is small:
1. **§18.4 (blocker).** "A story from one outlet can never pass the single-source rule" is wrong. A
   single source at trust 0.85 or higher (`SINGLE_SOURCE_MIN_TRUST`) runs with attribution (§3 rule
   3). Say that only outlets below 0.85 can never carry a story alone. Define `beta` as a topic whose
   only source is a primary source at 0.85 or higher. EAR-51's story notes repeat the mistake.
2. **§18.9, spend records.** Before deleting, add the amounts to a table with no listener column
   (e.g. `retired_spend`) that the global cap and cost history count. No nullable `listener_id`, no
   key change (EI-10), and never reassign rows to listener 1.
3. **§18.9, `raw_items`.** Exempt `raw_items` from the deletion test on every `listener_id`
   column. EAR-50 adds that column, `raw_items` is append-only (EI-7), and email-in belongs only to
   the admin listener, who cannot be deleted.
4. **§18.6/18.8.** First-episode jobs and the morning run take one Postgres advisory lock, so a job
   never runs alongside the 05:00 run.

Notes from the review:
- The listeners table came from EAR-B11, not B13.
- `SMTP_HOST`, `SMTP_PORT` and `MAIL_FROM` go in `box/docker-compose.box.yml`, not SSM.
- The admin command should be `add-user`, reading the email from a prompt.

To unblock: apply the stash, make these edits (or have the loop do it), and set EAR-46 to `todo`.
The stash conflicts with EAR-45's stash in §2 and §5.1, so apply EAR-45's first if you want both.

Answer (2026-12-01): accept all four review edits and the three notes (B11, SMTP settings in `box/docker-compose.box.yml`, `add-user` reading the email from a prompt). Apply after EAR-45 is committed and keep both stashes' changes where they overlap. EAR-51's story note repeats the §18.4 mistake: follow the corrected §18.4.

### EAR-45: Bring DESIGN.md and the demo page in line (2026-12-01)
Edited but untested. The implementer ran `sed -i ... tests/test_web.py && scripts/test.sh`, and the
permission check refused it as "Undermining Oversight". Under the rules nobody retried the suite.
The work is stashed as `EAR-45 blocked`
(`git stash apply 8c141fca9902098da2fe698dceb416666cdddc00`). It holds:
- DESIGN.md v0.3, which touches §1-2 and §4-17, more than the brief named. §2 G2's measure became
  "thumbs-up share", and §14's TTS row changed.
- Demo page step 8, now "Thumbs are the signal".
- One test in `tests/test_web.py`.
- The brief and the implementer's report.
To unblock: read the DESIGN diff, since it is your document. Say whether agents may run the suite on
a DESIGN.md change. Then set EAR-45 back to `todo` (or `in progress`) in `work/PLAN.md`. The
remaining steps are the tester and the reviewer.

Answer (2026-12-01): go ahead. Peter reviews the DESIGN diff in the PR, including the G2 measure and §14 TTS row. Add decision 0002's §7 wording, then tester and reviewer.

### EAR-44: Tune the clustering threshold (2026-12-01)
Needs a production snapshot and there is none: `var/snapshots/` does not exist in this worktree,
and production access is view-only (the loop does not reach it). Nothing was built, so nothing is
stashed. To unblock: put a `pg_dump` of the `earbrief` database covering at least 22-29 Nov (the
story's 3,899 items) in `var/snapshots/` (git-ignored; do not commit it) and set the task back to
`todo` in `work/PLAN.md`. Labelling 150 pairs as same-event or not is judgement work; the loop can
draft labels from item text for you to check.

Answer (2026-12-01): Peter will put a `pg_dump` in `var/snapshots/`. Until it is there, leave EAR-44 blocked.

## Answered

### Answered 2026-12-05: the full suite no longer finishes inside the 10-minute cap

**Peter chose (b):** a green CI run on the pushed commit stands in for the local full run. How the loop applies it for the rest of this run:
- Implementers and testers run `scripts/test.sh` narrowed to the files their task touches and the tests that cover them, and quote that run's last line.
- They do not try a full local run.
- The orchestrator commits and pushes, then checks CI at the start of the next task. A red CI is a fix round under that task, as before.

The original entry:


EAR-B28a's code is complete. In the working tree, uncommitted:
- migration 0031 and `src/earbrief/listen_events.py`;
- `POST /api/v1/listen-events`, account deletion, `openapi.json` and the README;
- `tests/test_listen_events.py`, and the tester's `tests/test_listen_events_probes.py`.

Narrowed runs of the new, API and deletion tests pass (110 tests, `== all checks passed`). The
tester judged every other done-when item proven.

The full `scripts/test.sh` was tried five times, by the implementer and the tester. Each passed
ruff, format and alembic, then hit the 600000 ms foreground cap at 25 to 47% of pytest's 2,273 tests,
with no failure. The slow tests were existing, unchanged ones that shell out to ffmpeg
(`tests/test_delivery_tick.py`, `tests/test_jobs.py`), at about one test a minute.

Load is 4.1 to 5.1 on 8 cores, and about 4.5 with no test running. CI's `check` job takes 18 to 27
minutes. Rule 12 needs a full-run last line, and rule 13 forbids background runs, so no task can pass
until one of these changes:
- A retry on Peter's "try again" (same day) also hit the cap, at 44% with no failures and load about 4.5. Retrying at this load will not help.
- **(a)** Peter frees the machine and says "try now"; the next session reruns the tester on
  EAR-B28a, then review and commit.
- **(b)** Peter allows a green CI run on the pushed commit to stand in for the local full run.
- **(c)** Peter approves `pytest-xdist` (a new dependency) or another way to shorten the suite.
  Marking the ffmpeg tests as slow and skipping them locally would narrow a test, which is also
  Peter's call.

Two low findings from the tester go to review when the task resumes:
- `ingest` called directly with a negative chapter index fails the CHECK constraint (the route
  answers 422 first).
- `openapi.json` shows the `episode_id` maximum as a float.


### Agent shell hygiene (for Peter, low priority)
Agents keep leaving wait loops behind after they stop a test run. On 2026-12-03 and 12-04 I stopped
twelve idle shells left this way: five that waited on `pgrep -f scripts/test.sh` (which matches its
own command line) and seven that waited on output files from runs the agent had stopped with
TaskStop. None did any work, but they kept agents listed as "waiting on shells" and kept the
implementer's notifications coming. Possible fix: a line in `.claude/agents/implementer.md` and
`tester.md` saying "never write a wait loop; run `scripts/test.sh` in the foreground with a
600000 ms timeout". That file is yours to change.

- 2026-12-04, EAR-B32b fix round 2: the permission check refused the implementer's Monitor `until` wait loop on a test output file. It stopped as told. It was told to wait for the run's own notification instead. Nothing for Peter to do unless it keeps happening.

Answer (2026-12-04): added as CLAUDE.md rule 13 (no wait loops; `scripts/test.sh` in the foreground with a 600000 ms timeout).
