# Recorded feed fixtures

Trimmed captures of real feeds, kept small enough to read in a diff. Each one
was cut down to a handful of entries; nothing was invented, and the element
shapes — where the guid lives, whether the date is RFC 822 or ISO 8601, whether
the body arrives as `description`, `content:encoded` or Atom `content` — are
the ones the outlets actually emit.

They exist because stage 1 has to survive the variety, not a canonical feed:

| File | Shape | What it exercises |
|---|---|---|
| `guardian_world.xml` | RSS 2.0 | `guid`, RFC 822 `pubDate`, `dc:creator`, HTML in `description` |
| `verge_tech.xml` | Atom 1.0 | `<id>`, ISO 8601 `<published>`, `<author><name>`, `<content type="html">` |
| `no_guid.xml` | RSS 2.0 | entries with no `guid` at all, so `external_id` has to fall back to the link |

Hostnames in the `<link>` elements are left as published. Nothing in the suite
fetches them: every test serves these bytes through `httpx.MockTransport`.

## Subscription export

`subscriptions.opml` is shaped like a podcast app's OPML 2.0 export: shows
grouped under folder outlines, the name in `text` (and sometimes `title`), the
blurb in `description` only when the app writes one. It also carries a
duplicate show at the top level and a non-feed `link` outline, which the
importer has to skip. It is hand-assembled rather than captured; the feed URLs
are the shows' public ones and nothing fetches them.

## Live local data

`local/` holds replies recorded on the evening of 2026-11-13 for the
traffic-and-weather segment, trimmed but not edited:

| File | Source | What it exercises |
|---|---|---|
| `nws_lwx_forecast.json` | `api.weather.gov/gridpoints/LWX/97,71/forecast`, first four periods | Today's high (the daytime period on 2026-11-14), tonight's low, `probabilityOfPrecipitation` |
| `ddot_road_closures.json` | DC GIS `DDOT/HSEMA_RoadClosures` layer 1 query | An Esri JSON feature list; its one closure ended in May 2024, so it is in effect only on a date the tests pick for it |

## Live normalize reply

`normalize/live_reply_gpt-4.1-mini.txt` is a real `gpt-4.1-mini` reply to the
normalize prompt, recorded on 2026-11-15 for four CNBC items. It is unedited
except that each `raw_item_id` is replaced by `"#n"` (its position in the
prompt), which the test maps back to the ids it inserted. Unlike the
hand-written `messy_reply.txt`, it arrives as bare JSON with no code fence.
Re-record it whenever `NORMALIZE_MODEL` or the prompt changes.

## Frozen script payloads

`frozen/` holds the story sets the script regression tests write scripts for
(EAR-B5): live with `pytest -m script_regression`, replayed free in the default
suite. Each file is one day's stories in
running order, with exactly the fields the script prompt sends (`title`,
`summary`, `entities`, `claim_type`, `source`, `cites_source`) plus
`independent_source_count`, which decides `needs_attribution`. They are the
canonical items of real stories from the local database on 2026-11-15, copied
unedited except that story ids are renumbered from 1. Nothing private is in
them: they are public headlines and the normalize stage's summaries.

| File | What it exercises |
|---|---|
| `2026-11-15-tech-and-politics.json` | Six stories: a credit to another outlet (The New York Times), a `cites_source` equal to the source, an analysis piece, a two-source story with a dollar figure |
| `2026-11-15-science-and-sport.json` | Five stories: two journal citations, sport results with ordinals, a journalist's opinion |
| `2026-11-15-thin-day.json` | Three stories, so a short episode: large dollar figures, a forward-looking Bloomberg report, an analyst's argument |

Change them deliberately: the checks are invariants, so a new payload needs no
expected output, but `test_frozen_payloads_cover_what_the_checks_check` keeps
the set covering every attribution rule.

`frozen/replies/` holds, per payload, every live reply `compose` got on the
recording run (script call, any regeneration, the judge), unedited, with token
counts and a hash of each prompt. Nothing else from the request is kept. They
go stale whenever what is sent changes; re-record them with
`EARBRIEF_RECORD_REPLIES=1 uv run pytest -m script_regression`, or
`scripts/record-replies.sh --missing-only` to keep every reply the new prompts still match
(in order) and pay only for the calls that changed.
