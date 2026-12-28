# Stories in this run

A snapshot of each story on Launch Control, taken 2026-11-30 when the plan was made. Read the live
page too when you start a story: if Peter has edited it since, the board wins. Seq is the board's
order; `work/PLAN.md` is the order this run uses.

## EAR-37: Link the feedback page and web player from every episode's show notes

Board: https://www.notion.so/429074d920fe81959afad4be11f75a43 · Estimate XS · Seq 57

**Done when:** Every <item> in /feed.xml starts its description with a 'Rate this episode' link to /feedback?e=<id>&t=<token> and a 'Play in the browser' link to /listen/<id>?t=<token>, built with the token the feed was requested with; tests/test_web.py covers the primary and a second listener (each feed links only with its own token); after deploy, the next episode's notes in Apple Podcasts show both links and the first one opens the feedback page.

**Notes and traps:** Design section 8 and the README both say this link belongs in the notes, but _description in web/app.py never added it. Since EAR-25 thumbs are the only per-segment signal, and the 29 Nov snapshot had zero thumbs - so this unblocks the whole learning loop (profile, bandit, B13). The feed is built per request, so every past episode gets the links with no rerun. Use the token from the request, not FEED_TOKEN, so a rotated token in its grace period and a second listener's feed both link correctly. Build the URLs with escape(url, quote=True) like the existing source links.

## EAR-39: Record why each candidate story was left out of an episode

Board: https://www.notion.so/429074d920fe818b93e5d533ca494a31 · Estimate S · Seq 59

**Done when:** Each run writes, per listener, one row per story in the day's window with its score and outcome: picked, exploration, or the exclusion reason (single_source, recently_aired, claim_type, preference_exclude, source_cap, analysis_cap, topic_floor, not_selected); python -m earbrief.admin why --date <d> [--listener NAME] [--grep TEXT] prints them best score first; tests cover each reason; re-running a day writes the same rows (idempotent).

**Notes and traps:** Diagnosing the missing NFL on 11-30 meant reading code, because exclusion reasons are recomputed, not stored (v0-notes). eligibility.eligible and rank.select already know each reason - return them rather than re-deriving. Keep it to the day's window (hundreds of stories), not every story. The iOS app's 'why this story' view (EAR-B30) reads the same rows. Needs a migration.

## EAR-38: Let NFL, NBA and NHL stories pass the single-source rule with a second independent outlet

Board: https://www.notion.so/429074d920fe81b8a346f7fa033958e1 · Estimate S · Seq 58

**Done when:** config/sources.yaml has at least one more independent US major-league sports outlet (class outlet, feed resolves with entries from the last 48h, verified like EAR-08) that covers NFL game results; python -m earbrief.sources sync adds it; a cluster + eligibility test with ESPN NFL and the new outlet covering one game gives independent_source_count = 2 and eligible; on the first Monday after deploy the episode's candidate pool (EAR-39's log) has at least one eligible NFL game story.

**Notes and traps:** From EAR-17 day 1 (docs/v0-notes.md): ESPN NFL at 0.80 is the only NFL outlet, so a game story only ESPN carries can never run; only the Ravens' primary feed passes alone. Same gap for the Capitals and Wizards (see the comments in sources.yaml). Prefer a second outlet over raising ESPN to 0.85 - corroboration is the point of the rule. Already ruled out in sources.yaml: CBS Sports (mostly betting), WTOP team feeds (stale), NBC Sports Washington and Monumental (empty). Propose the trust score; Peter confirms it in the PR. If a prod snapshot is handy, confirm the 11-30 hypothesis first.

## EAR-40: Sign audio and chapter URLs so an episode cannot be fetched by guessing its id

Board: https://www.notion.so/429074d920fe8146b632d75c5368b110 · Estimate S · Seq 60

**Done when:** /audio/<id>.mp3 and /chapters/<id>.json answer 404 without a valid s= signature (HMAC of listener id and episode id under a new MEDIA_SIGNING_KEY) and serve exactly as before with one; feed enclosures, podcast:chapters, /listen and /feedback emit signed URLs; rotating the feed token does not change them; the demo sample under /static is unaffected; listen logging is unchanged; covered in tests/test_audio_range.py and tests/test_web.py.

**Notes and traps:** Design sections 8 and 12 call for this. Today both endpoints only check that the episode is published, and ids are sequential, so another listener's episodes (EAR-B11) - and with them their interests - are one guess away. Matters much more once the product is public. Trap: a changed enclosure URL can make some apps re-download an episode; the guid stays the same, so most treat it as the same item. Peter adds /earbrief/MEDIA_SIGNING_KEY to SSM as apps-admin.

## EAR-41: Push an alert when a source is auto-disabled

Board: https://www.notion.so/429074d920fe81cfb548c33f61765463 · Estimate XS · Seq 61

**Done when:** When ingest disables a source after 5 consecutive failures, one ntfy notification goes out naming the source and its last error; an ordinary failure sends nothing; a test with a recording alert sink covers both; the stand-in comment in ingest.py (around line 444) is gone.

**Notes and traps:** The comment says the log line is the notification 'until push alerting lands'. EAR-18 added ntfy alerts but this was never wired to them, so a dead feed silently thins every episode. A failed alert must not fail ingest: catch AlertError and log it.

## EAR-42: Score follow-ups to stories you rated up (follow_up_bonus)

Board: https://www.notion.so/429074d920fe81dba99cc673187fde29 · Estimate S · Seq 62

**Done when:** config/ranking.yaml has follow_up: 0.10; rank adds it to a story whose parent_story_id story aired as a segment the listener thumbed up (0 when the parent had no thumb or a thumbs-down); the no-profile renormalization includes the new term; tests/test_rank.py covers all three cases; DESIGN.md section 7 says what the term now means.

**Notes and traps:** Section 7's term was 'a parent story I completed before'. Completions are invisible in podcast apps (EAR-25), so thumbs stand in for now; the app's own player (EAR-B28) can add completions later. ranking.yaml currently says the term waits for listening data that will never come. Watch follow-up fatigue (design open question 5) - the 7-day re-air rule still applies.

## EAR-43: Rework the open, transitions and lead segment from the first listening notes

Board: https://www.notion.so/429074d920fe813ab5d7e9838fc9a001 · Estimate M · Seq 63

**Done when:** The open names the date and the sections coming, then hands off clearly to the first story; every story segment starts with its section label ('In sports:', 'In tech:') before the topic; the lead segment says why the story matters, not only what happened; prompts/voice.md and the script prompt require all three; script-regression replies are re-recorded locally and CI is green; a live python -m earbrief.script run shows all three in its text.

**Notes and traps:** Source: docs/v0-notes.md, EAR-17 morning 1 (11-30): unclear intro with no audible handoff, awkward transitions, an F1 lead with nothing to say. Fold in mornings 2 and 3 if EAR-17 has them by the time this starts. Section labels come from a fixed map of the story's topic, not the model's choice, and grounding must not reject them. The lead slot is rank's call: consider putting the highest-importance multi-source story first rather than the top score. The public sample episode (EAR-61) is re-recorded after this.

