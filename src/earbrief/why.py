"""Sources and why, per story segment (EAR-B30a, ``docs/specs/segment-why.md``, decision 0020).

For each story segment of a listener's episode: the outlets that reported it with links, how
many independent sources backed it, whether it was an exploration pick, and the main reasons it
was chosen in plain words. The reasons come from the weighted terms the script stage recorded in
``candidate_outcomes.detail`` (:mod:`earbrief.candidates`); nothing is recomputed, so an episode
made before they were recorded says so (``recorded = False``). Raw scores and weights never leave
this module.

Outlets are the story's members this listener can see, by the same rule ranking uses
(:data:`earbrief.script.VISIBLE_RAW_ITEM`), so another listener's private newsletter, or a
``primary_only`` source on anyone's page but the primary's (EAR-70), never appears (EI-4).
Both the JSON API and the web player call :func:`segment_why`. Nothing here logs a URL or a
reason (EI-8).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Connection, text

from earbrief import cluster
from earbrief.script import VISIBLE_RAW_ITEM

#: Terms below or at this weighted contribution are not worth a sentence.
FLOOR = 0.02
EXPLORATION_SENTENCE = (
    "An exploration pick: a topic outside your usual mix, to learn whether you like it."
)
RULE_SENTENCE = "It matches something you asked for."
#: Term sentences, in tie-break order. ``corroboration`` takes the source count.
TERM_SENTENCES: dict[str, str] = {
    "similarity": "It matches the topics you follow.",
    "importance": "It's one of the bigger stories of the day.",
    "recency": "It's recent news.",
    "corroboration": "{n} independent outlets reported it.",
    "trust": "It comes from outlets with a strong track record.",
    "follow_up": "It follows up a story you rated up.",
}


@dataclass(frozen=True)
class Outlet:
    name: str
    #: An http or https link, else None (shown as plain text).
    url: str | None


@dataclass(frozen=True)
class Why:
    outlets: list[Outlet] = field(default_factory=list)
    independent_sources: int = 0
    exploration: bool = False
    reasons: list[str] = field(default_factory=list)
    recorded: bool = False


_SEGMENTS = text("""
    SELECT s.id AS segment_id, s.story_id, s.was_exploration,
           COALESCE(s.item_id, st.canonical_item_id) AS own_item_id,
           c.detail
    FROM episodes e
    JOIN segments s ON s.episode_id = e.id AND s.kind = 'story'
    JOIN stories st ON st.id = s.story_id
    LEFT JOIN candidate_outcomes c
           ON c.listener_id = e.listener_id AND c.episode_date = e.episode_date
          AND c.story_id = s.story_id AND c.outcome IN ('picked', 'exploration')
    WHERE e.id = :episode AND e.listener_id = :listener
    ORDER BY s.position
""")

_MEMBERS = text(f"""
    SELECT si.story_id, i.id AS item_id, COALESCE(s.publisher, s.name) AS outlet,
           i.cites_source, s.name AS source,
           r.url, r.published_at
    FROM story_items si
    JOIN items i ON i.id = si.item_id
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE si.story_id = ANY(:ids) AND {VISIBLE_RAW_ITEM}
""")


def _safe_url(url: str | None) -> str | None:
    """``url`` when it is an http(s) link with a host, else None."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    return url.strip() if parts.scheme.lower() in ("http", "https") and parts.netloc else None


def _outlets(members: list[Any], own_item_id: int | None) -> list[Outlet]:
    """One outlet per publisher (its newest item), the segment's own outlet first, then by name."""
    newest: dict[str, Any] = {}
    for m in members:
        key = cluster.outlet_key(m["outlet"])
        held = newest.get(key)
        if held is None or (
            (m["published_at"] is not None)
            and (held["published_at"] is None or m["published_at"] > held["published_at"])
        ):
            newest[key] = m
    own = next((m for m in members if m["item_id"] == own_item_id), None)
    own_key = cluster.outlet_key(own["outlet"]) if own is not None else None
    ordered = sorted(newest.items(), key=lambda kv: (kv[0] != own_key, kv[1]["outlet"].casefold()))
    return [Outlet(m["outlet"], _safe_url(m["url"])) for _, m in ordered]


def _reasons(detail: dict[str, Any], exploration: bool, sources: int) -> list[str]:
    reasons = [EXPLORATION_SENTENCE] if exploration else []
    terms = detail.get("terms") or {}
    ranked = [
        (name, float(terms.get(name, 0.0)))
        for name in TERM_SENTENCES
        if float(terms.get(name, 0.0)) > FLOOR and (name != "corroboration" or sources >= 2)
    ]
    ranked.sort(key=lambda t: -t[1])  # stable: ties keep TERM_SENTENCES order
    reasons += [TERM_SENTENCES[name].format(n=sources) for name, _ in ranked[:2]]
    if float(detail.get("rules") or 0.0) > 0:
        reasons.append(RULE_SENTENCE)
    return reasons


def segment_why(conn: Connection, *, listener_id: int, episode_id: int) -> dict[int, Why]:
    """``segment_id -> Why`` for the story segments of ``listener_id``'s episode.

    An episode that is not theirs gives ``{}``. Two queries however many segments.
    """
    rows = (
        conn.execute(_SEGMENTS, {"episode": episode_id, "listener": listener_id}).mappings().all()
    )
    if not rows:
        return {}
    members: dict[int, list[Any]] = {}
    found = conn.execute(
        _MEMBERS, {"ids": sorted({r["story_id"] for r in rows}), "listener": listener_id}
    ).mappings()
    for m in found:
        members.setdefault(m["story_id"], []).append(m)
    aliases = cluster.publisher_aliases(conn)
    out: dict[int, Why] = {}
    for r in rows:
        visible = members.get(r["story_id"], [])
        detail = dict(r["detail"] or {})
        recorded = bool(detail.get("terms"))
        sources = (
            int(detail["sources"])
            if "sources" in detail
            else len(
                {
                    aliases.get(k, k)
                    for k in (cluster.outlet_key(m["cites_source"] or m["source"]) for m in visible)
                }
            )
        )
        out[r["segment_id"]] = Why(
            outlets=_outlets(visible, r["own_item_id"]),
            independent_sources=sources,
            exploration=bool(r["was_exploration"]),
            reasons=_reasons(detail, bool(r["was_exploration"]), sources)
            if recorded
            else ([EXPLORATION_SENTENCE] if r["was_exploration"] else []),
            recorded=recorded,
        )
    return out
