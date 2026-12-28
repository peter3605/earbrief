# Spec: the public site

For EAR-61. Builds on the layout (`docs/specs/web-layout.md`), the waitlist (`docs/specs/waitlist.md`)
and the legal pages (`docs/specs/legal-pages.md`). Decision `docs/decisions/0014-public-site.md`
records the choices. The design wins where this file differs.

## Rules for every public page
- Public pages (`/`, `/how-it-works`, `/privacy`, `/terms`) read **no listener data and no database**
  (EI-5): they render with every DB dependency refusing, as the legal pages' test does today.
- They extend `_public.html` and pass the EAR-57 structure, contrast and width tests. They are
  indexable (`INDEXABLE` gains `how_it_works`). No inline CSS; any script stays small and inline
  as today's chapter-seek script, with no third-party request of any kind.
- The public header (`_public.html`) gets a short nav: **How it works** (`/how-it-works`) and, when
  sign-in is on, **Sign in** (`/signin`). Sign-in off: no Sign in link (EI-11).
- Every claim about how Earbrief works must be true of the code and `docs/DESIGN.md` today, **and
  of production as deployed with its default settings** (`box/docker-compose.box.yml` and the
  `WebConfig`/worker defaults). A feature that is off until a setting is set (first-episode jobs,
  the global spend cap, the fallback model provider, ...) is either described only when the web
  app's own config shows it on (config only, never the database), or not described at all. A claim
  with "at least", "every", "always" or "never" must hold on every code path, including a thin
  day and a fallback branch; if a path can break it, say what the code aims for instead. The
  implementer lists each claim in the report with the file or DESIGN section that makes it true;
  a claim that is not true is left out and reported.

## `GET /`: the product page
**Replaced by `docs/specs/home-page.md` (EAR-B43, 2026-12-24), including the `/` wording under "Trust
and sources wording". Kept for the reasons behind it.**

`Cache-Control: public, max-age=3600` as today. Sections, in order:

1. **Hero.** h1 "earbrief" (the wordmark stays), then one sentence saying what it is: a short
   private news podcast made for you each morning, from outlets you can trust. Then the call to
   action: **with sign-in on**, the waitlist form inline (one email field with a `<label>`, a
   submit "Join the waitlist", posting to `/waitlist` exactly as the waitlist page's form does,
   without the topics boxes) and a line "Already invited? Sign in" linking `/signin`. **With sign-in
   off**: no form and no sign-in link, one line saying Earbrief is not open to new listeners yet.
2. **Hear a sample.** The existing sample player and chapter list, unchanged in behaviour (the
   placeholder notice, `preload="none"`, chapter seek). The audio stays the checked-in sample.
3. **Why you can trust it.** Three to four short points, each true per DESIGN:
   - Stories come only from a hand-picked list of outlets; nothing is found at runtime, no
     aggregators or social media (DESIGN §2 "Sources are an explicit allowlist", G4).
   - Every name and number in the script is checked against the source articles before the episode
     is published; a segment that fails is dropped, not guessed (DESIGN grounding validation, G3).
   - Two outlets repeating one report count as one source (DESIGN "No laundering").
   - Each episode's show notes link to the articles it used (confirm against the feed's show
     notes; leave the point out if they do not).
   - It says it is AI-generated (only if the episode's AI disclosure exists in the code; otherwise
     leave this point out).
4. **How it is made for you.** Two or three sentences: pick topics, say in your own words what you
   want more or less of, thumbs on each story teach it. Then a prominent link "How it's built" to
   `/how-it-works`.
5. The page footer line about a "one-listener project" is **removed**. The site footer (Privacy ·
   Terms) stays and gains "How it works".

