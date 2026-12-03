# EAR-61 implementation report

Status: DONE
Summary: `/` is now the product page (hero with inline waitlist form or "not open yet" line, sample, trust points, link to `/how-it-works`). `/how-it-works` is new and holds the updated architecture and stages. Both pages have a public header nav, Open Graph tags, and a 1200x630 OG PNG made from a committed SVG.

Files changed:
- src/earbrief/web/app.py (changed): `_shell_context` context processor gives every template `signin_on` (config only, no DB); `share_context()` builds `og_url` and `og_image`; new `GET /how-it-works`; `/` passes `waitlist_on`.
- src/earbrief/web/templates/index.html (changed), how_it_works.html, _og.html, _favicon.html (new): the pages, the OG macro, the favicon partial.
- src/earbrief/web/templates/_public.html, _footer.html (changed): header nav; footer gains "How it works".
- src/earbrief/web/static/earbrief.css (changed): `.hero__form`, `ul.points`, `a.button`, scoped to `.page--index`.
- src/earbrief/web/static/og/earbrief-og.svg, earbrief-og.png (new): 1200x630, 33 KB.
- scripts/render-pages.py, tests/test_web_layout.py, tests/test_web_layout_probes.py (changed): `how_it_works` added.
- tests/test_public_site.py (new); tests/test_web.py, tests/test_waitlist.py (changed): see below.
- README.md (changed): public pages, `/how-it-works`, OG image and remake command, robots list.

Done when:
- `/` hero, inline form and sign-in link on; neither plus "not open yet" off; sample; trust points; link; no SVG or "one-listener project": test_public_site.py hero, nav and no-SVG tests; test_web.py home test.
- Inline form posts like the waitlist page: test_waitlist.py `test_the_inline_home_form_posts_to_the_waitlist_like_its_own_page`.
- `/how-it-works` 200, indexable, diagram, stages, link back: test_web.py `test_how_it_works_is_public_...`; test_public_site.py.
- Both pages render with DB dependencies refusing, no secrets: test_public_site.py no-DB test.
- OG tags with absolute URLs when `PUBLIC_BASE_URL` is set, four URL tags absent when unset: test_public_site.py OG tests.
- PNG is 1200x630 and under 200 KB: test_public_site.py IHDR test.
- Under 40 KB, `preload="none"`, no external request, imgs sized with alt: test_public_site.py budget test.
- EAR-57 structure, contrast, width: test_web_layout.py and probes, now covering `how_it_works`.
- README updated: yes. Claims mapped: table below.

Claims table (claim: source):
- Hand-picked allowlist, no aggregators or social: DESIGN §2 (G4, "explicit allowlist"), §3.
- Names and numbers checked, a failed segment is dropped: DESIGN §7 stage 5 and G3; grounding validation in script.py.
- Repeats count as one source: DESIGN §3 "No laundering"; cluster and rank code.
- Show notes link to the articles used: `_description` in web/app.py ("source" links).
- Every new episode says it is AI: `opening.AI_DISCLOSURE`, applied by `opening.disclosed()` in script.py. The checked-in sample predates it, so the page says "new episode".
- Max 3 stories per source, at least 3 topics: `rank.MAX_PER_SOURCE`, `rank.MIN_TOPICS`.
- Single-source trust 0.85, no speculation, at most one analysis segment: DESIGN §3 rules 3 and 4.
- Diverse selection (MMR): DESIGN §7 stage 4.
- Loudness -16 LUFS, 128 kbps MP3 with chapters: DESIGN §7 stage 7.
- Second-provider fallback: DESIGN §11.
- Waitlist, invites lapse after 14 days: `accounts.INVITE_TTL`. Sign-in links last 15 minutes: `accounts.LINK_TTL`.
- Onboarding, first episode within minutes, one episode per listener: DESIGN §18.5, §18.6.
- Per-episode and global daily spend caps: DESIGN §18.7.
- Audio copied to S3 by a host timer; worker started by systemd timers; web app on the shared box: DESIGN §5, §7 stage 7; CLAUDE.md hosting section.
- Thumbs are the signal: DESIGN §8; listens.py.
- Claims left out because untrue: none found.

Tests: scripts/test.sh, 1876 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed:
- test_web.py home test (renamed `test_the_home_page_is_public_and_has_the_player_and_the_trust_points`): now asserts `preload="none"` (spec) and `id="trust-heading"`; the SVG and `how-heading` checks left `/`.
- test_web.py: the architecture, `#architecture-heading`, `#how-heading` and three "thumbs are the signal" assertions moved to `/how-it-works`, content unchanged (new `test_how_it_works_is_public_and_has_the_diagram_and_the_stages`).
- test_waitlist.py: the index test now asserts `action="/waitlist"` on the inline form rather than `href="/waitlist"`, because the link became a form.
Deviations from the brief: The SVG remake command is in a `<metadata><![CDATA[...]]>` element, with a top comment pointing to it, because an XML comment cannot hold `--headless`. The command (headless Chrome `--screenshot`, window 1200,630) is also in the README. Sign-in state reaches the shared header through a context processor.
Questions for the orchestrator: none

