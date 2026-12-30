# After merge: what only Peter can check or do

The loop builds and tests everything it can locally. These are the steps that need production, a
real device, real email, a real morning, or an AWS change. The orchestrator adds to this file as
stories finish; work through it after merging, in story order.

Format: `- [ ] EAR-NN: what to do or check, and what "good" looks like`.

## Before or at merge

- [ ] EAR-38: confirm the proposed trust score (0.80, outlet class default) for the new sports outlet(s) in `config/sources.yaml`.
- [x] EAR-51: the trust scores of the sources EAR-51 added (NASA and FDA press releases, primary 0.90, marked `# proposed, EAR-52` in `config/sources.yaml`) were approved by Peter on 2026-12-02. Nothing to do before merging.
- [ ] Migration 0023 (`listeners.started_at`): when it first deploys, existing listeners, the primary included, get `started_at` = the deploy time. Merge any piece that contains 0023 outside 05:00–07:00 ET, and ideally before that day's morning run. Otherwise that day's missed-episode check skips the primary as a listener who joined after the run. Publishing is unaffected, and from the next day the check is normal. (Found in EAR-B32's CI fix round.)

- [ ] EAR-B37: before merging PR #3, `gh pr checks 3` is green on its last commit (CI, ci-gate, image), and none of the three runs shows a "Node.js 20 is deprecated" annotation. The image build on 963101e was already clean; CI was still running when the twelfth run ended.

- [ ] EAR-B44 and EAR-B46 go out in the same merge: between them the website has no podcast-list (OPML) import (decision 0031).

## After deploy

- [ ] EAR-B45a: signed in, in a real browser, save something on your topics page. Good: it says saved. Before this fix it was a 403 page.
- [ ] EAR-B47: sign out, ask for a sign-in link with your real address, and open it on your phone. Good: the new sign-in, "Check your email" and confirm pages, then Today. Then open the feedback link in the newest episode's notes in your podcast app. Good: the page opens without signing in and shows that episode's stories.
- [ ] EAR-B55: on a test account that has had a few episodes (not yours: the primary is left alone on purpose), turn one topic off and another on, on Your mix. Listen for the next two or three mornings. Good: more of the added topic, less of the removed one, and the rest still sounds like them. If the change is too weak or too strong, say so: the step sizes in decision 0035 were reasoned, not measured on real episodes.
- [ ] EAR-B56: open Your mix and sign-up step 1 on the live site. Good: "We start making your episode at 5am New York time every day." and no "6am".
- [ ] EAR-B46: export your podcast list from an app on a real phone and import it on Your mix. Good: "Imported. Your next episode takes them into account."
- [ ] EAR-B45: open Today on a real iPhone in Safari. Play an episode, jump to a story, change the speed, and press "More like this" and "Less like this". Good: the audio keeps playing and the pressed choice is still marked after a reload.

- [ ] EAR-B38: merge after 07:00 ET. The next morning's `earbrief-run` log looks as it does today and ends `status=published`. If a listener's build ever crashes, the log has one line with their id and the exception's type, the others still publish, and the last line is `status=failed stage=error`.

- [ ] EAR-B37: watch the first `image.yml` run on main after this merge (`gh run list --workflow image.yml --branch main -L 1`, then `gh run view <id>`). Good: the deploy job signs in to AWS (`configure-aws-credentials@v6`), logs in to ECR (`amazon-ecr-login@v2`), pushes the `<sha>` and `latest` tags (`build-push-action@v7`, `setup-buildx-action@v4`) and runs the `earbrief-deploy` SSM document; https://earbrief.peterho.dev serves; and the run's annotations show no "Node.js 20" deprecation warning. The first build may be slow (cold Docker cache). If the AWS sign-in step fails, put that one line back to `@v4` and re-run; the PR could not test this path because the deploy job runs only on push to main (decision 0026).

- [ ] EAR-40: add `/earbrief/MEDIA_SIGNING_KEY` and redeploy (`docs/checklists/apps-infra/EAR-40.md`). Then: the feed's enclosure URLs end in `?s=…`; the newest episode still plays in Apple Podcasts and on `/listen`; `curl -s -o /dev/null -w '%{http_code}\n' https://earbrief.peterho.dev/audio/<id>.mp3` prints 404, and the same with the feed's `?s=…` appended prints 200.

- [ ] EAR-37: the next episode's notes in Apple Podcasts start with "Rate this episode" and "Play in the browser"; tapping the first opens that episode's feedback page.
- [ ] EAR-43: the first morning after deploy, listen: the open says the date and the sections coming and hands off ("We start in ..."); every story starts "In <section>:"; the lead is a multi-source story and says why it matters. If the open sounds templated ("Good morning. It's ..., and this is your briefing."), the model's open failed the check: `docker compose logs` on the run shows the reason.
- [ ] EAR-62a: `docker logs --since 1h earbrief-api` (on the box) shows access lines starting `- - "GET ...`, with `t=REDACTED` on feed requests and `s=REDACTED` on audio, and no client IP or token anywhere.
- [x] EAR-62: `LEGAL_CONTACT_EMAIL` is set for `web` in `box/docker-compose.box.yml` (EAR-63); it shows on /privacy and /terms after the next deploy.
- [ ] EAR-62: confirm what backup retention RDS (`shared-postgres`) and the weekly `pg_dump` copies in `s3://apps-backups-426433020884/weekly/` actually have. The privacy page states no period until you do; then add it to the page and to `docs/specs/legal-pages.md` (or ask the loop to).
- [x] EAR-62: Caddy log change applied and checked on the box, 2026-12-22 (`docs/checklists/apps-infra/EAR-62.md`).
- [ ] EAR-62: after deploy, https://earbrief.peterho.dev/privacy and /terms load with no draft notice, every page's footer links them, and the next morning's episode opens with "This briefing is written and read by AI."
- [ ] EAR-65: if you agree, apply `docs/checklists/apps-infra/EAR-65.md` (an S3 rule that expires `episodes/` after 90 days; it reverses the "archive is the point" comment in `earbrief.tf`). The morning after deploy, the worker log has the audio cleanup summary line, and after a week `du -sh /opt/earbrief/audio/segments` has stopped growing.

- [ ] EAR-45: read the DESIGN.md v0.3 diff (your document; the loop edits it only in EAR-45 and EAR-46). Note G2: the 70% target now applies to the thumbs-up share of rated segments (the old measure could not be counted); confirm or change the target. After deploy, the demo page at https://earbrief.peterho.dev shows step 8 as thumbs and episode-level fetches.

- [ ] EAR-46: read DESIGN.md §18 (the public product, v0.4) and the §2 non-goals: it is your document and the design EAR-54 to EAR-66 and Phase C build against.

- [ ] EAR-51: the morning after deploy, the worker log shows the topics sync (`topics:` line) and `select key, enabled from topics order by position` on the box lists the catalog. Over the first week, watch normalize cost per run (the new sources add items) and listen for drift in your own episode; disable any new source in `sources.yaml` that adds noise.

- [ ] EAR-54: with EAR-53 (SES), put `/earbrief/SMTP_USERNAME` and `/earbrief/SMTP_PASSWORD` in SSM and set `SMTP_HOST` (the SES SMTP endpoint) and `MAIL_FROM` (a verified identity) in `box/docker-compose.box.yml`, then redeploy. Until then `/signin` says sign-in is not open and nothing else changes. Sign-in also needs `LISTEN_SALT` and `PUBLIC_BASE_URL`, both already set.
- [ ] EAR-54: on the box, `docker compose run --rm worker python -m earbrief.admin add-user --admin --listener primary` and type your email, so your primary listener becomes a user.
- [ ] EAR-54 (at EAR-67): request a link at https://earbrief.peterho.dev/signin. It arrives within a minute, opening it shows a button (your mail scanner has not spent it), the button signs you in to /account, the cookie survives a browser restart, and Sign out ends it.

- [ ] EAR-55 (at EAR-67, with mail on): join https://earbrief.peterho.dev/waitlist from a phone with a second address, invite it from /admin ("invite next 1"), and check that the invite mail arrives, its link activates the account (a new `listener-<id>` with no episodes until onboarding), and the slots line on /admin counts it.

- [ ] EAR-56: the first morning after deploy (with two or more listeners), `journalctl -u earbrief-run` shows the primary's lines first and then the other listeners' interleaved, every listener ends published, and `docker stats`/the cgroup's `memory.peak` for the run stayed under the worker's 384m `mem_limit` while two ffmpeg encodes ran at once. `/admin/metrics` has one run row per listener.

- [ ] EAR-57: on production, open `/`, `/feedback?t=…` and `/listen/<name>?t=…` from a phone in light and in dark mode. Nothing scrolls sideways, buttons are easy to tap, and the player still plays and its thumbs still work.
- [ ] EAR-58: on a real phone, invite a test address, sign in and walk onboarding end to end (topics and your own words, then your podcast app). Check the page reads well and nothing scrolls sideways.
- [ ] EAR-58: on the subscribe page, tap the Apple Podcasts, Overcast and Pocket Casts buttons on a device with each app. Each should open a subscribe prompt for the private feed; if one does not, note which and the link format changes in a follow-up.
- [ ] EAR-58: the morning after, confirm the new listener's first episode arrives in their feed.
- [ ] EAR-B44: on a real phone, sign up with a test invite and add the podcast in Apple Podcasts, Overcast and Pocket Casts from step 2.
- [ ] EAR-59: apply `docs/checklists/apps-infra/EAR-59.md` (the first-episode timer), then set `FIRST_EPISODE_JOBS: "1"` on `web` in `box/docker-compose.box.yml` and deploy. Until then onboarding queues nothing. The `jobs` service already has the 300-cent global cap (EAR-47d, shared `*settings`), so first-episode jobs respect it.
- [ ] EAR-59: onboard a test invite; the subscribe page moves from queued to "in your podcast app" and the episode appears in a real podcast app within about five minutes.
- [ ] EAR-59: the next morning, `journalctl -u earbrief-job@run` shows no build-lock wait or alert, and `morning_runs` has that date's `finished_at`.
- [ ] EAR-60: sign in on a phone and use each account page: play and rate today's episode on `/account`, change topics, add a rule in your own words and switch one off, get a new feed link and update the podcast app with it (the old link keeps working for 7 days).

- [ ] EAR-B32: apply `docs/checklists/apps-infra/EAR-B32.md` (the two hourly timers at any time; then setting `DELIVERY_BY_TIME_ZONE=1`, removing the 05:00 and 06:00 ET timers and moving the `earbrief-run-silent` alarm to `Job=tick` together, on one day, outside 04:45–07:00 ET). The first morning with the flag on, the primary is on time on `/admin/metrics`, no ntfy alert arrives, and `journalctl -u earbrief-job@tick` shows ticks that build nobody in other hours. A day later `earbrief-run-silent` is OK. DESIGN §18.1 and §18.8 still describe one 05:00 ET run (Needs Peter).

- [ ] EAR-57b: run axe-core (wcag2a, wcag2aa) on `/admin` and `/admin/metrics` in light and dark mode. Expect no `svg-img-alt`, no `empty-table-header` and no chart-fill contrast finding. Tests hold all three (`tests/test_web_layout.py`); the loop did not re-run axe in a browser this time.

- [ ] EAR-B26 (JSON API): `APPLE_BUNDLE_ID` stays unset in `box/docker-compose.box.yml` until the
      iOS app has a bundle id and the Sign in with Apple capability (Peter's Apple account). Then
      set it there to the app's bundle id; Apple sign-in over the API is off until then.
- [ ] EAR-B26: to open emailed sign-in links in the app, the app needs the Associated Domains
      entitlement (`applinks:earbrief.peterho.dev`) and the site needs
      `/.well-known/apple-app-site-association`. Both need the Team ID; groom a story when the app
      is signed. Until then the app takes a pasted link.
- [ ] EAR-B26: after deploy, `curl -s https://earbrief.peterho.dev/api/v1/openapi.json | head` shows
      the schema, and `curl -si https://earbrief.peterho.dev/api/v1/me` answers 404 with body
      `{"error": "not_found"}` (EI-4). A body of `{"detail": "Not Found"}` instead means sign-in is
      off, so the whole API is off.
- [ ] EAR-B40: read the two new sentences about voice clips on `/privacy` (clips are deleted within
      8 days of their last use). They are legal text, so they are yours to approve.
- [ ] EAR-B40: the first morning after the deploy, find the audio cleanup line in the `earbrief-run`
      log. It should count voice-cache files removed: that run clears every clip unused for 7 days,
      so expect a large number once and small ones after. Check the episode still published on time.

## Later (needs days of data)

- [ ] EAR-55: set `MAX_ACTIVE_LISTENERS` in `box/docker-compose.box.yml` from EAR-47's measured cost per listener (default 10 until then).

- [ ] EAR-38: on the first Monday after deploy, `python -m earbrief.admin why --date <that Monday> --grep <an NFL team>` shows at least one eligible NFL game story (outcome not `single_source`).
- [ ] EAR-56 / EAR-47c / EAR-47d: `GLOBAL_DAILY_SPEND_CENTS` is 300 in the shared `*settings` block of `box/docker-compose.box.yml` (Peter, 2026-12-10), so every service that builds an episode (`worker`, `tick`, `jobs`) has it; nothing to set. After merge 5, check the first morning's run log shows no global-cap warning and no skipped listener.
- [ ] EAR-56: raise `LISTENER_CONCURRENCY` above 2 only if a morning with `MAX_ACTIVE_LISTENERS` listeners at 2 ends after about 05:50 ET and memory and the TTS rate limits leave room.
- [ ] **EAR-60b:** apply `docs/checklists/apps-infra/EAR-60b.md` (`--delete` on the audio sync). Then sign up a test account, let it get an episode, delete it at `/account/delete`, and check that its files leave `/opt/earbrief/audio` (within a minute with the jobs timer, else after the next morning run) and S3 (within the next hourly sync), and that the day's spend on `/admin` did not drop.
- [ ] **EAR-61:** record a new sample episode from a real morning run after EAR-43, picked by hand (varied topics, no listicles, no two stories from one source). It must come from a non-primary listener's episode, because the primary's can include `primary_only` sources. Install it with `python -m earbrief.web.sample`, then add `section` and `short_title` to each story by hand (see README). Then run Lighthouse (mobile) on https://earbrief.peterho.dev/ and `/how-it-works`: performance and accessibility should be 90 or more. Paste the site link into a messaging app and check the preview shows the title, description and image.

## EAR-66: admin listeners view
- [ ] Open `/admin/listeners` in production and check the primary listener's 30-day cost against `/admin/metrics`, and that the totals include deleted accounts.

## EAR-B27: the iOS app
- [ ] EAR-B27 (iOS app): confirm or change the bundle id `dev.peterho.earbrief` in
      `ios/project.yml`. Then set `DEVELOPMENT_TEAM`, add the Sign in with Apple capability for the
      App ID in the developer portal, and set `APPLE_BUNDLE_ID` on the box to the same bundle id
      (see the EAR-B26 item).
- [ ] EAR-B27: run the app on your phone from Xcode. Check Sign in with Apple, both with an invited
      email and with a private relay address (expect "no invite", then sign in by link and use
      "Link Sign in with Apple"), and the emailed link pasted in.
- [ ] EAR-B27: TestFlight. Archive, upload, and install on your phone.
- [ ] EAR-B27 (after part 2): on the device, check the Apple Podcasts, Overcast and Pocket Casts subscribe links
      on the subscribe step.
- [ ] EAR-B29: after a few days of listening in the app, `/admin/metrics` "App listening" shows your
      completion and skip rates by position, and the morning `profile update` log shows `from_app` > 0.
- [ ] EAR-B30: the day after deploy, open that morning's episode on `/account`. Each story's "Sources and why"
      lists real outlets with working links and reasons that make sense.
- [ ] EAR-B28 (after part 2): on the phone, play an episode. Check:
      - the chapters, and skipping between them;
      - audio keeps playing with the screen locked, and the lock-screen controls work;
      - a phone call pauses playback and it resumes afterwards;
      - unplugging headphones pauses playback;
      - a downloaded episode plays in airplane mode;
      - after the screen has been locked for a while, the scrubber still moves and events still arrive;
      - when a call ends after headphones were unplugged, playback stays paused.
      Then check that `app_listen_events` gets rows for that listener once the phone is back online.
      CarPlay needs an Apple entitlement before it shows a CarPlay app; the lock-screen controls
      work in the car already.
- [ ] EAR-B26d: on a signed build, sign in on two devices, delete nothing, then sign out on one. Wait until that app's session is ended or expired, then open the app and pull to refresh. It should return to the sign-in screen, not show an error.
- [ ] EAR-B30b: on a signed build, open a played episode in the app. Check:
      - the info button on a story chapter opens the "Sources and why" sheet;
      - an outlet link opens in Safari;
      - VoiceOver reads "Sources and why: <title>" on the button;
      - playback carries on while the sheet is open.
- [ ] EAR-B35: run axe on `/admin/metrics` in light and dark mode, as in
      `docs/screens/EAR-57/README.md`, and check:
      - it reports no colour-contrast findings;
      - "late" cells look amber, clearly apart from "missed" red;
      - hovering a bar outlines it and does not fade it.
- [ ] EAR-64: apply `docs/checklists/apps-infra/EAR-64.md` in its order: the deploy document
      timeout, then the script that creates the staging database and turns the check on. Then check:
      - the next deploy's log shows the staging morning publishing and the probe passing before step 1;
      - no staging containers or volume are left on the box;
      - one deliberate failure (the login set NOLOGIN) fails the deploy at `reset`, sends an ntfy push and leaves production on the previous image.
- [ ] EAR-44: once `DEFAULT_THRESHOLD = 0.86` deploys (merge 5), watch the first three mornings
      against the week before. Compare stories clustered, multi-source stories, eligible stories
      and segments per episode (`/admin/metrics`), and episode length. Check that no event airs
      on two consecutive mornings. If episodes run short, set `CLUSTER_THRESHOLD=0.82` in
      `box/docker-compose.box.yml` to restore the old behaviour (decision 0024).
- [ ] EAR-47: the story stays blocked until real listeners have had three mornings after launch.
      Then take a new snapshot (as for the ninth run) and the loop measures again; revisit the
      300-cent cap from those numbers.
- [ ] EAR-B41: open the home page, the player and `/account` on a phone and a laptop, in light and
      dark mode. The type should be Schibsted Grotesk (not the system font), and the browser's network
      list should show no request to any other site.
- [ ] EAR-B43: on a real phone, open the home page and tap a story in the running order. It should play
      from that story, and the dark row should follow the audio. Try the play button and the waitlist form.
- [ ] EAR-B43: run Lighthouse on https://earbrief.peterho.dev/ (mobile). Performance and
      accessibility should be 95 or more.
- [ ] EAR-B43: paste the home page's address into Messages or Slack. The preview should show the new
      yellow picture with the running order (old previews can be cached for days).
- [ ] EAR-B49: on a phone, play an episode, close Now playing, change tabs, then lock the phone. The audio
      should carry on each time, the mini player should show the story, and the lock-screen buttons should work.
      Then play one that is not downloaded, turn on airplane mode until it stops with an error, turn it off and press play: it
      should go on from the same place. Do it once more pressing play on the lock screen.
- [ ] EAR-B50: on a phone, download an episode, turn on airplane mode, quit the app and open it: Today should offer
      the downloaded episode and play it. Turn airplane mode off: Today should load by itself.
- [ ] EAR-B50: on a phone with VoiceOver on, open Today while an episode is being made or missed: headings are read as
  headings and a changed message is read out. Then turn on Reduce Motion: the mini player appears without sliding.
- [ ] EAR-B50: with a test account, finish sign-up and stay on Today while the first episode is made: it should
      appear without a pull.
- [ ] EAR-B51: on a phone, play an episode and use the lock screen's play, skip and next controls. Save the episode to the
      phone, turn on airplane mode, play it, then remove it. Drag across the scrubber: the time should follow your finger and the
      sound should jump once, when you let go.
- [ ] EAR-B51: with VoiceOver on, open Now playing: each story in the scrubber is read by its title, and after "More like
      this" you hear which story was saved.
- [ ] EAR-B52: on a phone, turn a topic off and on in Your mix, then open the web's Your mix: it should agree. Turn on airplane mode and
      tap a topic: it should go back and say the change wasn't saved. Import a real OPML file, and change the time zone and change it back.
- [ ] EAR-B52: with a test account, link Sign in with Apple from Settings, sign out, sign in again with Apple, then delete the account.
- [ ] EAR-B53: on a phone, sign in with Apple as an invited account, then with an Apple ID that has no invite: it should say "You need an invite". Then ask for a link by
      email, copy it from the message and paste it under "I have a link".
- [ ] EAR-B53: with new test accounts, finish both sign-up steps once for each of Apple Podcasts, Overcast and Pocket Casts: the button should open that app with the show
      ready to add. Once with "Another app": the link should paste into a podcast app and play. Once with "In this app": Today should show the episode being made.
- [ ] EAR-B53: with the phone in dark mode, sign in: the screens after sign-in should be dark.
