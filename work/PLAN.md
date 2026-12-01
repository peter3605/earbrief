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

**Done when:**

- Every task below is `done`, or `blocked` with its reason in `work/BLOCKED.md`.
- Every commit is on `loop/public`, pushed, with CI green on the draft PR.
- `docs/checklists/after-merge.md` lists everything only Peter can do or check, by story.
- Each finished story is In Review on Launch Control (or its update is in `work/BOARD.md`).

Status is one of `todo`, `in progress`, `done`, `blocked`.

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
| EAR-44 | Tune the clustering threshold on the first weeks of real data | | blocked |
| EAR-45 | Bring DESIGN.md and the demo page in line with what was built | | blocked |

## Phase B: the public web launch

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-46 | Write the public-product design: accounts, topic catalog, onboarding, limits and API | | blocked |
| EAR-48 | Compile each allowlisted source's terms of use for its feed | | blocked |
| EAR-50 | Keep forwarded newsletters out of other listeners' episodes | | done |
| EAR-50b | Take a non-owner's story recency and vector from the items they can see (split from EAR-50's review) | EAR-50 | done |
| EAR-51 | Build the topic catalog: topics each covered by at least two independent outlets | EAR-48 | blocked |
| EAR-54 | Add accounts with email magic-link sign-in and a session cookie | EAR-46 | blocked |
| EAR-55 | Add the waitlist and invites, capped by active listeners | EAR-54 | blocked |
| EAR-56 | Add a global daily spend cap and fit every listener's episode before 06:00 | EAR-46 | blocked |
| EAR-57 | Build the web app's shared layout and design system | EAR-46 | blocked |
| EAR-58 | Build onboarding: pick topics, refine in your own words, subscribe | EAR-51, EAR-54, EAR-57 | blocked |
| EAR-59 | Make a new listener's first episode right after onboarding | EAR-56, EAR-58 | blocked |
| EAR-60 | Add the account pages: today's episode, topics, rules, feed link, delete account | EAR-54, EAR-57 | blocked |
| EAR-61 | Rebuild the public site: product page, new sample episode, and a separate 'how it's built' page | EAR-43, EAR-55, EAR-57 | blocked |
| EAR-62 | Draft the privacy policy and terms, and say in every episode that it is AI-generated | EAR-43 | blocked |
| EAR-65 | Clean up old audio on the box and in S3 | | done |
| EAR-66 | Add an admin view of listeners: status, cost, ratings and last episode | EAR-54 | blocked |

## Phase C: after the web launch work

Start Phase C only when every Phase B task is `done` or `blocked`.

| ID | Task | Depends on | Status |
|---|---|---|---|
| EAR-B32 | Deliver each listener's episode by 06:00 in their own time zone | EAR-56 | blocked |
| EAR-B26 | Add the JSON API the iOS app uses, with Sign in with Apple | EAR-54, EAR-60 | blocked |
| EAR-B27 | Scaffold the SwiftUI app: sign-in, onboarding and topics | EAR-B26 | blocked |
| EAR-B28 | Build the in-app player with per-segment listening events and inline thumbs | EAR-B27 | blocked |
| EAR-B29 | Learn from the app's listening events in the profile update and the bandit | EAR-B28 | blocked |
| EAR-B30 | Show each segment's sources and why it was picked, in the app | EAR-B26, EAR-39 | blocked |

## Notes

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
