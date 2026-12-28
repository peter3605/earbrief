"""The topic catalog: ``config/topics.yaml``, validated and synced into ``topics``.

A listener picks topics from this catalog (onboarding, EAR-58; account pages, EAR-60). The
credibility model decides what each topic is worth offering: a topic needs at least two
independent outlets, counted by publisher (docs/decisions/0001), or it is ``beta`` with one
primary source that can carry a story alone (design section 3 rule 3, section 18.4). Neither a
forwarded newsletter nor a ``primary_only`` source (EAR-70) can be one of them, and a topic left
with too few is marked ``hidden``: it stays in the file but is offered to nobody. The loader
enforces that, so a bad file is refused at sync and not only in CI.

Nothing here filters or ranks stories. The catalog reaches ranking only through topic changes
(``topic_mix.py``, EAR-B55): names and descriptions become the vectors that nudge it, so editing
a description causes a new embedding. Contract: docs/specs/topic-catalog.md; decision:
docs/decisions/0005-topic-catalog.md. Story EAR-51.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Connection, text

from earbrief import sections
from earbrief.cluster import outlet_key
from earbrief.eligibility import SINGLE_SOURCE_MIN_TRUST
from earbrief.sources import SourceSpec, load_sources

log = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "topics.yaml"

MIN_TOPICS = 15
MAX_TOPICS = 25
KEY_PATTERN = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")  # the bandit's arm pattern (migration 0009)
REGION_PATTERN = re.compile(r"^[a-z]+$")
MAX_DESCRIPTION = 200
#: The short text on an onboarding topic card (EAR-B44).
MAX_ABOUT = 60
#: The ``local`` topic: choosing it gets a non-primary listener the traffic and weather segment.
LOCAL_TOPIC = "dc_traffic_weather"
# Topics that must carry region: dc (spec rule 8).
DC_KEYS = frozenset({"dc_local", LOCAL_TOPIC})

_REQUIRED = ("key", "name", "description", "sources")
_OPTIONAL = ("region", "beta", "local", "hidden", "about", "section")


class TopicsError(ValueError):
    """The catalog is malformed or breaks a rule. The message names the topic and the rule."""


@dataclass(frozen=True)
class Topic:
    key: str
    name: str
    description: str
    sources: tuple[str, ...]
    region: str | None = None
    beta: bool = False
    local: bool = False
    #: Too few public outlets to offer (EAR-70): kept in the file, stored as not enabled.
    hidden: bool = False
    #: Onboarding card text and colour (EAR-B44): read from the file, never stored.
    about: str | None = None
    section: str | None = None


def outlets(topic: Topic, sources: Sequence[SourceSpec]) -> set[str]:
    """The distinct publishers behind a topic's sources (decision 0001), as every listener sees
    them: a ``primary_only`` source is nobody's outlet (EAR-70)."""
    by_name = {spec.name: spec for spec in sources}
    return {
        outlet_key(by_name[name].publisher or by_name[name].name)
        for name in topic.sources
        if name in by_name and not by_name[name].primary_only
    }


def _flag(where: str, entry: dict[str, Any], field: str) -> bool:
    value = entry.get(field, False)
    if not isinstance(value, bool):
        raise TopicsError(f"{where}: {field} must be true or false, got {value!r}")
    return value