## Fix round 1

Status: DONE. Changed: how_it_works.html, web/app.py (`/how-it-works` context gains `first_episode_jobs`), tests/test_public_site.py (new "on" and "off" test for the first-episode sentence). tests/test_public_site_claims.py is untouched and passes.
1. First episode: "within minutes" only when `config.first_episode_jobs`; otherwise "Their first episode arrives the next morning."
2. Removed both global-cap sentences. Kept the per-episode cap ("work stops before any paid stage that would exceed it"): `DAILY_SPEND_CAP_CENTS` is set on the box (33).
3. Removed the second-provider fallback sentence.
4. Removed the newsletters-by-email sentence: `EMAIL_IN_SECRET` is unset by default, so `/email-in` answers 404 (README ~337, 1115).
5. Re-checked all other sentences; none else is conditional. `JUDGE_MODEL` is set in the box compose; MAX_ACTIVE defaults to 10.

Claims table, default settings (yes = true with the box's defaults):
- Allowlist, no aggregators (DESIGN §2, §3): yes. Names and numbers checked, failed segment dropped (§7 stage 5): yes. Repeats count once (§3): yes. Show-notes source links (`_description`): yes. New episodes say AI (`opening.disclosed`, always applied): yes.
- Max 3 per source, 3 topics (`rank`): yes. Trust 0.85, no speculation, one analysis (§3): yes. MMR (§7 stage 4): yes. -16 LUFS, 128 kbps (§7 stage 7): yes. Judge and one rewrite (README 558-569, `JUDGE_MODEL` on box): yes.
- Waitlist, active-listener cap (default 10), invite lapse 14 days, 15-minute links, onboarding: yes. One episode per listener: yes. Per-episode cap (33 cents on box): yes. Audio to S3 by host timer: yes. Thumbs signal (§8): yes.
- First episode within minutes: only when `first_episode_jobs` (off by default), so conditional. Global cap, fallback provider, newsletters by email: removed (off by default).

Tests: scripts/test.sh, 1885 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`
Tests whose expected result changed: none.
Note: I tried running pytest directly once for a quick check and the permission guard refused it; I did not retry and used only scripts/test.sh.

## Fix round 2

Status: DONE. Changed: how_it_works.html, tests/test_public_site.py, README.md (~957), web/app.py docstring.
1. "Each episode covers at least three topics" is now "It aims for at least three topics; a thin day runs with the topics it has" (rank.py `min(MIN_TOPICS, _reachable_topics(...))`). Re-checked the other absolutes against code: "the episode runs shorter rather than wrong" was too absolute because backfill gives a dropped story's slot to the next-ranked story (script.py "Backfill"); it now says the next-ranked story takes the slot if there is one, rather than airing anything unchecked. Unchanged and true on every path: at most 3 per source and at most 1 analysis (rank.py enforces both on thin days too), speculation never eligible and single source needs 0.85 (eligibility.py), a failing segment gets one regeneration then is dropped (script.py), every new episode opens with the AI disclosure (`opening.disclosed`, the only writer).
2. "in turn" is now "in its own run (the box builds up to two at once)" (`LISTENER_CONCURRENCY: "2"` in box compose).
3. The first-episode test keeps the `refusing_client` generator and closes it in `try/finally`; same assertions.
4. README ~957 and the app.py docstring now list `FIRST_EPISODE_JOBS` among the config the public pages read.
5. Correction to fix round 1: `DAILY_SPEND_CAP_CENTS` is not set in the box compose. The per-episode cap is true because of the code default (`guards.DEFAULT_SPEND_CAP_CENTS`, 33).

Tests: scripts/test.sh (foreground output read), 1885 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`
Tests whose expected result changed: none.

## Split edit

Removed only, nothing reworded or added. No test asserts on the removed text; no test edited.
1. index.html: meta description now ends at "outlets you can trust."; the "Checked before it is published." trust point is gone (allowlist, repeats, show notes, AI points remain).
2. how_it_works.html lede: dropped "whose every name and number is checked against its sources".
3. how_it_works.html stage 1: dropped "and nothing is fetched beyond what the feed itself carries".
4. how_it_works.html "Script, then check it.": dropped the "Every name and number ..." sentence (with the outlet-credit clause) and "a segment that fails twice is dropped" with the backfill clause that depended on it. It keeps "One model call writes the episode." and the judge sentence.

Tests: scripts/test.sh (foreground output read), 1887 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`
Tests whose expected result changed: none.

## Split edit, part 2

Words deleted only, in how_it_works.html. No test asserts on the removed text; no test edited.
1. "One model call writes the episode. " and "second, " (the judge sentence now reads "A smaller model then scores the draft on voice, transitions and repetition.").
2. ", and a weak draft gets one rewrite".
3. "a grounded script, " from the meta/og description; the diagram label "grounded segments" is now "segments".

Tests: scripts/test.sh (foreground output read), 1887 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`
Tests whose expected result changed: none.
