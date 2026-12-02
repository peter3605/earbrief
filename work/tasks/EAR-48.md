# EAR-48: Compile each allowlisted source's terms of use for its feed

Story: https://www.notion.so/429074d920fe8163933fdefb111553a8
Depends on: none

## Goal
A single reference, `docs/source-terms.md`, that says for every source in `config/sources.yaml`
what its terms allow for its feed, so Peter can decide in EAR-49 which sources a public product
may use. This is research, not legal advice, and the document says so at the top.

## Context to read
- `work/stories.md`, EAR-48: "Done when" and "Notes and traps" (NPR/WNYC personal-use RSS terms,
  WAMU is an NPR member station, US federal releases generally public domain, company blogs and
  league/club feeds vary).
- `config/sources.yaml`: every entry under `sources:` (36 today, including the email-in source
  "Forwarded newsletters" with no URL) and the comments above it about replaced feeds.
- `docs/DESIGN.md` §3 (the allowlist and the single-source rule): what a replacement must offer
  (an independent outlet, a working feed).

## What to build
- `docs/source-terms.md`:
  - A header: date compiled, "research, not legal advice; Peter decides in EAR-49", and how the
    use differs (today a private feed for one listener; next, AI-written summaries for a small
    free, invite-only public audience, with links back to the source).
  - One row per entry in `config/sources.yaml`, named exactly as its `name:` field, in file order.
    Columns: source; terms link (the page the quote comes from, or the best page looked at);
    feed terms, one of `personal use only` / `commercial use allowed` / `no terms found` /
    `public domain`; quote (verbatim, under 15 words, in quotation marks; `none` when no terms
    found); recommendation, one of `keep` / `replace` / `ask permission`; notes (one line).
  - Feeds from one publisher (ESPN x5, BBC x4, NPR x2, New York Post x3, CNBC x2) each still get
    their own row; they may share a link and quote.
  - Every `replace` row names one or more likely replacements (outlet and feed URL if found). A
    replacement must be an outlet the allowlist doesn't already count as the same publisher.
  - "Forwarded newsletters": row with its own analysis (content is whatever a listener forwards;
    point to email-in scoping, EAR-50), not a website's terms.
  - A short "Method" section: how terms were found (WebFetch of the publisher's terms/RSS pages),
    pages that could not be fetched, and anything uncertain marked as such.
- Fetch each publisher's terms with WebFetch. Quote only what a fetched page actually says. If a
  page cannot be fetched, say so in the row's notes and in Method; do not quote from memory. Do not
  fetch more than the terms/RSS-policy pages a source needs.
- A test, `tests/test_source_terms.py`, that parses `docs/source-terms.md` and checks: every
  source name in `config/sources.yaml` has exactly one row; no row names a source that isn't
  there; every feed-terms and recommendation value is one of the allowed ones; every quote is
  under 15 words; every `replace` row has a non-empty replacement. Keep the table format simple
  enough that the test is short (a Markdown table with fixed columns).

## Out of scope
- Changing `config/sources.yaml`, trust scores, enabling or disabling any source (Peter, EAR-49
  and EAR-52). Adding replacement feeds (EAR-51 may, after Peter decides).
- Legal conclusions beyond what the terms say. Contacting any publisher.
- README, DESIGN.md.

## Done when
- [ ] `docs/source-terms.md` exists with the header, a row for every source in
      `config/sources.yaml` and the Method section; checked by `tests/test_source_terms.py`.
- [ ] Every value in feed-terms and recommendation is from the allowed lists; every quote under 15
      words; every `replace` names a replacement; same test.
- [ ] Every quote comes from a page the implementer fetched in this task; the report lists the
      pages fetched and those that failed (the tester spot-checks at least five quotes).
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
none (EAR-49 is Peter's decision on this table).

## Paid calls
none

## Invariants
- EI-1: nothing about credibility or selection changes; this task changes no code path.

## Changes
Fix round 1 (tester FAIL, work/reports/EAR-48-test.md). Edit `docs/source-terms.md` (and the
implementer's own test where a point below needs it). The tester's tests must pass unchanged.
- ESPN MLB: name at least one replacement candidate that is not an allowlisted publisher (not
  MLB.com, not the Orioles feed). Same rule for ESPN NFL, NBA, NHL and Soccer: each candidate list
  may keep allowlisted feeds only as "already on the allowlist" notes, and must not offer a feed
  `config/sources.yaml`'s comments already rejected (CBS Sports, Fox Sports, USA Today, SI, The
  Athletic, nfl.com, NYT ProFootball) unless the note says why it is worth a second look.
- ESPN rows: cite the section of the Disney terms the quote actually comes from.
- Forwarded newsletters: no placeholder link. Use `n/a` for its link and let the test allow `n/a`
  only for a source whose `url` in `config/sources.yaml` is null.
- NPR News and NPR Science: the notes say plainly that npr.org's terms were not read (timeouts),
  and that the `replace` recommendation rests on the story's note about NPR's personal,
  noncommercial RSS terms, to be confirmed by Peter in EAR-49. Try fetching npr.org's terms once
  more; if it works, quote it and update the row.
- Then run `scripts/test.sh` to completion and report its result.

Fix round 2 (tester FAIL, work/reports/EAR-48-test.md "## Round 2"). Doc only; the tester's
tests must pass unchanged. No other change.
- Pro Football Talk, CNBC Top News, CNBC Earnings: replace the Section 1.5 quote (it is about
  accounts) with a quote from NBCUniversal's terms that is about site content (e.g. Section 2.1),
  cite that section, and correct the notes to match. Re-fetch the page to quote it verbatim.
- ESPN rows: make the Disney quote's punctuation match the page.
- Run `scripts/test.sh` to completion (it takes several minutes; wait for its final line) and put
  the final line in the report. Testers and implementers: a run that has not finished is no result.

Round 3 test (work/reports/EAR-48-test.md "## Round 3"): every item met, but the tester's suite run
was cut off when its turn ended. The orchestrator ran `scripts/test.sh` to completion on the same
tree: "1261 passed, 27 deselected" and "== all checks passed". Treated as PASS; on to review.

## Changes
- 2026-12-02 (second run): restored from stash a46e4df. Peter's answer (`work/BLOCKED.md`, "EAR-48:
  Source terms of use", 2026-12-01) settles the review (`work/reports/EAR-48-review.md`). Make
  exactly these changes; no new research and no new candidates:
  1. **Drop the aggregator candidates:** Hoops Rumors and HoopsHype (ESPN NBA), MLB Trade Rumors
     (ESPN MLB), Science Daily (NPR Science). Where no other candidate is left (ESPN NBA), the row
     reads `Replace with: no candidate yet.` Keep the "New York Post NBA is already on the
     allowlist" remark.
  2. **Header:** one line saying replacement candidates must be publishers' own feeds, never
     aggregators or press-release re-runs (DESIGN.md §3, "No aggregators"). Also add one line
     saying `replace` is used where an outlet with its own reporting can stand in, and `ask
     permission` where the source is hard to replace (the review's note).
  3. **Method:** say the nine quotes were checked word for word against the fetched pages; move
     Cloudflare to "Fetched, no usable feed terms" (its quote is `none`); fold the "in the fix
     round" line into the NPR item ("timed out on five attempts"). Make the NPR rows' notes agree
     on the attempt count.
  4. **Tests** (`tests/test_source_terms.py`): `test_values_quotes_and_replacements` and
     `test_replace_rows_name_an_outlet_not_already_allowlisted` accept exactly
     `Replace with: no candidate yet.` as the one alternative to naming a candidate; any other
     replace row must still name a non-allowlisted host. Add a test that none of the four dropped
     aggregator hosts (hoopsrumors.com, hoopshype.com, mlbtraderumors.com, sciencedaily.com)
     appears in the file, and a test that the header has the "never aggregators" line. Update the
     module docstring to list all the checks (the review's note).