def _topic(index: int, entry: Any, by_name: dict[str, SourceSpec]) -> Topic:
    where = f"topics[{index}]"
    if not isinstance(entry, dict):
        raise TopicsError(f"{where}: expected a mapping, got {type(entry).__name__}")
    if isinstance(entry.get("key"), str):
        where = f"{where} ({entry['key']})"
    missing = [field for field in _REQUIRED if field not in entry]
    if missing:
        raise TopicsError(f"{where}: missing {', '.join(missing)}")
    unknown = sorted(set(entry) - set(_REQUIRED) - set(_OPTIONAL))
    if unknown:
        raise TopicsError(f"{where}: unknown key(s) {', '.join(unknown)}")

    key = entry["key"]
    if not isinstance(key, str) or not KEY_PATTERN.fullmatch(key):
        raise TopicsError(f"{where}: rule 1: key must be snake_case ({KEY_PATTERN.pattern})")
    name = entry["name"]
    if not isinstance(name, str) or not name.strip() or "\n" in name:
        raise TopicsError(f"{where}: name must be a non-empty one-line string")
    description = entry["description"]
    if (
        not isinstance(description, str)
        or "\n" in description.strip()
        or not 1 <= len(description.strip()) <= MAX_DESCRIPTION
    ):
        raise TopicsError(
            f"{where}: rule 2: description must be one line of 1-{MAX_DESCRIPTION} characters"
        )
    names = entry["sources"]
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise TopicsError(f"{where}: sources must be a list of source names")
    if len(set(names)) != len(names):
        raise TopicsError(f"{where}: a source is listed twice")
    region = entry.get("region")
    if region is not None and (not isinstance(region, str) or not REGION_PATTERN.fullmatch(region)):
        raise TopicsError(f"{where}: region must be a lowercase word, got {region!r}")
    beta = _flag(where, entry, "beta")
    local = _flag(where, entry, "local")
    hidden = _flag(where, entry, "hidden")
    about = entry.get("about")
    if about is not None and (
        not isinstance(about, str)
        or "\n" in about.strip()
        or not 1 <= len(about.strip()) <= MAX_ABOUT
    ):
        raise TopicsError(f"{where}: about must be one line of 1-{MAX_ABOUT} characters")
    section = entry.get("section")
    if section is not None:
        try:
            display = sections.load().display
        except (OSError, ValueError, yaml.YAMLError) as exc:
            why = " ".join(str(exc).split())
            raise TopicsError(f"{where}: config/sections.yaml cannot be read: {why}") from exc
        keys = sorted({tag.key for tag in display.values()})
        if section not in keys:
            raise TopicsError(f"{where}: section must be one of {', '.join(keys)}, got {section!r}")

    for source in names:
        spec = by_name.get(source)
        if spec is None:
            raise TopicsError(f"{where}: rule 3: {source!r} is not in the allowlist")
        if not spec.enabled:
            raise TopicsError(f"{where}: rule 3: source {source!r} is disabled")
        if spec.kind == "email":
            raise TopicsError(f"{where}: rule 3: source {source!r} is a forwarded newsletter")
        # A hidden topic is offered to nobody, so it may keep the sources it waits for.
        if spec.primary_only and not hidden:
            raise TopicsError(f"{where}: rule 3: source {source!r} is primary_only")

    topic = Topic(
        key,
        name.strip(),
        description.strip(),
        tuple(names),
        region,
        beta,
        local,
        hidden,
        about.strip() if about else None,
        section,
    )
    count = len(outlets(topic, list(by_name.values())))
    if hidden:
        if beta or local:
            raise TopicsError(f"{where}: rule 9: a hidden topic is neither beta nor local")
    elif local:
        if beta:
            raise TopicsError(f"{where}: rule 7: a local topic is not beta")
        if names:
            raise TopicsError(f"{where}: rule 7: a local topic has no sources")
        if region is None:
            raise TopicsError(f"{where}: rule 7: a local topic needs a region")
    elif beta:
        if count != 1:
            raise TopicsError(f"{where}: rule 6: a beta topic has exactly one outlet, has {count}")
        for source in names:
            spec = by_name[source]
            if spec.source_class != "primary" or spec.trust_score < SINGLE_SOURCE_MIN_TRUST:
                raise TopicsError(
                    f"{where}: rule 6: beta source {source!r} must be primary with trust "
                    f">= {SINGLE_SOURCE_MIN_TRUST}"
                )
    elif count < 2:
        raise TopicsError(f"{where}: rule 5: needs at least 2 independent outlets, has {count}")
    if key in DC_KEYS and region != "dc":
        raise TopicsError(f"{where}: rule 8: this topic must have region: dc")
    return topic


def parse_topics(data: Any, sources: Sequence[SourceSpec]) -> list[Topic]:
    """Validate a loaded catalog against the allowlist. Raises :class:`TopicsError`."""
    if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
        raise TopicsError("expected a top-level 'topics:' list")
    by_name = {spec.name: spec for spec in sources}
    topics = [_topic(index, entry, by_name) for index, entry in enumerate(data["topics"])]
    if not MIN_TOPICS <= len(topics) <= MAX_TOPICS:
        raise TopicsError(
            f"rule 1: the catalog has {len(topics)} topics; it needs {MIN_TOPICS} to {MAX_TOPICS}"
        )
    for field in ("key", "name"):
        seen: set[str] = set()
        for topic in topics:
            value = getattr(topic, field)
            if value in seen:
                raise TopicsError(f"rule 1: duplicate {field}: {value}")
            seen.add(value)
    return topics