## EAR-44: Tune the clustering threshold on the first weeks of real data

Board: https://www.notion.so/429074d920fe819aa968fd8041117b0f · Estimate S · Seq 64

**Done when:** eval/ has a labelled sample of at least 150 production item pairs spread across cosine similarity 0.70-0.92 (same event or not), with precision and recall at each candidate threshold; DEFAULT_THRESHOLD in cluster.py is set to the chosen value, with the numbers in the README; re-clustering the sample days moves independent_source_count the way the labels predict.

**Notes and traps:** 0.82 is the design's guess (open question 2) and has never been tuned; 22-29 Nov gave 3,899 items in 1,657 stories. Under-merging splits one event into several single-source stories that the single-source rule then drops - part of why sports and niche topics struggle. Production access is view-only: work from a snapshot.

## EAR-45: Bring DESIGN.md and the demo page in line with what was built

Board: https://www.notion.so/429074d920fe814d958dc2ff4a2cffab · Estimate S · Seq 65

**Done when:** DESIGN.md sections 5 and 14 describe the shared AWS box, RDS, S3 and ntfy instead of Railway, Supabase and R2; sections 8-10 and 15 describe the thumbs-first loop and exit criteria that can actually be measured; answered open questions (1, 3) are marked; the demo page's step 8 ('Listening is the signal') describes thumbs and episode-level fetches; the status line reads v0.3 with the date.

**Notes and traps:** The README case study is already right; DESIGN.md and the public page still say range requests show what was played, which EAR-25 disproved, and the README points readers to DESIGN.md. The v1 exit criterion ('completion rate is measurable') cannot be met in podcast apps - rewrite it. The public page is rebuilt in EAR-61, but it is live and part of the portfolio now. EAR-46 adds the public-product section; keep this story to fixing what exists.

## EAR-46: Write the public-product design: accounts, topic catalog, onboarding, limits and API

Board: https://www.notion.so/429074d920fe8187b651fd6db71af5d6 · Estimate M · Seq 66

**Done when:** DESIGN.md has a new 'Public product' section covering: who it is for; free with a waitlist and a cap on active listeners; email magic-link sign-in (Sign in with Apple arrives with the app); the users-to-listeners data model; the topic catalog and the rule that a topic needs 2+ independent outlets; the onboarding steps; first episode right after sign-up; per-listener and global spend caps; fitting every listener before 06:00; account deletion; email-in scoping; what stays Peter-only. Section 2's non-goals (multi-tenant, login system, mobile app) are revised to match. Merged.

**Notes and traps:** Decisions (2026-11-30): public product; web first, iOS shortly after; mainly a portfolio piece - so free, waitlisted and capped rather than paid. Estimated marginal cost ~12-15 cents per listener per day, mostly TTS (EAR-47 measures it). Put account, topic, rating and onboarding logic in service modules rather than route handlers, so the iOS JSON API (EAR-B26) reuses them. Keep server-rendered Jinja + HTMX for the web; no SPA. Delivery stays 05:00 ET for everyone at launch (time zones are EAR-B32).

## EAR-48: Compile each allowlisted source's terms of use for its feed

Board: https://www.notion.so/429074d920fe8163933fdefb111553a8 · Estimate S · Seq 68

**Done when:** docs/source-terms.md has one row per source in config/sources.yaml: a link to its terms, what they say about feeds (personal use only / commercial use allowed / no terms found / public domain), a short quote (under 15 words), and a recommendation (keep, replace, or ask permission), with likely replacements named for anything marked replace.

**Notes and traps:** Summarizing for yourself is the easy case; summarizing for the public is a different use. NPR's and WNYC's terms have long limited their RSS to personal, noncommercial use, and WAMU is an NPR member station. US federal releases (BLS, SEC, Federal Reserve Board, NWS) are generally public domain. Company blogs and official league or club feeds vary. This is research, not legal advice - Peter decides in EAR-49.

## EAR-50: Keep forwarded newsletters out of other listeners' episodes

Board: https://www.notion.so/429074d920fe810cb35df0b7509c9db0 · Estimate S · Seq 70

**Done when:** An item that arrived by email-in is a candidate only for the listener whose address forwarded it; for every other listener, email items neither appear nor count toward independent_source_count or max_trust; a two-listener test shows the primary can air a newsletter-backed story and the second listener cannot see it.

**Notes and traps:** Today the email source feeds the shared story pool, so Peter's paid newsletters could air in someone else's episode - redistributing paid content. Stories are shared across listeners, so filtering at selection is not enough on its own: a story corroborated only by a newsletter must not count that newsletter for anyone else. Simplest: tag raw_items from email with listener_id and compute per-listener source counts in rank's candidate load.

## EAR-51: Build the topic catalog: topics each covered by at least two independent outlets

Board: https://www.notion.so/429074d920fe81b3860cdf30c3c54f06 · Estimate L · Seq 71

**Done when:** config/topics.yaml lists 15-25 topics (name, a one-line description used as the seed statement, and its sources), each covered by at least 2 independent enabled outlets whose feeds resolve with recent entries, or marked beta with one primary source; the sync command loads them; a test fails if a non-beta topic has fewer than 2 outlets; region-specific topics (DC local news, DC traffic and weather) are marked as such; new sources pass EAR-48's terms check.

**Notes and traps:** Today's 32 sources cover about 10 topics, tuned to Peter (Ravens, Orioles, WTOP/WAMU, DC traffic, AWS/GitHub/Cloudflare blogs). A user can only hear what the catalog covers, so this is what 'customize your topics' really means. CORRECTED 2026-12-01: a topic whose only outlets are below trust 0.85 can never pass the single-source rule (see EAR-38), but a single primary source at 0.85 or higher can carry a story with attribution (design section 3, rule 3); such topics are `beta` (DESIGN §18.4, EAR-46). Candidates must be publishers' own feeds, never aggregators. Propose trust scores for each new source; Peter approves them in EAR-52. Candidates: world, US politics, business and markets, tech, AI, science, health, climate, each major US league, soccer, F1, tennis, entertainment.

## EAR-54: Add accounts with email magic-link sign-in and a session cookie

Board: https://www.notion.so/429074d920fe81fa9920e8377d6a13cc · Estimate L · Seq 74

**Done when:** A migration adds users (email, status waitlisted/invited/active/deleted, listener_id, created_at); POST /signin emails a single-use link valid for 15 minutes; following it sets an HttpOnly, Secure, SameSite=Lax session cookie; /signout ends it; web pages read the user from the session, while the feed and audio keep their token and signature; sign-in is rate-limited per email and per IP; tests run against a fake mailer.

**Notes and traps:** Today every page is guarded by a token in the URL; with accounts only the feed keeps one (podcast apps need it). Store hashes of link tokens and sessions, never the raw values, and never log them. Peter's primary listener becomes a user too. Sign in with Apple joins with the iOS app (EAR-B26). Live sending needs SES (EAR-53), checked at launch (EAR-67).

## EAR-55: Add the waitlist and invites, capped by active listeners

Board: https://www.notion.so/429074d920fe81ad802ac1f6b22edac7 · Estimate M · Seq 75

