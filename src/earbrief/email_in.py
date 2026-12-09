"""Stage 1, the email half: forwarded newsletters into ``raw_items``.

Design section 7: newsletters forwarded to a dedicated address are parsed by a
webhook into ``raw_items`` under an ``email`` source. The path is

    sender -> Cloudflare Email Routing (one unguessable address on peterho.dev)
           -> the Worker in ``email-worker/`` (drops every sender not on its
              allowlist, caps the size)
           -> ``POST /email-in`` on the web app, the raw RFC 822 message as the
              body, ``Authorization: Bearer <EMAIL_IN_SECRET>``
           -> :func:`parse_message` and :func:`store` here.

One message is one ``raw_items`` row. Splitting a newsletter into its stories is
not done here: the row keeps the whole text, and stage 2 reads the start of it.

Which source a message lands under is configuration, not the message's say:
the webhook writes only to an ``email`` source that ``config/sources.yaml``
already lists and that is enabled (design section 3, "allowlist only"). The
newsletter's own sender is recorded as the row's ``author``.

It never follows a link in the message. A "view in browser" link, when there is
one, becomes the row's ``url`` so the episode notes can point at it, and nothing
fetches it (section 7, no scraping). Without one the url is the message's
``mid:`` URI (RFC 2392), which names the message without pretending to be a page.

``raw_items`` stays append-only: a message delivered twice (same Message-ID)
inserts nothing the second time, through ingest's own ``ON CONFLICT DO
NOTHING`` insert.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

from sqlalchemy import Connection, text

from earbrief.ingest import FeedItem, _store_items, content_hash
from earbrief.listeners import PRIMARY

#: The largest message the webhook accepts. Newsletters are tens of kilobytes;
#: the Worker refuses anything bigger before it is posted.
MAX_EMAIL_BYTES = 5_000_000

#: The most body text kept per row. Stage 2 reads far less than this
#: (``normalize.MAX_BODY_CHARS``); the rest is there for replay and for a later
#: story that splits a newsletter into items.
MAX_BODY_CHARS = 100_000

#: The ``sources.name`` the webhook writes under unless ``EMAIL_IN_SOURCE``
#: says otherwise. It must be an enabled ``email`` row.
DEFAULT_SOURCE = "Forwarded newsletters"


class EmailInError(Exception):
    """The message cannot be turned into a row."""


class NoEmailSourceError(EmailInError):
    """No enabled ``email`` source by the configured name."""


# ── Parsing ─────────────────────────────────────────────────────────────────

_FWD_PREFIX = re.compile(r"^\s*(?:(?:fwd?|fw)\s*:\s*|\[fwd?:\s*)+", re.IGNORECASE)

# The line a mail client puts above a forwarded message's headers: Gmail,
# Apple Mail, Outlook, and Thunderbird's "-------- Forwarded Message --------".
_FORWARD_MARKER = re.compile(
    r"^[ \t>]*(?:-+ ?Forwarded message ?-+|Begin forwarded message:|-+ ?Original Message ?-+)"
    r"[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_HEADER_LINE = re.compile(r"^[ \t>]*(From|Date|Sent|Subject|To|Cc|Reply-To):[ \t]*(.*)$", re.I)

_VIEW_ONLINE = re.compile(
    r"\b(?:view|read|open)\b.{0,20}\b(?:in (?:your |a |the )?browser|online|on (?:the )?web)\b",
    re.IGNORECASE,
)

_BLOCK_TAGS = frozenset(
    {
        "p", "div", "br", "tr", "li", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5",
        "h6", "blockquote", "section", "article", "header", "footer", "hr",
    }
)  # fmt: skip
_SKIP_TAGS = frozenset({"script", "style", "head", "title"})


class _HTMLText(HTMLParser):
    """HTML reduced to readable text, plus every link with its anchor text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._skip = 0
        self._href: str | None = None
        self._anchor: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag == "a":
            self._href = dict(attrs).get("href")
            self._anchor = []

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._anchor).split())))
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self.parts.append(data)
        if self._href is not None:
            self._anchor.append(data)

    def text(self) -> str:
        return "".join(self.parts)


def _tidy(value: str) -> str:
    """Collapse runs of spaces within lines and of blank lines between them."""
    lines = [" ".join(line.split()) for line in value.replace("\r", "").split("\n")]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def html_to_text(html: str) -> tuple[str, list[tuple[str, str]]]:
    """The text of an HTML body and its ``(href, anchor text)`` links."""
    parser = _HTMLText()
    parser.feed(html)
    parser.close()
    return _tidy(parser.text()), parser.links


def view_online_link(links: list[tuple[str, str]]) -> str | None:
    """The newsletter's own "view in browser" link, if it has one."""
    for href, anchor in links:
        if href.startswith("https://") and _VIEW_ONLINE.search(anchor):
            return href
    return None


@dataclass(frozen=True)
class _Forwarded:
    """What a manual forward's quoted header block says about the original."""

    sender: str | None
    subject: str | None
    date: datetime | None
    body: str


