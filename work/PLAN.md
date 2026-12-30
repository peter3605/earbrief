# Plan: milestone public

Every Launch Control story an agent can do, from the hardening fixes through the public web launch
to the iOS app, in one run. Planned 2026-11-30. The story text (done-when, notes and traps) is in
`work/stories.md`, snapshotted from the board the same day; the board wins if they differ.

**Decisions already made (2026-11-30); do not reopen them:**

- Earbrief becomes a public product: web first, the iOS app shortly after.
- It stays mainly a portfolio piece, so it is **free, behind a waitlist, and capped** on active
  listeners rather than paid.
- Sign-in on the web is an emailed magic link; Sign in with Apple arrives with the app.
- Delivery stays 05:00 ET for every listener until EAR-B32.
- Server-rendered Jinja with HTMX where it helps; no SPA.

**Resuming after the first run (Peter's answers, 2026-12-01).** Every answer is in
`work/BLOCKED.md`; do not reopen one. Order for the next run:

1. **EAR-62a** first: the access-log redaction only, split out of the EAR-62 stash (production
   logs hold raw client IPs and feed tokens today). Read that part of the change with
   `git stash show -p f3dfa49` (or `git show f3dfa49:<path>`), brief the implementer to re-apply
   only it, then test, review and commit. Leave the stash itself for step 6.
2. **EAR-39b**: delete the test that cannot fail (Needs Peter entry, EAR-39).
3. **EAR-45**: `git stash apply` the "EAR-45 blocked" stash, add decision 0002's §7 wording, then
   tester and reviewer. Agents may run the suite on a DESIGN.md change.
4. **EAR-46** after EAR-45 is committed: apply its stash, resolve the §2/§5.1 overlap keeping
   both changes, make the review's four edits and three notes, then review.
5. **EAR-48**: apply its stash, make the three doc fixes, then review.
6. **EAR-62**: apply its stash after EAR-62a (drop what 62a already committed), `ruff format`,
   split the one assertion, then test and review.
7. Then Phase B in table order, and Phase C.

**Doc-only fixes.** When a reviewer's remaining findings are documentation text only (as on
EAR-45, EAR-46 and EAR-48), the orchestrator may make those text fixes itself instead of spending a
fix round, then run the reviewer again; such a task gets three review rounds. Code, templates and
tests are still the implementer's.

**Reports must show the suite ran.** An implementer or tester report without the last line of its
final `scripts/test.sh` run (`== all checks passed`, or the step that failed) is not DONE or PASS;
send it back. In the first run one implementer reported a passing suite it had not run.

