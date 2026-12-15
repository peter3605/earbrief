# Spec: sources and why, per story segment (EAR-B30)

Decision: `docs/decisions/0020-why-this-story.md`. Part **B30a**: server, API and web. Part
**B30b**: the iOS view, which waits on B28b.

## Recording the terms (`rank.py`, `candidates.py`, `script.py`)

- `rank.py` gains a way to get each candidate's weighted terms. One possibility is
  `score_terms(candidate, profile, weights, ...) -> dict[str, float]`, with keys `similarity`,
  `importance`, `recency`, `trust`, `corroboration` and `follow_up`, plus the rules adjustment
  under `rules`.
- `score()` must equal `sum(terms) + rules` for every input, and it must use the same code path so
  the two cannot drift. Existing ranking tests pass unchanged: same scores, same picks, same order.
- With no profile, `Weights.without_similarity()` applies as today, and `similarity` is 0.
- The selection's result gives the terms for each picked story, and the independent-source count
  ranking used for it (the visible-members count from `script._as_listener_sees`).
- `candidates.entries()` puts them in `detail` on `picked` and `exploration` rows only:

  ```json
  {"terms": {"similarity": 0.21, "importance": 0.12, "recency": 0.09, "trust": 0.12,
             "corroboration": 0.05, "follow_up": 0.0},
   "rules": 0.0, "sources": 2}
  ```

  - Numbers are rounded to 4 places.
  - Other outcomes' `detail` is unchanged.
  - A rerun rewrites the rows as today (EI-6).
- `candidates.write` stays best-effort (EI-11): if building `detail` fails, the episode still
  publishes.

## Service `src/earbrief/why.py`

- `segment_why(conn, *, listener_id, episode_id) -> dict[int, Why]`, keyed by `segment_id`, for
  the story segments of that listener's episode. An episode that is not theirs gives `{}`.
- `@dataclass(frozen=True) Why`:
  - `outlets: list[Outlet(name, url)]`;
  - `independent_sources: int`;
  - `exploration: bool`;
  - `reasons: list[str]`;
  - `recorded: bool`.
- **Outlets.** The story's member items (`story_items`) this listener can see. Use the same rule
  as ranking (`script._VISIBLE_MEMBERS` or a shared helper, not a copy), so another listener's
  private newsletter items never appear (EI-4).
  - Each item gives the source's `publisher` or else its `name`, and `raw_items.url`.
  - Deduplicate by publisher, keeping the item with the latest `published_at`.
  - The segment's own item (`segments.item_id`, or the canonical item) comes first; the rest are
    by name.
  - Only `http` and `https` URLs are kept. An outlet whose URL is anything else is listed without
    a link.
- **independent_sources.** `detail.sources` when recorded, else the count of distinct outlet
  keys among the visible members (`cluster.outlet_key`).
- **exploration** comes from `segments.was_exploration`.
- **reasons.** These are sentences, in order:
  1. If exploration: "An exploration pick: a topic outside your usual mix, to learn whether you
     like it."
  2. From `detail.terms`, the two largest terms above 0.02, largest first. Ties break in the order
     the list below gives:
     - `similarity`: "It matches the topics you follow."
     - `importance`: "It's one of the bigger stories of the day."
     - `recency`: "It's recent news."
     - `corroboration`: "{n} independent outlets reported it." (n is `independent_sources`; this
       term counts only when n is 2 or more)
     - `trust`: "It comes from outlets with a strong track record."
     - `follow_up`: "It follows up a story you rated up."
  3. If `detail.rules` > 0: "It matches a rule you set."
  - With no terms recorded: `recorded = False`, and `reasons` holds only the exploration sentence,
    if any.
  - The sentences are constants in `why.py`, and the tests use them.
- One query per call for the outcomes and one for the outlets, not one per segment.

## JSON API

- `SegmentOut` in `GET /api/v1/episodes/{id}` gains a `why` object, or null for a non-story
  chapter: `{"outlets": [{"name": str, "url": str|null}], "independent_sources": int,
  "exploration": bool, "reasons": [str], "recorded": bool}`.
- The existing `source` field stays as it is.
- `get_episode` computes `why` by calling `segment_why` after `episode_segments` (its 404 check).
  `episodes.episode_segments` and `SegmentView` do not carry `why`, so `listen_events.ingest`
  never computes it (B30a fix round 1).
- `docs/api/openapi.json` is regenerated and the schema test passes. `docs/specs/api.md`: the
  orchestrator updates the line that says "EAR-B30 adds".