**Done when:** Anyone can join the waitlist from the public site with an email and, optionally, the topics they want; /admin lists the waitlist and invites the next N, emailing each a sign-up link; invites stop once active listeners reach MAX_ACTIVE_LISTENERS; an invite unused for 14 days lapses and frees its slot; tests cover the cap and the lapse.

**Notes and traps:** Free and capped keeps cost bounded while it is a portfolio piece; EAR-47's numbers set the cap. The topics people ask for on the waitlist are demand data for the catalog - show them as counts on /admin. Basic abuse controls: rate limit by IP, reject disposable-email domains if it becomes a problem.

## EAR-56: Add a global daily spend cap and fit every listener's episode before 06:00

Board: https://www.notion.so/429074d920fe8161b6b6e5a42c33ec12 · Estimate M · Seq 76

**Done when:** GLOBAL_DAILY_SPEND_CENTS stops new listener episodes once reached, primary first, with one ntfy alert; listener episodes run with bounded concurrency (LISTENER_CONCURRENCY) after the shared stages; a fake-provider run with MAX_ACTIVE_LISTENERS listeners finishes inside the time EAR-47's numbers allow before 06:00; pipeline_runs still has one row per listener; memory stays within the box's budget while ffmpeg runs concurrently.

**Notes and traps:** Today listeners run one after another from 05:00 and the missed-publish alarm is at 06:00. Each listener already has its own spend cap; there is no cap across them. The box is a 2 GB t4g.small shared with other apps, and the provider's TTS rate limits may bind before CPU does - measure both.

## EAR-57: Build the web app's shared layout and design system

Board: https://www.notion.so/429074d920fe81679154cd59b2ec3225 · Estimate M · Seq 77

**Done when:** One base template and one stylesheet (served from /static) give every page the same header, type scale, colors in light and dark, form controls, buttons and status messages; the existing feedback, player, setup, admin and metrics pages use it with no inline <style>; every page reads well at 375 px wide and has no serious axe accessibility issues; screenshots of each page at desktop and phone width are in the PR.

**Notes and traps:** Today each template carries its own inline CSS, with default browser buttons and file inputs, and the setup page shows developer terms like 'Beta(3, 1)'. Keep server-rendered Jinja (+ HTMX where it helps); no SPA. Use the frontend-design skill for direction; the demo page's palette is a reasonable start. Plain-language copy for listeners; keep developer detail on admin pages only.

## EAR-58: Build onboarding: pick topics, refine in your own words, subscribe

Board: https://www.notion.so/429074d920fe81b58164d666836dd1d0 · Estimate L · Seq 78

**Done when:** After first sign-in a user (1) picks topics from the catalog, (2) optionally types what they want and don't want, (3) optionally uploads an OPML file, then (4) lands on a subscribe page with their private feed URL, a copy button and one-tap buttons for Apple Podcasts, Overcast and Pocket Casts; their profile and exploration priors are seeded from the chosen topics' descriptions plus their text; region-specific topics are opt-in; an end-to-end browser test (Playwright) covers the whole flow.

**Notes and traps:** /setup today sits behind the admin token, so only Peter can answer it. Reuse preferences.setup_text, the profile seed (EAR-29) and OPML import (EAR-B9) rather than writing new paths. Check each podcast app's subscribe link on a real device before relying on it. Copy should explain in one line that the feed URL is private.

## EAR-59: Make a new listener's first episode right after onboarding

Board: https://www.notion.so/429074d920fe81329ed6c28329f4f399 · Estimate M · Seq 79

**Done when:** Finishing onboarding queues a one-off episode for that listener built from the day's shared stories (no new ingest); a jobs table and a once-a-minute timer run queued jobs one at a time; the subscribe page shows progress and the episode is in the user's feed within about 5 minutes; one per account; spend caps apply; tests cover queueing, the one-per-account rule and a failed job.

**Notes and traps:** run_pipeline(shared=False) already runs one listener against existing stories. The worker is not long-running (systemd timers start it with docker compose run), so the web app cannot start it directly - hence the queue table and a timer. Before 05:00 the day's stories don't exist yet: use yesterday's. The new timer is an apps-infra change Peter applies as apps-admin.

## EAR-60: Add the account pages: today's episode, topics, rules, feed link, delete account

Board: https://www.notion.so/429074d920fe81038ac7e0358cba4120 · Estimate L · Seq 80

**Done when:** Signed-in pages show today's episode (the /listen player with thumbs); let the user add or remove topics, add rules in their own words and switch rules on or off; show and rotate their feed link; and delete their account, which removes their listener, episodes, ratings, preferences, profile and audio (box and S3) and signs them out; a test shows no rows remain for a deleted listener.

**Notes and traps:** The feedback and player pages move from token URLs to the session; keep the old token links working for a transition period so existing show-notes links (EAR-37) don't break. Account deletion is also an App Store requirement for the iOS app. The containers have no AWS credentials, so S3 deletion goes through the host's audio-sync timer (apps-infra change Peter applies).

## EAR-61: Rebuild the public site: product page, new sample episode, and a separate 'how it's built' page

Board: https://www.notion.so/429074d920fe819c90c7ed0563b57d15 · Estimate M · Seq 81

**Done when:** / pitches Earbrief to a listener: what it is, a sample player, and how it differs (allowlisted outlets only, every name and number checked against its source, links to the sources), with a waitlist form and a sign-in link; the architecture and pipeline write-up moves to /how-it-works, accurate and linked prominently; a new sample episode made after EAR-43 replaces the current one; Open Graph tags and an image so shared links preview well; Lighthouse 90+ for performance and accessibility on mobile; screenshots in the PR.

**Notes and traps:** Today's page is an engineering write-up with no call to action, its footer calls it a one-listener project, and the sample has 2 F1 stories of 6 including 'Five drivers most likely to win Qatar Grand Prix'. Interviewers still want the architecture - keep /how-it-works one click away. Pick the sample by hand: varied topics, no listicles, no two stories from one source. It stays checked in (sample.py) so no listener data reaches the public page. Lean the pitch on trust - the market is crowded with 'topics in, AI podcast out' apps.

## EAR-62: Draft the privacy policy and terms, and say in every episode that it is AI-generated

Board: https://www.notion.so/429074d920fe8147b286d82ce381f92b · Estimate S · Seq 82

**Done when:** /privacy and /terms exist, linked from every page footer and the sign-up form, covering what is stored (email, topics, typed preferences, ratings, keyed hashes of IP and user agent), which providers it goes to (OpenAI, AWS), how long it is kept and how to delete it; the episode open includes a short line saying it is an AI-generated briefing; Peter reviews the text in EAR-63.

**Notes and traps:** Drafts only - not legal advice. Keep them short and specific to what the code actually does; check each claim against the schema. The AI disclosure is honest and cheap, and listeners hearing a synthetic voice deserve to know.

## EAR-65: Clean up old audio on the box and in S3

Board: https://www.notion.so/429074d920fe814fa823e1b5e8d784a6 · Estimate XS · Seq 85