**Fourth run (Peter's answers, 2026-12-04).** `pyjwt[crypto]` is in `pyproject.toml` (886276a), so
EAR-B26 is unblocked. Order: EAR-61b, EAR-57b, EAR-59b, then Phase C (EAR-B26, B27, B28, B29, B30).
- **EAR-61b:** describe the traffic and weather segment as written by code from live NWS and DC
  road-closure data, not by a model, rather than grounding its numbers. Grounding is claimed for
  the news stories only. Say what writes the script and what checks it, true on every path.
- **iOS (B27 on):** the app lives in `ios/` in this repo, built with XcodeGen, tested by
  `scripts/ios-test.sh` on a simulator, which the tester runs. Do not add an iOS job to CI: macOS
  runners cost money on this private repo. Signing, devices, TestFlight and App Store work go in
  `after-merge.md`.

**Fifth run (Peter's answers, 2026-12-06).** Order: EAR-69, EAR-68, EAR-B28b, EAR-B29b, EAR-B29c,
EAR-B26d, EAR-B30b, EAR-B34, EAR-B35.
- **EAR-69** first: shards make a full local run possible again (CLAUDE.md rule 14). No new
  dependency (no pytest-xdist); split by test file, balanced by recorded durations or file size,
  every test in exactly one shard, and a test that proves it. CI may keep running the whole suite.
- **EAR-68** is a launch blocker: the primary listener always gets the segment, any other listener
  only if they picked `dc_traffic_weather`; update DESIGN §18.12 to match §18.4.
- **EAR-B28b** gets one more fix round (its third), for the chapter-gap bug only, following the gap
  rule in `docs/specs/listen-events.md`. Resume from stash `dc2a3bd`.
- **EAR-B29b**: resume from stash `09c8c3c`. Peter allows the refused fix: the implementer wraps
  `metrics.py` lines 254 and 342 with the Edit tool, then runs the tests as a separate command.
- **EAR-B29c** is doc-only: the orchestrator may write it. Use the proposed wording in
  `work/BLOCKED.md` (completed and skipped in the app as strong signals, a thumb on the same
  segment wins; G2 names segment completion rate for app listeners).
- **EAR-B26d**: EI-4 is amended in `docs/invariants.md`; change `api_user`, the tests, the spec and
  regenerate `docs/api/openapi.json`. The app keeps treating a 404 on `/api/v1/me` as signed out
  and also treats 401 that way.
- **Build governor:** a capacity refusal now ends the run cleanly (CLAUDE.md rule 11). No waiting.

**Seventh run (Peter, 2026-12-09).** A short run. Peter is merging prefixes of `loop/public` into
`main` while it runs: never rebase, merge or reset; keep adding commits and pushing. Order:
1. **EAR-B33**: tell the judge that code speaks the section labels. A prompt change: re-record the
   replies with `scripts/record-replies.sh` once.
2. **EAR-64**, staging: build what lives in this repo (the deploy workflow and box scripts that
   deploy to staging, run one fake-provider morning there, and promote only if it publishes). All
   AWS and apps-infra work goes as a patch with exact commands in
   `docs/checklists/apps-infra/EAR-64.md`. Read `~/Repos/apps-infra` but never change it. The story
   goes In Review, noting that the infra part is Peter's.
3. **EAR-53 prep**, doc-only, the orchestrator writes it: `docs/checklists/apps-infra/EAR-53.md`,
   SES for earbrief.peterho.dev (domain identity, DKIM records for Cloudflare, SMTP user and its SSM
   parameters, SMTP_HOST/SMTP_PORT/MAIL_FROM in `box/docker-compose.box.yml`, and a draft of the
   production-access request). The board story stays as it is.
4. **EAR-67 prep**, doc-only, the orchestrator writes it: `docs/checklists/launch.md`, launch day in
   order. The board story stays as it is.
5. **EAR-44 and EAR-47** only if a pg_dump is in `var/snapshots/`; otherwise leave them.

**Eighth run (Peter, 2026-12-09).** One task: EAR-B33, with a fix to how replies are recorded.
Peter is still merging prefixes of `loop/public` into main: never rebase, merge or reset.
- **Why:** the seventh run's one allowed recording re-ran the script model as well as the judge.
  Its tech-and-politics draw kept 3 of 6 stories, under the replay test's minimum of 4, so the
  recording failed replay although only the judge's prompt had changed. Re-recording again is a
  dice roll; do not do it.
- **First, a record-missing-only mode** (`scripts/record-replies.sh --missing-only`, or
  `EARBRIEF_RECORD_REPLIES=missing`): during a recording run, a call whose request matches the next
  recorded entry is answered from the recording and never sent to the provider; only calls with no
  matching entry go live. The new recording is the calls actually made, so replies left unused are
  dropped. Tests prove an unchanged call is never sent live, a changed one is, and the written
  recording replays cleanly. Default recording behaviour does not change.
- **Then EAR-B33:** apply stash `21e571d`, run `scripts/record-replies.sh --missing-only` once (only
  the judge calls should go live), then the three test files, tester and reviewer. If the
  missing-only recording still fails replay, block it with the reason; no further paid runs.

**Ninth run (Peter, 2026-12-09).** Three tasks, in this order: EAR-B36, EAR-44, EAR-47 (Phase E).
Peter is still merging prefixes of `loop/public` into main (merge 3 is a652676, merge 4 is 7f97196):
never rebase, merge or reset. Everything this run commits goes in a later merge.
- **The snapshot.** Peter dumped production's `earbrief` database to `var/snapshots/earbrief-<date>.dump`
  and restored it into a database named `earbrief_snapshot` on the loop's Postgres: the same server,
  user and password as `DATABASE_URL`, with the database name changed. First check that it exists and
  has `pipeline_runs` rows; if it does not, block EAR-44 and EAR-47 as before and do EAR-B36 alone.
- **Snapshot rules.** Read it only from `uv run python` (or a script under `eval/` run with `uv run`),
  read-only. Never write to it, never point `DATABASE_URL`, `scripts/test.sh` or a test at it, and
  never copy rows into the repo or a report. Commit only aggregates and, for EAR-44, the labelled
  pairs: item ids, headlines, outlets, similarity, label. Those are public news; no emails, user or
  listener ids, ratings or anything else about a listener.
- **EAR-B36** first. Story text in `work/stories.md`.
- **EAR-44.** The agents label the pairs themselves by reading both items' headlines and summaries;
  no model API calls. Sample pairs across cosine 0.70-0.92 in bins of 0.02, with every bin
  represented, at least 150 in all. The rule for the threshold: a false merge counts an outlet as
  independent corroboration of an event it did not report, which is worse than a missed merge. So
  take the lowest threshold whose precision on the sample is at least 0.95. If the sample is thin
  near that point or the choice is close, take the higher one and add a "Needs Peter" entry. The
  re-clustering check runs in memory against the snapshot, not in the database. If the new
  `DEFAULT_THRESHOLD` breaks the script-regression replay, one `scripts/record-replies.sh
  --missing-only` run is allowed; if replay still fails after it, block with the reason.
- **EAR-47.** From `pipeline_runs` in the snapshot. If there are fewer than 7 days, or a second
  listener is on fewer than 3 of them, write every number the snapshot does support into the README,
  name the gap, and block the story with a "Needs Peter" entry. To fill the gap, Peter adds a test
  listener with `python -m earbrief.admin add-listener <name> --interests <file>` on the box and
  takes a new snapshot after 3 mornings. **Defaults:** the README states the defaults the numbers imply for
  `MAX_ACTIVE_LISTENERS`, `GLOBAL_DAILY_SPEND_CENTS` and `LISTENER_CONCURRENCY`. Change one in code
  only if the new value is more conservative than today's; a looser one goes under "Needs Peter".

**Tenth run (Peter, 2026-12-10).** Two small tasks (Phase F), both from Peter's answers in
`work/BLOCKED.md`. Peter merges prefixes of `loop/public`: merge 3 is a652676, merge 4 ends at
bf0371e, and merge 5 starts at 24fb932 and takes everything through this run's last commit, so main
never runs at 0.92. Never rebase, merge or reset.
- **EAR-44f, commit as `EAR-44: ...`.** `DEFAULT_THRESHOLD` 0.92 to 0.86.
  - Update `cluster.py`'s docstring and the test that asserts the default.
  - In `eval/cluster_threshold.py`, remove the close-call step from `choose_threshold` and its tests:
    it picked a threshold outside the sample. Keep the 0.95 rule's pick as a reported line, not as
    the choice.
  - Add a "Decision" section to the `eval/cluster_pairs/` README with Peter's 0.86 and his reasons
    from BLOCKED.md. Nothing there may still say 0.92 is chosen.
  - Regenerate `recluster.md` for 0.82 against 0.86 from `earbrief_snapshot`, which is still there.
    The ninth run's snapshot rules all still apply.
  - DESIGN.md: Stage 3 step 1 gets 0.86, and open question 2 is marked answered with the date and a
    pointer to the sample.
  - after-merge.md: replace the 0.92 watch item. Watch the first three mornings at 0.86 (story,
    eligible and segment counts, episode length, an event airing twice). If episodes run short, set
    `CLUSTER_THRESHOLD=0.82` in `box/docker-compose.box.yml`.
  - Tester and reviewer. If replay breaks, one `--missing-only` recording, as in the ninth run.
- **EAR-47c, commit as `EAR-47: ...`; the story stays blocked.** Set `GLOBAL_DAILY_SPEND_CENTS=300`
  in `box/docker-compose.box.yml`, replacing the comment that says it stays unset. Tick or reword
  the EAR-56 item in after-merge.md that asks Peter to set it. Reviewer only, unless a test reads the
  compose file.

**Eleventh run (Peter, 2026-12-10).** One task (Phase G), from EAR-47c's review. Peter merges
prefixes of `loop/public`: merge 4 ends at bf0371e, and merge 5 takes 24fb932 through this run's
last commit, so the threshold, the cap and this fix reach main together. Never rebase, merge or
reset.
- **EAR-47d, commit as `EAR-47: ...`; the story stays blocked.** The `jobs` service checks
  `GLOBAL_DAILY_SPEND_CENTS` (`src/earbrief/jobs.py`), but in `box/docker-compose.box.yml` only
  `worker` and `tick` set it. Once `FIRST_EPISODE_JOBS` is on, first episodes would skip the cap.
  - Move `GLOBAL_DAILY_SPEND_CENTS: "300"` into the shared `*settings` block, so every service that
    builds an episode gets it from one place, and remove it from `worker` and `tick`.
  - Widen the test that requires `worker` and `tick` to match: every service that reads the cap
    (`worker`, `tick`, `jobs`) must resolve it to 300.
  - Check what else `jobs.py` reads. Another setting that `worker` sets and `jobs` lacks (for
    example `LISTENER_CONCURRENCY`) gets the same value the same way; say so in the commit. Anything
    that would change a value goes under "Needs Peter".
  - Remove the "Before you do (EAR-47c review)" warning from the EAR-59 item in
    `docs/checklists/after-merge.md`.
  - Reviewer. Tester too if the change goes beyond the compose file and its test.

**Twelfth run (Peter, 2026-12-15).** One task (Phase H). All five public-launch merges are on
main, and `loop/public` was fast-forwarded to main (a979eca). PR #1 is merged, so after the first
push open a new draft PR with `gh pr create --draft`; its number replaces #1 in STATE.md. Never
rebase, merge or reset.
- **EAR-B37**, story in `work/stories.md`: bump every action in `.github/workflows/` to its current
  Node 24 major, and nothing else.
  - Read each action's releases and changelog with WebFetch before bumping it.
  - Brief the implementer with the exact version for each line.
  - Reviewer. No tester is needed unless a workflow step itself changes.
  - The PR's own CI is the test: CI, ci-gate and the image build must pass with no Node 20
    annotation. Say in the summary which annotations remain, if any.
- **Nothing else.** EAR-47, EAR-B2 and EAR-B13 need real listeners' data and stay as they are.

**Thirteenth run (Peter, 2026-12-24).** Phase I only: EAR-B38 to EAR-B43, in table order, then stop.
Source: `docs/design/redesign/loop-plan.md`; the board wins if they differ. Peter merged origin/main
into `loop/public` before the run (c137afe). The draft-PR number stays #3.
- **Approved by Peter; do not reopen** (runs 13 to 16):
  - Self-host Schibsted Grotesk (SIL Open Font License) as woff2 in `web/static`, and bundle it in the iOS app, with its licence file. If downloading it is refused, log it under Needs Peter and carry on with the system font behind the same token, so the font can drop in later.
  - Replace decision 0009 with a new decision for the redesign. Still no CSS framework, no JavaScript build step and no third-party requests at run time.
  - Change tests that pin old page wording, layout or colours to pin the new ones. Tests of isolation, credentials, claims, contrast, page weight and structure keep their strength.
  - Rename pages and redirect the old addresses, as the stories say.
- **Rules for every page and screen** (runs 13 to 16):
  - The `.dc.html` files and `screens/*.png` are references. Match their layout, colour, type and wording. Do not copy their code.
  - They show light mode at one size. Derive dark mode from the same tokens. Web pages must work at 375 and 1280 pixels wide.
  - Keyboard use, visible focus, reduced motion, 44-pixel targets and no sideways scroll.
  - Every form still works without JavaScript.
  - **Looking is part of done.** Tests cannot judge this work. For each page story, after the tester passes, the orchestrator renders the pages with `scripts/render-pages.py` and takes screenshots at 375 and 1280, light and dark. Use a local browser or headless Chrome's `--screenshot`, with no new dependency. For iOS use `xcrun simctl io booted screenshot`. Compare each with its file in `screens/`, list the differences in the review report, and send visible ones back as a fix round. Save the final shots in `docs/screens/<story id>/`. If no screenshot can be taken, do not mark the story done.
  - The text on public pages must be true of the code. "Checked" is claimed for news stories only.
  - Listeners never see the words "feed", "RSS" or "rule". Say "podcast app" and "your mix".
- **The stop.** End the run after EAR-B43, even though later phases have tasks. Peter looks at the
  home page before the look spreads.
- **The summary** says where to cut the merge. EAR-B38 to EAR-B40 change the morning run, so suggest
  merging them as a piece of their own, after 07:00 ET, and list what the next morning's log should show.

**Fourteenth run (planned 2026-12-24; ready to start, Peter 2026-12-25).** Phase J only: EAR-B54, then
EAR-B44 to EAR-B48, then stop. Peter has seen run 13's home page and said to go.
- **The second merge piece ends at 380f49c** (run 13's summary). Every commit after it, starting with
  the one that records these answers, stays out of that piece and belongs to the next one.
- The approvals and rules in the thirteenth run's paragraph apply unchanged.
- EAR-B48 is a document only: no code, no paid calls, and `docs/DESIGN.md` is not edited.
- The summary says where to cut the merge.

**Fifteenth run (planned 2026-12-28; begins when Peter starts it).** Phase K only: EAR-B55, EAR-B56,
EAR-B57, in table order, then stop.
- The approvals and rules in the thirteenth run's paragraph apply unchanged.
- EAR-B55 starts with its spec and decision record, committed before any code. Topic changes, both
  added and removed, reach the listener's next episode. What they typed, their podcasts and what ratings have
  taught are kept. A listener who changes nothing hears no difference, and the primary's episode is
  unchanged. Any model call is budgeted and never fires once per tap; if it fails, the old mix is used.
- No credibility rule, threshold or trust score changes. `DELIVERY_BY_TIME_ZONE` stays off.
- Shared stories (decision 0034) stay proposed and are not built.
- The summary says where to cut the merge.

**Sixteenth run (planned 2026-12-24 as run 15, moved 2026-12-28; approved by Peter 2026-12-28).** Phase L only: EAR-B49 to EAR-B53, then stop.
It can follow run 15 without waiting for a merge, because it all lives on `loop/public`, but it still
needs Peter's go, which turns the phase's statuses to `todo`.
- The approvals and rules in the thirteenth run's paragraph apply unchanged. Screenshots come from
  `xcrun simctl io booted screenshot`.
- Read `docs/specs/ios-app.md`, `docs/specs/listen-events.md` and decisions 0017, 0018 and 0020. Keep
  the API client, auth, download store, listen queue and tracker. iOS 17, no packages.
- Topic lists come from the API: MLB, Health and DC traffic in the pictures are only examples. The same goes
  for delivery times in the pictures; follow EAR-B56.
- Every story checks VoiceOver labels, the largest accessibility text size, dark mode, and a small and
  a large iPhone.
- The summary says where to cut the merge.

**Seventeenth run (Peter, 2026-12-30).** EAR-B52 (a third fix round), EAR-B53, then EAR-B50b (its fix, up to two fix rounds), then stop. The sixteenth run's rules apply unchanged.

**Done when:**

- Every task in the run's phase is `done`, or `blocked` with its reason in `work/BLOCKED.md`.
- Every commit is on `loop/public`, pushed, with CI green on the draft PR.
- `docs/checklists/after-merge.md` lists everything only Peter can do or check, by story.
- Each finished story is In Review on Launch Control (or its update is in `work/BOARD.md`).

Status is one of `todo`, `in progress`, `done`, `blocked`, or `not started: waits for Peter` (never pick
these up; only Peter turns them to `todo`).

## Phase A: fixes from the plan review

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-37 | Link the feedback page and web player from every episode's show notes | | done |
| EAR-39 | Record why each candidate story was left out of an episode | | done |
| EAR-38 | Let NFL, NBA and NHL stories pass the single-source rule with a second independent outlet | EAR-39 | done |
| EAR-40 | Sign audio and chapter URLs so an episode cannot be fetched by guessing its id | EAR-37 | done |
| EAR-41 | Push an alert when a source is auto-disabled | | done |
| EAR-42 | Score follow-ups to stories you rated up (follow_up_bonus) | | done |
| EAR-43 | Rework the open, transitions and lead segment from the first listening notes | | done |
| EAR-62a | Keep client IPs and feed tokens out of the app's access log (split from EAR-62's stash) | | done |
| EAR-39b | Remove the test that cannot fail (from EAR-39's review) | | done |
| EAR-44 | Tune the clustering threshold on the first weeks of real data | | moved to Phase E |
| EAR-45 | Bring DESIGN.md and the demo page in line with what was built | | done |
| EAR-69 | Split scripts/test.sh into shards that each finish in under 10 minutes | | done |
| EAR-69b | Give every test shard 2x headroom under the 10-minute cap (orchestrator follow-up, 2026-12-06: shards ran past the cap under load) | EAR-69 | done |
| EAR-69c | Test cleanup follow-ups: `committed` wipe uses clear_other_listeners; cleanup reaches users' sessions and sign-in links; B34's Covers docstrings and the `_blocked_signin` timeout (from EAR-69b's and EAR-B34's reviews) | EAR-69b | done |

## Phase B: the public web launch

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-46 | Write the public-product design: accounts, topic catalog, onboarding, limits and API | EAR-45 | done |
| EAR-48 | Compile each allowlisted source's terms of use for its feed | | done |
| EAR-50 | Keep forwarded newsletters out of other listeners' episodes | | done |
| EAR-50b | Take a non-owner's story recency and vector from the items they can see (split from EAR-50's review) | EAR-50 | done |
| EAR-51 | Build the topic catalog: topics each covered by at least two independent outlets | EAR-48 | done |
| EAR-54 | Add accounts with email magic-link sign-in and a session cookie | EAR-46 | done |
| EAR-55 | Add the waitlist and invites, capped by active listeners | EAR-54 | done |
| EAR-56 | Add a global daily spend cap and fit every listener's episode before 06:00 | EAR-46 | done |
| EAR-57 | Build the web app's shared layout and design system | EAR-46 | done |
| EAR-58 | Build onboarding: pick topics, refine in your own words, subscribe | EAR-51, EAR-54, EAR-57 | done |
| EAR-59 | Make a new listener's first episode right after onboarding | EAR-56, EAR-58 | done |
| EAR-60 | Add the account pages: today's episode, topics, rules, feed link, delete account | EAR-54, EAR-57 | done |
| EAR-60b | Delete an account: every listener row, its audio, and retired spend (split from EAR-60) | EAR-60, EAR-59 | done |
| EAR-61 | Rebuild the public site: product page, new sample episode, and a separate 'how it's built' page | EAR-43, EAR-55, EAR-57 | done |
| EAR-61b | Public site: accurate trust and sources wording (grounding of story segments only; the local segment's live data) (split from EAR-61) | EAR-61 | done |
| EAR-62 | Draft the privacy policy and terms, and say in every episode that it is AI-generated | EAR-43, EAR-62a | done |
| EAR-65 | Clean up old audio on the box and in S3 | | done |
| EAR-66 | Add an admin view of listeners: status, cost, ratings and last episode | EAR-54 | done |
| EAR-57b | Fix the admin pages' accessibility: chart contrast, chart names, the empty table header (from EAR-57's review) | EAR-57 | done |
| EAR-59b | Account for the spend of the stage in flight when a first-episode job fails unexpectedly (from EAR-59's review) | EAR-59 | done |
| EAR-68 | Give the DC traffic and weather segment only to the primary listener and listeners who picked it | | done |

## Phase C: after the web launch work

Start Phase C only when every Phase B task is `done` or `blocked`.

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B32a | Deliver by time zone, part 1: each listener's time zone (schema, onboarding, account) | EAR-56 | done |
| EAR-B32b | Deliver by time zone, part 2: the hourly tick, local episode dates and the per-listener check | EAR-B32a | done |
| EAR-B26a | JSON API part 1: Sign in with Apple, magic link, bearer sessions, me, account deletion, OpenAPI schema | EAR-54, EAR-60, EAR-60b | done |
| EAR-B26b | JSON API part 2: topics, rules, episodes, ratings, feed link (episode detail and rating move into services) | EAR-B26a | done |
| EAR-B26c | JSON API part 3: onboarding over the API (interpretation and completion move into onboarding.py) | EAR-B26b | done |
| EAR-B27a | iOS app part 1: XcodeGen project, API client, sign-in (Apple and emailed link), settings, scripts/ios-test.sh | EAR-B26c | done |
| EAR-B27b | iOS app part 2: onboarding, topics, rules, episode list | EAR-B27a | done |
| EAR-B28a | In-app player part 1: app_listen_events table, ingestion service and POST /api/v1/listen-events | EAR-B27b | done |
| EAR-B28b | In-app player part 2: the iOS player, chapters, background and lock-screen controls, downloads, event queue, thumbs | EAR-B28a | done |
| EAR-B29 | Learn from the app's listening events in the profile update and the bandit | EAR-B28a | done |
| EAR-B29b | Seed-versus-learned chart counts every signal, primary listener only (from EAR-B29's review) | EAR-B29 | done |
| EAR-B30a | Sources and why, part 1: record the score terms, the why service, the API field and the web episode page | EAR-B26b, EAR-39 | done |
| EAR-B30b | Sources and why, part 2: the iOS view | EAR-B30a, EAR-B28b | done |
| EAR-B30c | Web why block: "Backed by 1 source" and no sources line at 0, as the spec says (from EAR-B30b's review) | EAR-B30a | done |
| EAR-B26d | Answer 401 for a missing or bad bearer token on /api/v1 (EI-4 as amended 2026-12-06) | EAR-B26c | done |
| EAR-B29c | Bring DESIGN §9 and G2 in line with app listening signals | EAR-B29 | done |
| EAR-B34 | Robustness follow-ups: concurrent first Apple sign-in, Apple key-fetch logging, the job timeout branch | EAR-B26c, EAR-59b | done |
| EAR-B35 | Publishing chart: amber for "late", an outline instead of fading on hover | EAR-57b | done |

## Phase D: seventh run

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B33 | Tell the judge that code speaks the section labels | | done |
| EAR-64 | Staging: deploy to a staging stack, run a fake-provider morning, promote only if it publishes (this repo's part; the infra patch is Peter's) | | done |
| EAR-53p | EAR-53 prep (doc-only): the SES setup checklist for earbrief.peterho.dev | | done |
| EAR-67p | EAR-67 prep (doc-only): the launch-day checklist | EAR-53p | done |
| EAR-47 | Measure real limits (only with a snapshot in var/snapshots/): none on 2026-12-09, left as it is | | moved to Phase E |

## Phase E: ninth run

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B36 | Lint every scripts/*.sh with shellcheck in CI | | done |
| EAR-44 | Tune the clustering threshold on a labelled sample from the snapshot | | done |
| EAR-44a | (part of EAR-44) eval tooling, sample, worksheet; brief `work/tasks/EAR-44a.md` | | done |
| EAR-44b | (part of EAR-44) labels, metrics, threshold, re-clustering check; brief `work/tasks/EAR-44b.md` | EAR-44a | done |
| EAR-47 | Measure the real cost and run time of one more listener, from the snapshot's pipeline_runs | | blocked (measurements committed; no second listener in the data) |

## Phase F: tenth run

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-44f | Threshold 0.86 per Peter's answer: default, eval choice and Decision, recluster.md, DESIGN.md, after-merge | | done |
| EAR-47c | Set GLOBAL_DAILY_SPEND_CENTS=300 in the box compose file (EAR-47 stays blocked) | | done |

## Phase G: eleventh run

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-47d | Give the `jobs` service the global spend cap (move it into `*settings`; EAR-47 stays blocked) | | done |

## Phase H: twelfth run

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B37 | Move every GitHub Action off Node 20 | | done |

## Phase I: thirteenth run, safe mornings and the first page

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B38 | One listener's crash never costs another their episode |  | done |
| EAR-B39 | Share the spend cap fairly | EAR-B38 | done |
| EAR-B40 | Prune the voice cache, and clear it on account deletion |  | done |
| EAR-B41 | New look: tokens, type and shared parts |  | done |
| EAR-B42 | Give each story a section |  | done |
| EAR-B43 | Rebuild the home page | EAR-B41, EAR-B42 | done |

## Phase J: fourteenth run, the rest of the web and the plan for shared stories

Ready to start (Peter, 2026-12-25).

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B54 | Never show a private headline for a segment with no item |  | done |
| EAR-B44 | Sign-up in two steps |  | done |
| EAR-B45a | Let signed-in forms work in a real browser (split from B45; also broken on `main`) |  | done |
| EAR-B45 | Rebuild Today | EAR-B44 | done |
| EAR-B46 | Build Your mix | EAR-B45 | done |
| EAR-B47 | Move the remaining pages to the new look | EAR-B46 | done |
| EAR-B48 | Plan shared stories (document only) |  | done |

## Phase K: fifteenth run, topic changes, honest times and the podcast import

Planned 2026-12-28. Nothing here is built until Peter starts the run.

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B55 | Make topic changes count |  | done |
| EAR-B56 | Say honestly when the episode arrives |  | done |
| EAR-B57 | Close two gaps in the podcast import | EAR-B55 | done |

## Phase L: sixteenth run, the iPhone app

Was Phase K, run 15, until 2026-12-28; `docs/design/redesign/loop-plan.md` still uses the old names.

Approved by Peter on 2026-12-28; run 16 is this phase only.

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B49 | iPhone: theme, three tabs and a player that keeps playing |  | done |
| EAR-B50 | iPhone: Today and Earlier | EAR-B49 | done |
| EAR-B50b | iPhone: keep unsent listening when the phone is locked, and a way out when the login cannot be read (split from B50) | EAR-B50 | blocked |
| EAR-B51 | iPhone: Now playing, and sources and why | EAR-B49 | done |
| EAR-B52 | iPhone: Your mix and Settings | EAR-B49 | done |
| EAR-B53 | iPhone: sign-in and sign-up | EAR-B52 | todo |

## Notes

- **EAR-B26 is split in three (2026-12-05)** into B26a, b and c (decision 0016, spec `docs/specs/api.md`). All three commit as `EAR-B26: ... (part N of 3)`, and the story goes In Review after part 3. B26's listening-events endpoint moves to EAR-B28, which creates the table.
- **EAR-B27 is split in two (2026-12-05)** into B27a (project, API client, sign-in, settings, ios-test.sh) and B27b (onboarding, topics, rules, episode list). Decision 0017, spec `docs/specs/ios-app.md`. Both commit as `EAR-B27: ... (part N of 2)`; the story goes In Review after part 2.
- **EAR-B28 is split in two (2026-12-05)** into B28a (server: table, service, route) and B28b (the iOS player). Decision 0018, spec `docs/specs/listen-events.md`. Both commit as `EAR-B28: ... (part N of 2)`; the story goes In Review after part 2.

- **EAR-B30 is split in two (2026-12-05)** into B30a (server, API, web) and B30b (iOS). Decision 0020, spec `docs/specs/segment-why.md`. B30b waits on B28b, which is blocked, because the app shows segments only in the player.

- **Not in this run.** Peter's stories (EAR-17, 49, 52, 53, 63, 64, 67, B31) and stories that need
  weeks of production data (EAR-47, B2, B13). Where the board makes an agent story wait on one of
  them, this plan does not: EAR-51 builds on EAR-48's table before Peter decides (EAR-49), and EAR-56
  builds with conservative, configurable defaults instead of EAR-47's measurements
  (`MAX_ACTIVE_LISTENERS` 10, `LISTENER_CONCURRENCY` 2, unless EAR-46 decides otherwise). Put the
  measurement that should replace each default in `after-merge.md` under "Later".
- **After-merge checks.** Done-when items that need production, a real device, real email or a
  real Monday (EAR-37's Apple Podcasts check, EAR-38's first Monday, EAR-40's SSM key, EAR-61's new
  sample recording) go in `docs/checklists/after-merge.md`; the task is done when everything the
  suite can prove passes.
- **EAR-43** reads Peter's listening notes from his branch: `git show
  ear-17-three-morning-listen:docs/v0-notes.md` (the worktrees share the repository). Mornings 2
  and 3 may land there during the run; read it when the task starts. It changes prompts, so it
  re-records replies (`scripts/record-replies.sh`). EAR-62's AI disclosure does the same.
- **EAR-44** needs a production snapshot. If `var/snapshots/` in this worktree has none, block it
  with a "Needs Peter" entry asking for one; do not try to reach production.
- **EAR-46** is yours to write, from the decisions above and the stories' notes. Flag anything
  beyond them under "Needs Peter" and take the conservative choice meanwhile. One constraint to
  design around: the containers get no AWS credentials (`CLAUDE.md`), so email goes out through SES
  SMTP credentials from SSM and the standard library's `smtplib`, behind a mailer interface with a
  fake for tests. No new dependency.
- **EAR-48** is research: fetch each source's terms with WebFetch and quote under 15 words. It is
  not legal advice and says so; Peter decides in EAR-49.
- **EAR-51** verifies new feeds from this machine and proposes trust scores; flag every proposed
  score in the commit and under "Needs Peter" for EAR-52.
- **EAR-61** builds the page around a sample slot; recording a new sample episode is Peter's step
  in `after-merge.md` (it needs a real morning run).
- **Phase C, iOS.** EAR-B27 creates `ios/` in this repo with XcodeGen and `scripts/ios-test.sh`
  (simulator build and unit tests). If Xcode or XcodeGen is missing, block the iOS tasks. Signing,
  TestFlight and anything needing Peter's Apple account go in `after-merge.md`.
- **Order inside a phase.** Table order, within dependencies. Specs before briefs. One task at a
  time.