def load_topics(
    path: Path | None = None, sources: Sequence[SourceSpec] | None = None
) -> list[Topic]:
    """Read and validate the catalog. ``sources`` defaults to the checked-in allowlist."""
    try:
        data = yaml.safe_load((path or DEFAULT_PATH).read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise TopicsError(f"not valid YAML: {exc}") from exc
    return parse_topics(data, load_sources() if sources is None else sources)


def load_best_effort(
    path: Path | None = None, sources: Sequence[SourceSpec] | None = None
) -> list[Topic] | None:
    """The catalog, or None with one log line when it is missing or invalid (EI-11)."""
    path = path or DEFAULT_PATH
    if not path.exists():
        log.info("topics: %s does not exist; catalog skipped", path)
        return None
    try:
        return load_topics(path, sources)
    except Exception as exc:
        log.warning("topics: catalog not loaded, run goes on without it: %s", exc)
        return None


# ── Syncing ─────────────────────────────────────────────────────────────────

# The WHERE makes an unchanged topic a no-op, so a second sync reports zero changes.
_UPSERT = text("""
    INSERT INTO topics AS t (key, name, description, region, beta, local, position, enabled)
    VALUES (:key, :name, :description, :region, :beta, :local, :position, :enabled)
    ON CONFLICT (key) DO UPDATE
    SET name = excluded.name, description = excluded.description, region = excluded.region,
        beta = excluded.beta, local = excluded.local, position = excluded.position,
        enabled = excluded.enabled
    WHERE (t.name, t.description, t.region, t.beta, t.local, t.position, t.enabled)
          IS DISTINCT FROM
          (excluded.name, excluded.description, excluded.region, excluded.beta,
           excluded.local, excluded.position, excluded.enabled)
    RETURNING key
""")

# Never DELETE: listener_topics (later) will point at these rows.
_DISABLE_REMOVED = text("""
    UPDATE topics SET enabled = false
    WHERE enabled AND NOT (key = ANY(:keys))
    RETURNING key
""")

# A name is unique (topics_name_key). Before the upserts, rename any row that holds a name the
# file gives to a different key (a disabled topic, a re-keyed one, or one half of a swap), so no
# statement can collide. Every such row is then rewritten by the upsert or is disabled.
_FREE_NAMES = text("""
    UPDATE topics t SET name = '(freed) ' || t.key
    WHERE t.name = ANY(:names)
      AND NOT EXISTS (
          SELECT 1 FROM unnest(CAST(:keys AS text[]), CAST(:names AS text[])) AS w(key, name)
          WHERE w.key = t.key AND w.name = t.name
      )
""")

_SOURCE_IDS = text("SELECT name, id FROM sources WHERE name = ANY(:names)")
_CURRENT_LINKS = text("SELECT source_id FROM topic_sources WHERE topic_key = :key")
_DROP_LINKS = text(
    "DELETE FROM topic_sources WHERE topic_key = :key AND source_id = ANY(:ids) RETURNING 1"
)
_ADD_LINK = text("INSERT INTO topic_sources (topic_key, source_id) VALUES (:key, :id)")


@dataclass(frozen=True)
class SyncResult:
    """What one topics sync did: topics in the file, rows changed, topics switched off."""

    loaded: int = 0
    changed: int = 0
    disabled: tuple[str, ...] = ()

    @property
    def line(self) -> str:
        return (
            f"topics: {self.loaded} loaded, {len(self.disabled)} disabled, "
            f"{self.changed} rows changed"
        )


def sync_topics(conn: Connection, topics: Sequence[Topic]) -> SyncResult:
    """Make ``topics`` and ``topic_sources`` match the catalog. Sources must be synced first."""
    if not topics:
        raise TopicsError("the catalog has no topics; refusing to disable every row")
    wanted = sorted({name for topic in topics for name in topic.sources})
    ids = dict(conn.execute(_SOURCE_IDS, {"names": wanted}).tuples().all())
    absent = [name for name in wanted if name not in ids]
    if absent:
        raise TopicsError(f"sources not in the sources table (sync them first): {absent}")

    conn.execute(_FREE_NAMES, {"keys": [t.key for t in topics], "names": [t.name for t in topics]})
    changed = 0
    for position, topic in enumerate(topics):
        row = conn.execute(
            _UPSERT,
            {
                "key": topic.key,
                "name": topic.name,
                "description": topic.description,
                "region": topic.region,
                "beta": topic.beta,
                "local": topic.local,
                "position": position,
                "enabled": not topic.hidden,
            },
        ).scalar()
        changed += row is not None
        want = {ids[name] for name in topic.sources}
        have = set(conn.execute(_CURRENT_LINKS, {"key": topic.key}).scalars())
        if have - want:
            conn.execute(_DROP_LINKS, {"key": topic.key, "ids": sorted(have - want)})
        for source_id in sorted(want - have):
            conn.execute(_ADD_LINK, {"key": topic.key, "id": source_id})
        changed += len(have ^ want)

    removed = conn.execute(_DISABLE_REMOVED, {"keys": [t.key for t in topics]}).scalars().all()
    changed += len(removed)
    return SyncResult(loaded=len(topics), changed=changed, disabled=tuple(sorted(removed)))