**Done when:** The daily run removes episode files beyond each listener's latest 50 (the feed limit) and segment audio older than 7 days from /opt/earbrief/audio; an S3 lifecycle rule expires the same in the bucket; a test covers which files are selected.

**Notes and traps:** About 6 MB per episode per listener and nothing prunes today; with many listeners the box's disk fills. The S3 rule is an apps-infra change Peter applies. Never delete a file a published episode within the feed limit still points to.

## EAR-66: Add an admin view of listeners: status, cost, ratings and last episode

Board: https://www.notion.so/429074d920fe81a6aae0e9d73e911e05 · Estimate S · Seq 86

**Done when:** /admin/listeners (admin only) lists every listener with status, sign-up date, topics, last published episode, cost over 7 and 30 days, rating rate and failed runs, sortable by cost; tests cover access control.

**Notes and traps:** Lets Peter spot one listener costing far more than the rest, or a listener whose episodes keep failing. Reads pipeline_runs and segment_ratings; no new tracking.

## EAR-B32: Deliver each listener's episode by 06:00 in their own time zone

Board: https://www.notion.so/429074d920fe8131a051fdf7aa3649c4 · Estimate M · Seq 94

**Done when:** Each listener has a time zone (asked at onboarding, defaulting from the browser); the scheduler runs listener episodes in time-zone batches so each is published by 06:00 local; the missed-publish check is per listener; episode_date is the listener's local date; tests cover a listener in Los Angeles and one in London.

**Notes and traps:** At launch everything runs at 05:00 ET, so anyone west gets the episode at 2am and anyone in Europe at 10-11am. Shared stories (ingest/normalize/cluster) may need to run more than once a day to stay fresh for later time zones - watch normalize cost.

## EAR-B26: Add the JSON API the iOS app uses, with Sign in with Apple

Board: https://www.notion.so/429074d920fe8195ac0fcbc1093f619d · Estimate L · Seq 88

**Done when:** /api/v1 has endpoints for session (Sign in with Apple identity token or magic link in, bearer token out), me, topics (list and set), rules (list, add, toggle), episodes (list; detail with segments, chapters, sources and signed audio URL), ratings, listening events, and account deletion; an OpenAPI schema is published; every endpoint calls the same service functions as the web pages; tests cover auth and each endpoint.

**Notes and traps:** Sign in with Apple accounts and email accounts must merge when the email matches (Apple may give a private relay address - handle that). Verify Apple identity tokens against Apple's published keys. budgetr already does Sign in with Apple on a Go backend; reuse the approach, not the code.

## EAR-B27: Scaffold the SwiftUI app: sign-in, onboarding and topics

Board: https://www.notion.so/429074d920fe811dbe41e1b9887522c1 · Estimate L · Seq 89

**Done when:** An iOS app (decide the repo: ~/Repos/earbrief-ios or ios/ in this repo) signs in with Apple or email, runs the same onboarding as the web (topics, own words, subscribe-or-listen-here), and lets the user edit topics and rules; it builds in CI; unit tests cover the API client; it runs on Peter's phone via TestFlight.

**Notes and traps:** Peter has shipped MyMuncheez (SwiftUI) and built Sign in with Apple in budgetr. Keep the app thin: all logic stays server-side behind EAR-B26.

## EAR-B28: Build the in-app player with per-segment listening events and inline thumbs

Board: https://www.notion.so/429074d920fe8142ad79dd68ae098342 · Estimate L · Seq 90

**Done when:** The app plays the day's episode with chapters, background audio, lock-screen and CarPlay-friendly controls and offline download; it posts start, complete, skip and stop position per segment (batched, sent when online); thumbs sit on the now-playing screen; events land in a new app_listen_events table; API tests cover ingestion and de-duplication.

**Notes and traps:** This is the main reason to build an app at all: EAR-25 showed podcast apps download the whole file, so per-segment listening is invisible on the server. Earbrief's own player brings back the original learning-loop design (section 8) and unblocks EAR-B2. Keep RSS for people who prefer their podcast app.

## EAR-B29: Learn from the app's listening events in the profile update and the bandit

Board: https://www.notion.so/429074d920fe81198dbdd67323c232b8 · Estimate M · Seq 91