## Web

- `_player.html`, used by `/listen/{id}` and `/account`: each story chapter gets a
  `<details><summary>Sources and why</summary>…</details>` holding:
  - the reasons as a list;
  - "Backed by N independent sources"; "Backed by 1 source" for one; no line at all for 0 (the
    same words as the iOS `sourcesLine`; clarified for EAR-B30c);
  - the outlets as links with `rel="noopener noreferrer"`. An outlet with no URL is plain text.
  - When nothing is recorded, "The reasons weren't recorded for this episode."
- Feed and item text is escaped by Jinja autoescape; no `|safe`.
- No JavaScript, and the existing layout and design-system classes stay.
- Access is unchanged: the same `feedback_guard` rules. A wrong or missing token, or another
  listener's episode, gets 404.

## Tests (B30a)

- **Terms:**
  - `score == sum(terms) + rules` on varied candidates, including with no profile and with a rule;
  - the existing rank tests pass unchanged;
  - picked and exploration rows carry `detail.terms` and `sources`;
  - other outcomes don't;
  - a rerun rewrites them.
- **`segment_why`:**
  - the outlets of a two-outlet story, with the segment's own item first;
  - a private newsletter item of another listener never appears (EI-4);
  - a `javascript:` URL is dropped to plain text;
  - the reasons for a known `detail`, including tie order, the 0.02 floor, corroboration below 2,
    exploration first and the rules sentence;
  - an old episode with no `detail` gives `recorded = False`;
  - another listener's episode gives `{}`.
- **API:**
  - `why` is present on story segments and null on the open and close;
  - another listener's episode is 404.
- **Web:**
  - `/listen/{id}` with the right token shows the outlets and reasons;
  - with no token and no session, or another listener's token, it is 404;
  - a feed title containing `<script>` is escaped;
  - the same block appears on `/account`.

## B30b: iOS (written 2026-12-09)

Built on B28b's player (`docs/specs/listen-events.md`, "B28b: the iOS player").

- **Model.** `ios/Earbrief/API/Models.swift` gains `SegmentWhy` (`outlets: [WhyOutlet]`,
  `independentSources: Int`, `exploration: Bool`, `reasons: [String]`, `recorded: Bool`) and
  `WhyOutlet` (`name: String`, `url: String?`), with snake_case keys mapped. `Segment` gains
  `why: SegmentWhy?`, decoded with `decodeIfPresent`: a null **or missing** `why` is nil, so cached
  or older replies still decode.
- **Text, pure and unit-tested.** A `WhyContent` struct built from a `SegmentWhy` holds what the
  sheet shows, with the same words as the web block:
  - `reasons`: the server's sentences in order, unchanged (the app never writes its own reasons);
  - `notRecorded`: "The reasons weren't recorded for this episode." when `recorded` is false, else
    nil (shown after any reasons, as on the web);
  - `sourcesLine`: "Backed by N independent sources", "Backed by 1 source" for one, nil for 0;
  - `outlets`: name plus a `URL?` that is non-nil only for an absolute `http`/`https` URL with a
    host. Anything else is shown as plain text with no link.
- **Where it shows.** In `PlayerView`, each chapter row whose segment has a non-nil `why` gets a
  button (SF Symbol `info.circle`, accessibility label "Sources and why: <chapter title>"). Tapping
  the row itself still jumps to the chapter, as today. The button opens a sheet, `SegmentWhyView`.
  It has the chapter title, a "Why it was picked" section (reasons, then `notRecorded`), the
  sources line, and a "Sources" section listing outlets (a `Link` when there is a URL, plain `Text`
  otherwise), plus a Done button. Rows with a nil `why` (open, close, non-story chapters) have no
  button.
- Opening the sheet does not pause playback, and it sends no listen event and no network call: the
  data is already in the episode reply.
- Nothing logs an outlet URL, a reason or the episode (EI-8 habit). There is no new dependency, and
  views are not unit-tested beyond `WhyContent`.
- **Tests (B30b):**
  - decoding a segment with `why`, with `why: null` and with no `why` key;
  - `WhyContent` for: two outlets with links; a `javascript:` URL and a null URL (no link); counts
    0, 1 and 3; `recorded = false`, with and without the exploration reason;
  - `PlayerModel` or the view's data source shows that only segments with `why` offer the button
    (a pure check such as `model.hasWhy(chapter:)`).
  - On a device (after merge): the sheet opens from the button, links open in Safari, VoiceOver
    reads the label, and playback carries on.
