"""Podcast subscriptions from an OPML export, as statements to seed from (design 9.0, point 4).

Every podcast app exports its subscriptions as OPML: one ``<outline>`` per show,
sometimes nested under a folder outline, with the show's name in ``text`` or
``title`` and, in some apps, its blurb in ``description``. The shows a listener
already chose are a strong cold-start signal, so setup embeds each one's title
and description beside the typed interest statements and folds them into the
same seed vector (:func:`earbrief.profile.build_seed`) rather than a second one.

The file comes from an upload, so it is parsed defensively: a DOCTYPE is
refused outright, by a byte search before parsing and then by the parser's own
doctype event for any encoding the search misses (EAR-B57, decision 0037), and
the shows and their descriptions are capped so one export cannot blow the setup
token budget.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

#: The largest upload read. Real exports are a few kilobytes per hundred shows.
MAX_OPML_BYTES = 1_000_000
#: Shows embedded from one export. The rest are dropped, in file order.
MAX_SHOWS = 100
#: Characters of a show's description kept: enough to say what it is about.
MAX_DESCRIPTION = 300

#: "<!DOCTYPE" as ASCII-compatible and UTF-16 (either order) bytes. Searched before parsing, so
#: nothing in such a file is expanded: the parser's doctype event alone takes effect only after
#: expat has parsed what it had buffered (EAR-B57).
_DOCTYPE = re.compile(
    b"|".join(re.escape("<!DOCTYPE".encode(c)) for c in ("ascii", "utf-16-le", "utf-16-be")),
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^>]*>")
_SPACE = re.compile(r"\s+")


class OPMLError(ValueError):
    """The upload is not an OPML file this can read."""


class _NoDoctype(ET.TreeBuilder):
    """A tree builder that stops the parse at a DOCTYPE, whatever the file's encoding."""

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise OPMLError("a DOCTYPE is not allowed")


@dataclass(frozen=True)
class Show:
    title: str
    description: str = ""

    @property
    def statement(self) -> str:
        """What gets embedded: the title, and the description when there is one."""
        return f"{self.title}: {self.description}" if self.description else self.title


def _clean(value: str | None) -> str:
    """Plain text on one line: tags stripped, entities decoded, whitespace collapsed."""
    if not value:
        return ""
    return _SPACE.sub(" ", html.unescape(_TAG.sub(" ", value))).strip()


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    cut = value[:limit].rsplit(" ", 1)[0] or value[:limit]
    return cut.rstrip(" ,;:.") + "…"


def parse(data: bytes) -> list[Show]:
    """The shows in an OPML export, deduplicated by title, at most :data:`MAX_SHOWS`.

    A show is an outline with a feed (``xmlUrl``) or, failing that, a leaf
    outline with a name; folder outlines only group them. Raises
    :class:`OPMLError` for anything that is not OPML.
    """
    if len(data) > MAX_OPML_BYTES:
        raise OPMLError("the file is too large to be a subscription export")
    if _DOCTYPE.search(data):
        raise OPMLError("a DOCTYPE is not allowed")
    try:
        root = ET.fromstring(data, parser=ET.XMLParser(target=_NoDoctype()))
    except OPMLError:
        raise  # a ValueError too: not to be reworded as "not XML" below
    except (ET.ParseError, LookupError, ValueError) as exc:
        # LookupError is a declared encoding nobody knows, ValueError one this parser cannot
        # read (Shift JIS, GBK and other multi-byte ones).
        raise OPMLError(f"not XML: {exc}") from exc
    if root.tag.casefold() != "opml" or (body := root.find("body")) is None:
        raise OPMLError("not an OPML document")

    shows: list[Show] = []
    seen: set[str] = set()
    for outline in body.iter("outline"):
        is_feed = bool(outline.get("xmlUrl") or outline.get("xmlurl"))
        if not is_feed and (len(outline) or outline.get("type", "rss") != "rss"):
            continue
        title = _clean(outline.get("title") or outline.get("text"))
        if not title or title.casefold() in seen:
            continue
        seen.add(title.casefold())
        description = _truncate(_clean(outline.get("description")), MAX_DESCRIPTION)
        shows.append(Show(title, description))
        if len(shows) == MAX_SHOWS:
            break
    return shows


def statements(shows: list[Show]) -> list[str]:
    return [show.statement for show in shows]