**Done when:** For listeners who use the app, the nightly profile update counts completes as positive and skips as negative alongside thumbs (section 9's original weights), exploration arms get completion as a reward, and follow_up_bonus can use completions; /admin/metrics shows completion and skip rate by position for app listeners; tests cover mixing app events with thumbs.

**Notes and traps:** Brings goal G2 (segment completion rate) back into reach. Explicit thumbs still win over implicit signals when both exist for a segment.

## EAR-B30: Show each segment's sources and why it was picked, in the app

Board: https://www.notion.so/429074d920fe81d29e21dc025c8bc398 · Estimate M · Seq 92

**Done when:** Tapping a segment shows its outlets with links, how many independent sources backed it, whether it was an exploration pick, and the main reasons it scored well (topic match, importance, recency, corroboration) in plain words; the same view exists on the web episode page; data comes from EAR-39's rows.

**Notes and traps:** This is Earbrief's difference in a crowded market: you can check where every story came from and why it was chosen. Plain language, no raw scores.

## EAR-62a: Keep client IPs and feed tokens out of the app's access log

Board: https://www.notion.so/42a074d920fe812e83b3da50c0957f06 · Estimate XS · Seq 56.5 (added 2026-12-01)

**Done when:** uvicorn's access log on the box shows the client address as '-' and the values of t= and s= as REDACTED (matched by decoded parameter name); a test drives requests with a feed token, an admin token and a media signature through the app's log setup and finds none of the three values or the client IP in the output; scripts/test.sh passes.

**Notes and traps:** The fix already exists in the 'EAR-62 blocked' stash (f3dfa49); take only that part, ahead of the legal pages. The Caddy side is an apps-infra change Peter applies from docs/checklists/apps-infra/EAR-62.md.

## EAR-39b: Remove the test that cannot fail from EAR-39's candidate log tests

Board: https://www.notion.so/42a074d920fe8121879ff31923ffb2a2 · Estimate XS · Seq 59.5 (added 2026-12-01)

**Done when:** tests/test_candidates.py no longer has test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap; test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap still covers the case; scripts/test.sh passes.

**Notes and traps:** Peter approved deleting it on 2026-12-01.

## EAR-61b: Make the public site's wording on trust and sources true on every path

Board: https://www.notion.so/42c074d920fe816fa5f3e420c8f20fa5 · Estimate S · Seq 81.5 (added 2026-12-04)

**Done when:** / and /how-it-works say that the news stories' names and numbers are checked against their sources; describe the traffic and weather segment as written by code from live NWS and DC road-closure data, not by a model; say what writes the script and what checks it in words that hold on every path (backfill calls, retries, the reframe call, a spent budget); name the NWS and DC GIS fetch alongside the allowlisted feeds; the claims tests check each of these, including any 'grounded', 'every' or 'one call' wording; scripts/test.sh passes.

**Notes and traps:** Split from EAR-61 after its fix rounds ran out. Peter, 2026-12-04: do not ground the local segment's numbers; describe it accurately instead. Check every quantified claim against code that has a thin-day or fallback branch.

## EAR-57b: Fix the admin pages' accessibility: chart contrast, chart names, the empty table header

Board: https://www.notion.so/42c074d920fe81bab530c134d4bbf19f · Estimate XS · Seq 77.5 (added 2026-12-04)

**Done when:** On /admin/metrics the light-mode chart fills reach 3:1 against their background; each chart <svg role="img"> has an accessible name; the /admin waitlist table's action column has a header (visually hidden if need be); the axe run in docs/screens shows none of the three; scripts/test.sh passes.

**Notes and traps:** Found by EAR-57's axe run and reviewer; predates it. Each chart already has a text legend and a table of the same numbers.

## EAR-59b: Account for the in-flight stage's spend when a first-episode job fails unexpectedly

Board: https://www.notion.so/42c074d920fe8160b92bd8bb3293d086 · Estimate XS · Seq 79.5 (added 2026-12-04)

**Done when:** A first-episode job that raises an unexpected error (not a timeout, not a stage failure) records the spend of the stage that was running, through the same path the timeout uses; a test raises mid-stage and finds that spend in daily_spend; scripts/test.sh passes.

**Notes and traps:** From EAR-59's review. The absolute daily_spend write is accepted as is.

## EAR-69: Split scripts/test.sh into shards that each finish in under 10 minutes

Board: https://www.notion.so/42e074d920fe819aababe47108cb58fd · Estimate S · Seq 56.3 (added 2026-12-06)

**Done when:** scripts/test.sh --shard N/M runs lint, format and migrations once (shard 1 only) and its share of the test files; the shards together run every test exactly once, proven by a test that compares their union with pytest's collected list; each shard of the default split finishes in under 10 minutes on Peter's MacBook Air; README and CLAUDE.md rule 14 say how to run a full local check; no new dependency.

**Notes and traps:** A full local run hit the 10-minute foreground limit at 25-47%. Split by test file, balanced by recorded durations or file size; no pytest-xdist. CI may keep running the whole suite in one job.

## EAR-68: Give the DC traffic and weather segment only to the primary listener and listeners who picked it

Board: https://www.notion.so/42e074d920fe81839091c47bbf75c0f4 · Estimate S · Seq 79.7 (added 2026-12-06)

**Done when:** The morning run and first-episode jobs add the traffic and weather segment for the primary listener always, and for any other listener only if they picked the dc_traffic_weather topic; with LOCAL_SEGMENT off nobody gets it; tests cover the primary, an opted-in listener and one who did not opt in; DESIGN §18.12 matches §18.4; scripts/test.sh passes.

**Notes and traps:** Launch blocker. Today every listener gets the segment when LOCAL_SEGMENT is on (pipeline.py ~362-368, run.py ~902-916).

## EAR-B26d: Answer 401 for a missing or bad bearer token on /api/v1

Board: https://www.notion.so/42e074d920fe813187cace799b59b2d3 · Estimate XS · Seq 88.5 (added 2026-12-06)

**Done when:** On /api/v1, a missing, expired or invalid bearer token gets 401 with WWW-Authenticate: Bearer; a valid token asking for another listener's data still gets 404; the app treats 401 on any call as signed out; the spec and docs/api/openapi.json are regenerated; tests cover each case; scripts/test.sh and scripts/ios-test.sh pass.

**Notes and traps:** EI-4 amended by Peter on 2026-12-06 for /api/v1 only. Web pages keep 404.

## EAR-B29b: Make the seed-versus-learned chart count every signal, for the primary listener

Board: https://www.notion.so/42e074d920fe812a8f1ddf50137eda38 · Estimate XS · Seq 91.5 (added 2026-12-06)

**Done when:** The 'Seed versus learned' chart on /admin/metrics counts thumbs and app completions and skips for listener 1, as the profile update does, with the caption saying so; tests in tests/test_metrics.py; scripts/test.sh passes.

**Notes and traps:** Stash 09c8c3c. Peter allowed the fix: wrap metrics.py lines 254 and 342 with the Edit tool, then run the tests as a separate command.

## EAR-B29c: Bring DESIGN §9 and G2 in line with app listening signals

Board: https://www.notion.so/42e074d920fe81abacb0edf48db65892 · Estimate XS · Seq 91.6 (added 2026-12-06)

**Done when:** DESIGN §9's signal table has 'Segment completed in the app: strong positive' and 'Segment skipped in the app: strong negative', with 'a thumb on the same segment wins'; the nightly profile update block and the follow_up_bonus sentence match decision 0019; G2 names segment completion rate for app listeners.

**Notes and traps:** Doc-only; the orchestrator may write it.

## EAR-B34: Robustness follow-ups: concurrent first Apple sign-in, Apple key-fetch logging, the job timeout branch

Board: https://www.notion.so/42e074d920fe81f1818cd29929719e92 · Estimate S · Seq 95.5 (added 2026-12-06)

**Done when:** Two simultaneous first Apple sign-ins for the same user both succeed; a failed fetch of Apple's keys is logged at warning with its cause; a failure while writing the run row in the job timeout branch of jobs._run_job marks the job failed at once, as the error branch does; a test for each; scripts/test.sh passes.

**Notes and traps:** From the EAR-B26a and EAR-59b reviews.

## EAR-B35: Publishing chart: amber for 'late' and an outline instead of fading on hover

Board: https://www.notion.so/42e074d920fe816f824bd77a67e9fc03 · Estimate XS · Seq 95.6 (added 2026-12-06)

**Done when:** The publishing chart's 'late' colour is an amber (about #b06f00) that keeps 3:1 against the background in light and dark mode and is clearly apart from 'missed' red; hovering a bar draws an outline instead of lowering opacity; the axe run stays clean; scripts/test.sh passes.

**Notes and traps:** From EAR-57b.

## EAR-B33: Tell the judge that code speaks the section labels

Board: https://www.notion.so/42a074d920fe810c86c4df6c66118a03 · Estimate XS · Seq 95 (added 2026-12-09)

**Done when:** The judge prompt in src/earbrief/judge.py says the section labels ('In sports: ') are spoken by code and are the transitions, so the model is not marked down for not writing its own; script-regression replies are re-recorded; scripts/test.sh passes.

**Notes and traps:** Since EAR-43, code speaks each section label and the script model is told not to write transitions, but the judge's rubric still scores transitions and never sees the labels. Replayed scores still clear 3.5, so this matters only if live transitions scores or low-score rewrites rise. A prompt change: re-record replies with scripts/record-replies.sh.

## EAR-64: Add a staging environment and run a fake-provider morning before each production deploy

Board: https://www.notion.so/429074d920fe819f92f4d32e1968868a · Estimate M · Seq 84 (added 2026-12-09)

**Done when:** A merge to main deploys first to a staging stack (same image, a separate earbrief_staging database on the shared RDS instance, fake LLM and TTS providers), runs one morning end to end there, and promotes to production only if that run publishes; a failed staging run leaves production untouched and sends an ntfy alert; docs/shared-box.md covers it.

**Notes and traps:** Today a merge goes straight to the production box. Once other people's mornings depend on it, a bad deploy at night means an empty feed for everyone at 6am. An agent writes the apps-infra and workflow changes and the exact commands; Peter applies them as apps-admin. Keep cost near zero: fake providers, and the staging web container only runs during the check.

## EAR-B36: Lint every scripts/*.sh with shellcheck in CI

Board: https://www.notion.so/431074d920fe8158987af7eaad87cc0b · Estimate XS · Seq 95.7 (added 2026-12-09)

**Done when:** CI runs shellcheck on every scripts/*.sh (today test.sh, record-replies.sh and ios-test.sh) alongside box/deploy-box.sh, and fails on any finding; existing findings are fixed in the scripts, not silenced, unless a directive comment says why; a new script under scripts/ is picked up without editing the workflow; scripts/test.sh passes.

**Notes and traps:** From EAR-B33's review (BLOCKED.md, 2026-12-09). Today only box/deploy-box.sh is linted in CI (image.yml), and EAR-B33 added a pytest that runs shellcheck on record-replies.sh alone: either widen that test to every script or replace it with the CI step, not both. ios-test.sh runs on macOS; shellcheck is static, so lint it anyway. Peter, 2026-12-09: groom it, but don't start a run just for it; it goes in the ninth run with EAR-44 and EAR-47.

## EAR-B37: Move every GitHub Action off Node 20

Board: (see Launch Control, EAR-B37) · Estimate XS · Seq 95.8 (added 2026-12-15)

**Done when:** Every `uses:` in .github/workflows/ is on the current major release of its action that runs on Node 24 (actions/checkout, actions/setup-node, astral-sh/setup-uv, aws-actions/amazon-ecr-login, aws-actions/configure-aws-credentials, docker/build-push-action, docker/setup-buildx-action), still pinned to a major as today; CI, ci-gate and the PR's image build pass with no Node 20 deprecation annotation; nothing else in the workflows changes; docs/checklists/after-merge.md has a check for the first image run on main after merge.

**Notes and traps:** From image run #1 on main (2026-12-10): GitHub forces checkout@v4, configure-aws-credentials@v4, build-push-action@v6 and setup-buildx-action@v3 onto Node 24 and warns. Look up each action's current major on its GitHub releases page (WebFetch) and read the changelog for removed or renamed inputs. The deploy job only runs on push to main, so the AWS sign-in, ECR login and push can't be proven on the PR: that check goes in after-merge.md, and Peter watches the first deploy.

## EAR-B38: One listener's crash never costs another their episode

Board: https://app.notion.com/p/440074d920fe81d3a97ffcb9d96f8024 · Estimate S · Seq 96 (added 2026-12-24)

**Done when:** In the morning run, an unexpected exception while building one listener rolls back that listener, writes a `pipeline_runs` row with outcome `error` and the tokens and characters already spent, logs the exception type only, and every other listener still builds; this holds when the primary fails too; if the primary fails before the shared stories exist, the next listener builds them as today; exit status and the first-failure line are unchanged; tests cover listener 2 of 4 raising `RuntimeError` at `LISTENER_CONCURRENCY` 1 and 2, and the primary raising.

**Notes and traps:** Phase I, run 13 (plan I1). `_Morning.run_one` in `run.py` re-raises when `self.plan is None`, which cancels the others in `run_concurrently`. ffmpeg failures in publish are plain `RuntimeError`. The hourly tick already contains this for everyone but the primary. Decide what a lost database connection does, and record it. `jobs._account_for_failed_run` is the pattern for spend. Approvals and rules: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B39: Share the spend cap fairly

Board: https://app.notion.com/p/440074d920fe8160ae37db6bd55f3fe0 · Estimate S · Seq 97 · Blocked by EAR-B38 (added 2026-12-24)

**Done when:** After the primary, listeners build in order of who has gone longest without a published episode, then a stable rotation keyed on the date; the same date always gives the same order; reruns stay idempotent; a test with a cap that fits half the listeners shows everyone gets an episode within two days.

**Notes and traps:** Phase I, run 13 (plan I2). Today the order is listener id, so the newest always lose. Touches EI-6 and EI-11. Approvals and rules: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B40: Prune the voice cache, and clear it on account deletion

Board: https://app.notion.com/p/440074d920fe8163a331d834b51fa678 · Estimate S · Seq 98 (added 2026-12-24)

**Done when:** Files in `AUDIO_DIR/cache` unused for 7 days are removed by the existing best-effort cleanup; a file needed by a `scripted` or `rendered` episode is never removed; deleting an account removes its voiced segments from the cache unless another listener's segment uses the same key; a second run removes nothing; the privacy page's wording matches; tests cover each.

**Notes and traps:** Phase I, run 13 (plan I3). `docs/specs/audio-cleanup.md` lists this as not covered. The web container mounts audio read-only, so deletion goes through `audio_deletions`. Cache keys come from text, voice, settings and model, and must be worked out before the segments are deleted. Approvals and rules: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B41: New look: tokens, type and shared parts

Board: https://app.notion.com/p/440074d920fe81ee8680e5adeb190457 · Estimate M · Seq 99 (added 2026-12-24)

**Done when:** `base.html` and `earbrief.css` carry the redesign's colours, type scale, buttons, fields, switches and header and footer in light and dark; there is one colour per section with a neutral fallback; every text and background pair passes the contrast test, section colours included; every existing page still renders and is readable; the new decision and `docs/specs/web-layout.md` are written.

**Notes and traps:** Phase I, run 13 (plan I4). Colours, type and words: `docs/design/redesign/README.md`. Approvals (the font, replacing decision 0009, changing look-pinning tests) and rules: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B42: Give each story a section

Board: https://app.notion.com/p/440074d920fe81d39cf4c232e846c9b0 · Estimate S · Seq 100 (added 2026-12-24)

**Done when:** A story segment's section is worked out by code from `config/sections.yaml`, in the web player context and as an optional `section` in `/api/v1` episode detail; the `/api/v1/episodes` list has each story's section and length as an optional field; an episode without one gives null; another listener's data never appears; `docs/api/openapi.json` is regenerated and the iOS tests still pass.

**Notes and traps:** Phase I, run 13 (plan I5). Use the item the listener actually heard (`segments.item_id`), as `why.py` does. Approvals and rules: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B43: Rebuild the home page

Board: https://app.notion.com/p/440074d920fe81ea95cccee5dcf2f893 · Estimate M · Seq 101 · Blocked by EAR-B41, EAR-B42 (added 2026-12-24)

**Done when:** `/` matches `Main.dc.html`; the sample's running order is the hero with row heights set by story length, and drives the real `<audio>`; the waitlist form and the sign-in-off state both work; the page reads no database, makes no outside request and stays inside the page-weight test; every claim has its claims test.

**Notes and traps:** Phase I, run 13 (plan I6). `sample/episode.json` has no sections. Add them by hand to the file and to `sample.py`'s format. The sample itself still needs replacing by Peter: two of its six stories are Formula 1, which nobody can pick. Run 13 stops after this so Peter can look at the page. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B54: Never show a private headline for a segment with no item

Board: https://app.notion.com/p/442074d920fe8112ae69e581580da0ba · Estimate S · Seq 101.5 (added 2026-12-25)

**Done when:** Every query that falls back to the story's canonical item when `segments.item_id` is null applies the `VISIBLE_RAW_ITEM` check; when the check fails, the listener sees "Story N" (its number in the episode) and no source title or link; tests cover another listener's newsletter and a `primary_only` source, in the chapter title and in every place that shows the source title or link; listener 1's existing episodes look the same as today.

**Notes and traps:** Phase J, run 14, first. Found in EAR-B42 by reading the code, not reproduced (EI-4). Migration 0020 says all existing null rows belong to listener 1, so this guards against a future or unexpected null, not a known leak; no backfill is needed. The fallback is `COALESCE(item_id, canonical_item_id)`: chapter titles (`publish._SEGMENTS`), the source title and link (`episodes._RATED_SEGMENTS`), and the queries in `web/app.py` and `profile._RATINGS`. `why.py` and `episodes._SECTION_TOPICS` already check. A failed check must not drop the segment, its chapter or its rating.

## EAR-B44: Sign-up in two steps

Board: https://app.notion.com/p/440074d920fe8122995cd07c7a776f7b · Estimate M · Seq 102 (added 2026-12-24)

**Done when:** Step 1 is topics and free text, as in `Topics.dc.html`, with the episode preview filling as topics are picked; step 2 is choosing a podcast app, with the private link's warning; the time zone is detected and can be changed; both steps work without JavaScript; the first-episode progress still shows; the iOS onboarding calls still work.

**Notes and traps:** Phase J, run 14 (plan J1): ready, Peter said go on 2026-12-25. OPML import moves to Your mix. Keep the server functions that the API shares. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B45: Rebuild Today

Board: https://app.notion.com/p/440074d920fe81ffa3a6c62e48843e77 · Estimate M · Seq 103 · Blocked by EAR-B44 (added 2026-12-24)

**Done when:** `/account` matches `Today.dc.html`: one large player, a scrubber divided by story, one More like this / Less like this pair for the story playing, and sources inside the open story; ratings use the existing route and values; an episode with no sections, no reasons, or none published yet each reads well; dates are written as days, never ISO.

**Notes and traps:** Phase J, run 14 (plan J2): ready, Peter said go on 2026-12-25. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B46: Build Your mix

Board: https://app.notion.com/p/440074d920fe810ab4cccfa7254486c4 · Estimate M · Seq 104 · Blocked by EAR-B45 (added 2026-12-24)

**Done when:** `/account/mix` holds topics, the listener's own words with switches, OPML import and the time zone; `/account/topics` and `/account/rules` redirect to it; every form keeps its credential and origin checks.

**Notes and traps:** Phase J, run 14 (plan J3): ready, Peter said go on 2026-12-25. The design draws this screen only for iPhone (`AppMix`). Adapt it to the web. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B47: Move the remaining pages to the new look

Board: https://app.notion.com/p/440074d920fe817aa633fdc4f68d6142 · Estimate M · Seq 105 · Blocked by EAR-B46 (added 2026-12-24)

**Done when:** Waitlist, sign-in and its notices, how it works, privacy, terms, feedback, `/listen`, podcast app, and delete account all use the new system, with their meaning unchanged; admin pages stay readable; axe-core reports nothing on any page in light or dark.

**Notes and traps:** Phase J, run 14 (plan J4): ready, Peter said go on 2026-12-25. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2. Also (Peter, 2026-12-25): stop the last word of the home page intro wrapping onto its own line at 1280.

## EAR-B48: Plan shared stories (document only)

Board: https://app.notion.com/p/440074d920fe81b5a0b0c91971abc2cd · Estimate S · Seq 106 (added 2026-12-24)

**Done when:** `docs/specs/shared-segments.md` and a decision record, marked proposed, cover: shared story text and audio and their keys; the personal open, sign-off and order; what happens to style notes, comparing selection only, two or three set versions, and full personal writing for the primary; isolation of forwarded newsletters and `primary_only` sources (EI-4); grounding, the judge, caps and deletion; cost and run time at 10, 50, 100 and 500 listeners with every estimate labelled; a rollout behind a setting that is off by default; and the questions only Peter can answer. No code and no paid calls. `docs/DESIGN.md` is not edited.

**Notes and traps:** Phase J, run 14 (plan J5): ready, Peter said go on 2026-12-25. Approvals and rules: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B55: Make topic changes count

Board: https://app.notion.com/p/444074d920fe8142869af7874e1610e8 · Estimate L · Seq 106.1 (added 2026-12-28)

**Done when:** (1) A spec in docs/specs/ and a decision record that updates 0010 are committed before any code. (2) After a listener saves topics, on the web or through PUT /api/v1/topics, the next episode built for them reflects both the added and the removed topics. A test on the frozen stories (tests/fixtures/frozen) shows that adding a topic changes the selection, and that removing one does too. (3) Tests show that what they typed, their typed rules, their imported podcasts, what ratings have taught and the exploration start date are all kept. (4) Tests show that a listener who changes nothing gets the same selection and scores as before, and so does the primary (listener 1), whatever topics are saved. (5) Credibility rules, thresholds and trust scores do not change. (6) Any model call has a token budget and counts towards the spend caps. A test saves topics ten times in a row and shows there is not one call per save. (7) If the call fails or the budget is spent, the episode is built with the old mix, the saved topics are kept, and the change is tried again later; tested. (8) Your mix, sign-up step 1 and docs/specs/your-mix.md say what topic changes now do.

**Notes and traps:** Phase K, run 15. Asked for by Peter on 2026-12-28 (work/BLOCKED.md). Today onboarding.save_topics only replaces the listener_topics rows. Topics shape the mix once, at sign-up, through the seed text, the seed embedding and the bandit priors; ranking never reads the saved list (decision 0010). Only the DC traffic segment does. For the spec to settle: how a removed topic's share is separated from typed words and shows, since stored interests are parsed statements that may mix them; what happens to the priors; when the model call runs, because the iPhone app will save as topics change; and listeners whose saved list already differs from sign-up, who must hear no difference until they next change something. profile.import_shows is the nearest precedent: one embed call, save_seed with keep_seeded_at=True. A cleared or reordered list that ends up the same is not a change. Invariants EI-1, EI-3, EI-4, EI-8, EI-9 and EI-11 apply. No paid calls in tests.

## EAR-B56: Say honestly when the episode arrives

Board: https://app.notion.com/p/444074d920fe81f49391eca3266ea593 · Estimate S · Seq 106.2 (added 2026-12-28)

**Done when:** (1) While DELIVERY_BY_TIME_ZONE is off, no page, email, API message or app screen promises an episode by 6am in the listener's own zone, or at any other time that is not the real one. (2) Where a delivery time is shown, it is the real one: the morning run starts at 05:00 New York time, shown as New York time or correctly converted to the listener's zone. (3) Tests with the flag off cover sign-up and Your mix for listeners in Los Angeles, London and Tokyo, including a date when the UK and US clocks are out of step if times are converted. (4) With the flag on, the pages may say 6am local, and a test shows it. (5) The wording comes from one place that reads the flag, so pages cannot disagree. (6) docs/specs/ios-app.md says the iPhone app must not write a delivery time of its own. (7) The flag stays off and no episode is built at a different time.

**Notes and traps:** Phase K, run 15. Asked for by Peter on 2026-12-28. The false line is web/templates/_time_zone_select.html:2, 'Your episode is ready by 6am here.', shown at sign-up and on Your mix. Also check 'tomorrow morning' in jobs.py (MESSAGES) and onboarding_topics.html: 05:00 in New York is evening in Tokyo, so it is not morning for everyone. A search on 2026-12-28 found no such promise in the Swift code, but the design file AppMissed says 'due tomorrow morning', which run 16 would copy. Do not promise a finish time the code does not guarantee. Read decision 0015 and docs/specs/time-zone-delivery.md. The web process may not be given the flag today; if it needs it in box/docker-compose.box.yml, it must have the same value as the worker.

## EAR-B57: Close two gaps in the podcast import

Board: https://app.notion.com/p/444074d920fe811bb9c6d85a4573b61c · Estimate S · Seq 106.3 · Blocked by EAR-B55 (added 2026-12-28)

**Done when:** (1) A test first shows whether a UTF-16 OPML file with a DOCTYPE gets past the check in opml.py. Afterwards a DOCTYPE is refused in every encoding the parser accepts, with the same message as today, and a normal UTF-16 export without one still imports. (2) A test with two database connections imports two different files for one listener at the same moment, and both files' shows are kept. (3) No database lock is held during the model call. (4) Typed interests, saved topics, ratings and the exploration start date are unchanged by an import, and no import makes more than one budgeted model call.

**Notes and traps:** Phase K, run 15. From the EAR-B46 review; work/BLOCKED.md, 'Two small gaps in the podcast import'. Neither gap has been checked by running it, so prove each with a failing test first; if one turns out not to exist, keep the test and say so. (a) _DOCTYPE in opml.py matches raw bytes, then ElementTree decodes the file itself. (b) import_shows loads the profile, calls the model, then saves, with no lock. lock_listener (SELECT ... FOR UPDATE) already exists: lock and re-read after the call, then merge. The embedding covers all statements, so the spec note must say what is saved when the re-read finds new shows. Runs after EAR-B55, which changes the same profile code. No new dependency.

## EAR-B49: iPhone: theme, three tabs and a player that keeps playing

Board: https://app.notion.com/p/440074d920fe81fb8a15f021f58b1d1e · Estimate M · Seq 107 (added 2026-12-24)

**Done when:** One theme file holds colours, type that follows Dynamic Type, spacing and section colours; the tabs are Today, Earlier and Your mix; one player lives above the tabs, playback carries on when the player closes or the tab changes, and a mini player sits above the tab bar; listening events stay correct, with the spec and tests updated for when a session now ends.

**Notes and traps:** Phase L, run 16 (K1 in the source plan): not started, waits for Peter. Topic lists come from the API: MLB, Health and DC traffic in the pictures are only examples. Today `HomeView` calls `services.closeCurrent()` when the player is popped. Read first: `docs/specs/ios-app.md`, `docs/specs/listen-events.md`, decisions 0017, 0018 and 0020. Keep the API client, auth, download store, listen queue and tracker. iOS 17, no packages. Check VoiceOver labels, the largest accessibility text size, dark mode, and a small and a large iPhone. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B50: iPhone: Today and Earlier

Board: https://app.notion.com/p/440074d920fe8106b531c73df1d44dc3 · Estimate M · Seq 108 · Blocked by EAR-B49 (added 2026-12-24)

**Done when:** They match `AppToday`, `AppMaking`, `AppOffline`, `AppMissed` and `AppEarlier`; the older-episode panel shows only when one is downloaded; replies without sections still load.

**Notes and traps:** Phase L, run 16 (K2 in the source plan): not started, waits for Peter. Topic lists come from the API: MLB, Health and DC traffic in the pictures are only examples. `AppMissed` says "due tomorrow morning": do not copy a delivery time from a picture, follow EAR-B56. Read first: `docs/specs/ios-app.md`, `docs/specs/listen-events.md`, decisions 0017, 0018 and 0020. Keep the API client, auth, download store, listen queue and tracker. iOS 17, no packages. Check VoiceOver labels, the largest accessibility text size, dark mode, and a small and a large iPhone. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B51: iPhone: Now playing, and sources and why

Board: https://app.notion.com/p/440074d920fe81389ec1d6cff6c34260 · Estimate M · Seq 109 · Blocked by EAR-B49 (added 2026-12-24)

**Done when:** They match `AppPlaying` and `AppWhy`; the scrubber is divided by story; there is one rating pair; lock-screen controls and downloads still work.

**Notes and traps:** Phase L, run 16 (K3 in the source plan): not started, waits for Peter. Topic lists come from the API: MLB, Health and DC traffic in the pictures are only examples. Read first: `docs/specs/ios-app.md`, `docs/specs/listen-events.md`, decisions 0017, 0018 and 0020. Keep the API client, auth, download store, listen queue and tracker. iOS 17, no packages. Check VoiceOver labels, the largest accessibility text size, dark mode, and a small and a large iPhone. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B52: iPhone: Your mix and Settings

Board: https://app.notion.com/p/440074d920fe817c8a7ae77284822030 · Estimate M · Seq 110 · Blocked by EAR-B49 (added 2026-12-24)

**Done when:** They match `AppMix` and `AppSettings`; topics save as they change and a failed save says so and restores the choice; sign out, delete account and Apple linking still work.

**Notes and traps:** Phase L, run 16 (K4 in the source plan): not started, waits for Peter. Topic lists come from the API (`GET /api/v1/topics`): MLB, Health and DC traffic in the pictures are only examples. What saving topics does is settled in EAR-B55. Read first: `docs/specs/ios-app.md`, `docs/specs/listen-events.md`, decisions 0017, 0018 and 0020. Keep the API client, auth, download store, listen queue and tracker. iOS 17, no packages. Check VoiceOver labels, the largest accessibility text size, dark mode, and a small and a large iPhone. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.

## EAR-B53: iPhone: sign-in and sign-up

Board: https://app.notion.com/p/440074d920fe8140aba5f08a011c143f · Estimate S · Seq 111 · Blocked by EAR-B52 (added 2026-12-24)

**Done when:** They match `AppSignIn`, `AppPickTopics` and `AppPickApp`; Apple's own button is used; "I have a link" opens the paste field; an account with no invite gets a clear screen.

**Notes and traps:** Phase L, run 16 (K5 in the source plan): not started, waits for Peter. Topic lists come from the API: MLB, Health and DC traffic in the pictures are only examples. Read first: `docs/specs/ios-app.md`, `docs/specs/listen-events.md`, decisions 0017, 0018 and 0020. Keep the API client, auth, download store, listen queue and tracker. iOS 17, no packages. Check VoiceOver labels, the largest accessibility text size, dark mode, and a small and a large iPhone. Approvals and rules, including the screenshot check: `docs/design/redesign/loop-plan.md`, Part 2.