def _split_forward(body: str) -> _Forwarded | None:
    """The original message inside a manual forward, or None if it is not one.

    The forwarder's own note above the marker is dropped; the quoted header
    block below it names the newsletter, and the rest is the newsletter.
    """
    match = _FORWARD_MARKER.search(body)
    if match is None:
        return None
    lines = body[match.end() :].lstrip("\n").split("\n")
    headers: dict[str, str] = {}
    index = 0
    while index < len(lines):
        header = _HEADER_LINE.match(lines[index])
        if header is None:
            if lines[index].strip() or headers:
                break
        else:
            headers.setdefault(header.group(1).lower(), header.group(2).strip())
        index += 1
    if not headers:
        return None
    raw_date = headers.get("date") or headers.get("sent")
    return _Forwarded(
        sender=headers.get("from"),
        subject=headers.get("subject"),
        date=_parse_date(raw_date),
        body=_tidy("\n".join(lines[index:])),
    )


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        # Gmail's "Sat, Nov 14, 2026 at 6:02 AM" carries no zone, and a guessed
        # one would be worse than falling back to the forward's own Date.
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _display_sender(value: str | None) -> str | None:
    """``"Morning Brew <crew@morningbrew.com>"`` -> ``Morning Brew``."""
    if not value:
        return None
    pairs = getaddresses([value])
    if not pairs:
        return value.strip() or None
    name, address = pairs[0]
    return (name or address or value).strip() or None


def _clean_subject(subject: str | None) -> str:
    return _FWD_PREFIX.sub("", subject or "").strip()


def _bodies(message: EmailMessage) -> tuple[str, list[tuple[str, str]]]:
    """The message's text (plain preferred) and the HTML part's links."""
    links: list[tuple[str, str]] = []
    html_text = ""
    html_part = message.get_body(preferencelist=("html",))
    if html_part is not None:
        html_text, links = html_to_text(html_part.get_content())
    plain_part = message.get_body(preferencelist=("plain",))
    plain = _tidy(plain_part.get_content()) if plain_part is not None else ""
    return plain or html_text, links


def parse_message(raw: bytes) -> FeedItem:
    """One forwarded newsletter as the ``raw_items`` row it becomes.

    Handles both ways a newsletter arrives: auto-forwarded (a mail rule or a
    Gmail forwarding address; the headers are the newsletter's own) and
    forwarded by hand (the headers are the forwarder's, and the newsletter's
    are quoted in the body under a "Forwarded message" line).
    """
    if not raw.strip():
        raise EmailInError("empty message")
    message = email.message_from_bytes(raw, policy=email.policy.default)
    assert isinstance(message, EmailMessage)

    body, links = _bodies(message)
    forwarded = _split_forward(body)

    subject = _clean_subject(forwarded.subject if forwarded else None) or _clean_subject(
        str(message.get("subject") or "")
    )
    sender = _display_sender(forwarded.sender if forwarded else None) or _display_sender(
        str(message.get("from") or "")
    )
    text_body = (forwarded.body if forwarded else body)[:MAX_BODY_CHARS] or None
    published_at = (forwarded.date if forwarded else None) or _parse_date(
        str(message.get("date") or "")
    )
    if not subject and not text_body:
        raise EmailInError("the message has neither a subject nor a body")
    title = subject or f"Newsletter from {sender or 'an unknown sender'}"

    message_id = str(message.get("message-id") or "").strip().strip("<>").strip()
    # No Message-ID is rare and against RFC 5322, but the bytes still name the
    # message: the same delivery twice still inserts once.
    external_id = (
        f"mid:{message_id}" if message_id else "urn:sha256:" + hashlib.sha256(raw).hexdigest()
    )
    url = view_online_link(links) or external_id

    return FeedItem(
        external_id=external_id,
        url=url,
        raw_title=title,
        raw_body=text_body,
        author=sender,
        published_at=published_at,
        content_hash=content_hash(title, text_body, url),
    )


# ── The database side ───────────────────────────────────────────────────────

_EMAIL_SOURCE = text("""
    SELECT id FROM sources WHERE name = :name AND kind = 'email' AND enabled
""")

# last_ok_at is "when this source last gave us something", which the admin page
# shows for every source; an email source has no fetch to record it otherwise.
_RECORD_DELIVERY = text("""
    UPDATE sources SET last_ok_at = now(), fail_count = 0 WHERE id = :source_id
""")

_ROW_ID = text("""
    SELECT id FROM raw_items WHERE source_id = :source_id AND external_id = :external_id
""")


@dataclass(frozen=True)
class Stored:
    raw_item_id: int
    #: False when the same message had already been stored.
    inserted: bool


def store(conn: Connection, item: FeedItem, *, source_name: str = DEFAULT_SOURCE) -> Stored:
    """Insert ``item`` under the named email source; a repeat inserts nothing."""
    source_id = conn.execute(_EMAIL_SOURCE, {"name": source_name}).scalar()
    if source_id is None:
        raise NoEmailSourceError(f"no enabled email source named {source_name!r}")
    # Nothing records who forwarded a message and only the primary's address may, so
    # every email item is the primary listener's (EAR-50, docs/specs/private-items.md).
    inserted = _store_items(conn, source_id, [item], listener_id=PRIMARY) == 1
    conn.execute(_RECORD_DELIVERY, {"source_id": source_id})
    raw_item_id = conn.execute(
        _ROW_ID, {"source_id": source_id, "external_id": item.external_id}
    ).scalar_one()
    return Stored(raw_item_id=raw_item_id, inserted=inserted)