## `GET /how-it-works`
- Indexable, `Cache-Control: public, max-age=3600`, extends `_public.html`, one h1 ("How earbrief
  is built").
- Moves today's "Architecture" (the SVG diagram and its figcaption) and "How it works" (the stages
  list and "Built to run unattended") from `/` here, **updated to be accurate today**: many
  listeners (accounts, waitlist and invites, onboarding, per-listener episodes under a global daily
  spend cap, the first-episode jobs), the web app and worker on the shared box, audio copied to S3.
  Keep the existing test assertions about these sections, pointed at the new page (the "thumbs are
  the signal" wording tests included).
- Ends with a link back to `/` ("Hear a sample").

## Open Graph and sharing
On `/` and `/how-it-works`, in the head block:
- `og:title`, `og:description` (the page's meta description), `og:type` `website`,
  `og:site_name` `earbrief`, `twitter:card` `summary_large_image`.
- `og:url` and `og:image` (absolute, from `PUBLIC_BASE_URL`), plus `og:image:width` 1200,
  `og:image:height` 630 and `og:image:alt`. **`PUBLIC_BASE_URL` unset:** these four are left out;
  the page still renders (EI-11).
- The image: `src/earbrief/web/static/og/earbrief-og.png`, 1200×630, under 200 KB, made from a
  committed SVG source beside it (`earbrief-og.svg`: the wordmark and the one-line pitch in the
  site's colours). Rasterise it with a tool already on the machine (headless Chrome's
  `--screenshot`, or macOS `sips`/`qlmanage`); no new dependency. The command goes in the report and
  in a comment at the top of the SVG.

## Performance and accessibility (Lighthouse 90+ is checked after merge)
Tests hold the things Lighthouse scores:
- `/` and `/how-it-works` HTML each under 40 KB; the stylesheet unchanged in kind (one file).
- The sample `<audio>` keeps `preload="none"`; no `<img>` without `width`, `height` and `alt`; no
  external script, font or stylesheet.
- Every form control labelled; one h1; landmarks as the structure test checks.
Lighthouse mobile (performance, accessibility ≥ 90) on production is an after-merge item.

## What stays as it is
- `/waitlist`, its rate limits and its page; `/signin`; the sample files and `sample.py`.
- `/privacy` and `/terms` (only the shared footer gains a link).

## Tests (TestClient)
- `/` and `/how-it-works` render with every DB dependency refusing, are indexable, and contain no
  secret or listener data (extend today's `/` test).
- `/`: with sign-in on, the inline form posts to `/waitlist` with a labelled email field, and a
  `/signin` link is present; with sign-in off, neither, and the "not open yet" line is. Posting the
  inline form's fields to `/waitlist` works as the waitlist page's form does.
- `/` no longer contains the architecture SVG or "one-listener project"; it links `/how-it-works`.
- `/how-it-works` has the diagram and stages (today's assertions moved).
- OG tags present with `PUBLIC_BASE_URL` set (absolute URLs) and the four URL tags absent when unset.
- The image exists, is a PNG of 1200×630 (read the IHDR bytes; no new dependency) and is under
  200 KB.
- The size and `preload` budget above.
- `EXPECTED_STATUS` and `render-pages.py` gain `how_it_works`.

## Trust and sources wording (EAR-61b)

Added 2026-12-04. EAR-61 shipped with the untrue grounding sentences removed; this section says
what replaces them. Peter (2026-12-04): grounding is claimed for the **news stories only**; the
traffic and weather segment is described as written by code from live data, not grounded. The
claims rule above applies to every sentence here, on every path: the main script call, its retry,
backfill calls for replacement stories, the reframe call, the judge's rewrite, and a spent budget.

Facts the wording rests on (orchestrator's reading of the code, 2026-12-04; the implementer
re-checks each against the code and lists it in the claims table):
- Every news story segment that airs has passed `script._ground` (`grounding.violations`: numbers,
  names, attribution), whichever call wrote it. A segment that fails is dropped; a retry may rewrite
  it once first. No path voices a news story that failed or skipped the check.
- The model (`SCRIPT_MODEL`, the larger one) writes the news stories, the open and the sign-off. The
  reframe call rewrites the open, the sign-off and transitions; its story text is grounded again and
  a failing one keeps the version that passed.
- The open is checked by code (`opening.check`: the date, each section coming, the hand-off) and
  replaced by a fixed template when it fails; the model's sign-off then still airs. When a story is
  dropped and the reframe cannot run, both the open and the sign-off are code's fixed ones. The
  sign-off has no content check. Neither is grounded.
- Section labels and the AI disclosure line are added by code (`script._write`).
- The judge (`JUDGE_MODEL`, the smaller one) scores the draft; with a spent budget or a provider
  error it gives no score and the episode still airs.
- When a story is dropped and the reframe cannot run (spent budget, provider error, unusable reply),
  `_reframe` airs code's fixed open and `FALLBACK_SIGNOFF`, whatever the model wrote (EAR-61b test
  report, finding 1).
- The grounding check compares a story's text with what the pipeline holds for its source items:
  headline, a short summary (written by a small model at ingest) and the entity and outlet names.
  No article body is fetched (EI-7). So the pages must not say "articles" or that the full reporting
  is read (EAR-61b test report, finding 2).
- The traffic and weather segment (`local.py`) is a fixed template filled with the National
  Weather Service forecast (api.weather.gov) and DC's road-closure data (DC GIS), fetched that
  morning. No model writes it; it is not grounded or judged; its figures are those sources' own.
  If both fetches fail, the episode runs without it. On by default (`LOCAL_SEGMENT` unset), and only for the primary listener and listeners who chose the DC traffic and weather topic.
- Besides the allowlisted feeds, those two are the only content sources the worker fetches. Both
  URLs are fixed in code.

**`/`, "Why you can trust it".** Add one point (in this wording or one that says no more):
"**Checked against its sources.** Every name and number in each news story is checked by code
against the headlines, summaries and names gathered from that story's sources before it is voiced. A story that fails the check is dropped, never
guessed." Do not mention the traffic and weather segment on `/`. The meta and OG description stay
as they are.

**`/how-it-works`.**
- Stage "Only allowlisted sources": add that the worker also reads two fixed sources of live data,
  the National Weather Service forecast and DC's road-closure map, for the traffic and weather
  segment; both are fixed in code, not found at runtime. The diagram's `<desc>` names them beside
  the allowlisted sources (a visible label in the SVG is optional).
- Stage "Script, then check it" (replace its current one sentence): a larger model writes the news
  stories, and usually the open and the sign-off; further calls may write replacement stories or
  reword the open and sign-off when the line-up changes. Code checks every news story before it is voiced (each name
  and number must appear in the headlines, summaries and names gathered from that story's sources,
  and a story that must be attributed has to name
  its outlet); a story that fails is dropped and is never voiced unchecked. Code checks that the open
  gives the date and the sections coming, and uses a fixed opening of its own when the open fails that
  check, and a fixed opening and sign-off when the line-up changes and the model cannot reword them
  (an open that fails its check alone keeps the model's sign-off: `script._checked_open`). Section labels and
  the line saying the episode is made by AI are added by code. A smaller model scores the draft on
  voice, transitions and repetition when it can (no score on a spent budget or an error; the
  episode still airs).
- A new stage or a sentence in that stage, **Traffic and weather**: the segment is written by code,
  not by a model, from a fixed template filled with that morning's National Weather Service forecast
  and DC road-closure data; its figures are those sources' own, and if neither can be fetched the
  episode runs without it. Do not say who gets the segment: DESIGN §18.4 and §18.12 disagree and the code gives it to every listener (Needs Peter, 2026-12-04).
- Do not say the check reads "articles" or the full reporting.
- Do not use "grounded", "one call", "every episode" or "every segment" about the script, and do not
  say the open, the sign-off or the traffic and weather segment is checked against sources.

**Tests** (in `tests/test_public_site_claims.py`, added to; no existing assertion changes):
- `/` and `/how-it-works` each say the news stories' names and numbers are checked (scoped to news
  stories), and neither page has an unscoped "every name and number" claim (the existing
  assertions still pass).
- `/how-it-works` describes the traffic and weather segment as written by code, names the National
  Weather Service and DC's road-closure data, and its premise is checked: `local.py` makes no model
  call (it imports no LLM client) and fetches the two URLs the page names.
- Neither page says "grounded", "one model call" or "one call", and none says the open, sign-off or
  traffic and weather segment is checked against sources.
- The "Script, then check it" stage names both a model that writes and code that checks, and its
  claim that a failing story is dropped is tied to code (e.g. a premise test that `script` drops a
  segment `_ground` fails, reusing an existing fixture if one exists).
