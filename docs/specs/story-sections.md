# Spec: each story's section, for pages and the app (EAR-B42)

The spoken label (`docs/specs/episode-structure.md`) is chosen when the script is written and is not
stored. This works the same section out again for display. Nothing here changes what is spoken.

## Config

`config/sections.yaml` gains a `display` mapping, from each section name used under `sections:` to a
stable key and a short label:

| Section | key | label |
|---|---|---|
| world news | `world` | World |
| politics | `politics` | Politics |
| local news | `local` | Local |
| science and health | `science` | Science |
| sports | `sports` | Sports |
| tech | `tech` | Tech |
| business | `business` | Business |

- `default` ("the news") has no entry: an unmapped topic has **no** section, so `null`.
- Keys are a public contract: `[a-z]+`, never renamed. CSS has colours for `world`, `business`,
  `tech`, `science` and `sports`; any other key is neutral. A client treats a key it does not know as
  neutral.
- `sections.parse` reads it. A document without `display` still parses (empty map); a malformed one
  raises `ValueError`, as for the rest of the file.
- `@dataclass(frozen=True) SectionTag(key, label)`; `Sections.tag(topic: str | None) -> SectionTag |
  None`: the topic's section's display entry, None for no topic, an unmapped topic, or a section
  with no entry.
- A test fails if a section in the real file lacks an entry, or two sections share a key.

## Which item

The item the listener heard: `COALESCE(segments.item_id, stories.canonical_item_id)`, and its
source's `topics[1]`, as `script.py` reads it. The item must pass `script.VISIBLE_RAW_ITEM` for this
listener; otherwise the section is null (EI-4: an old segment with no `item_id` whose story's
canonical item is another listener's newsletter says nothing about it).

## Service: `episodes.py`

- `story_sections(conn, *, listener_id, episode_ids) -> dict[int, SectionTag]`, keyed by segment id,
  for story segments of that listener's own episodes; other episodes' ids give nothing. One query
  whatever the count. A segment with no section is absent.
- `SegmentView` gains `section: SectionTag | None`. `episode_segments` fills it.
  `listen_events.ingest` also calls `episode_segments`; it may pay this one query, no more.
- `EpisodeSummary` gains `stories: list[StoryLength] | None`, with
  `StoryLength(section: SectionTag | None, duration_s: float)`: the story chapters in order.
  `duration_s` equals `end_s - start_s` of the same chapter in the detail, using the same
  `publish.chapters` rule and not a copy of it. None when the episode has no timed story segment.
  `list_episodes` makes a fixed number of queries for 50 episodes, not one per episode.
- If `sections.yaml` cannot be read, the answer is null sections and one logged line without
  content, never a failed page or reply (EI-11).

## Web and API

- `player_context`'s chapters gain `section` (`SectionTag` or None). No template shows it yet; the
  page stories use it.
- `SectionOut {"key": str, "label": str}`.
- `GET /api/v1/episodes/{id}`: each segment gains `section: SectionOut | null` (null on the open,
  close and local segments).
- `GET /api/v1/episodes`: each episode gains
  `stories: [{"section": SectionOut | null, "duration_s": number}] | null`.
- Both are optional in the schema (default null), so apps already installed and cached replies work.
  The list-only field does not appear in the detail reply. `docs/api/openapi.json` is regenerated.
- iOS: no view or model change here. Installed clients ignore the new keys.
