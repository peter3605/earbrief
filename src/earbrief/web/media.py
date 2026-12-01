"""Signed audio and chapters URLs.

Episode ids are sequential, so ``/audio/<id>.mp3`` and ``/chapters/<id>.json``
checking only that an episode is published would leave another listener's
episodes one guess away. With ``MEDIA_SIGNING_KEY`` set, each URL carries
``s``, an HMAC of the listener and episode, and the routes answer 404 without a
valid one. The signature is independent of the feed token (rotating the token
changes no URL) and never expires: podcast apps cache enclosure URLs
indefinitely, and rotating the key is the revocation lever. Unset, everything
is as before (EI-11). Design section 8 and 12; contract in
``docs/specs/media-urls.md`` (EAR-40). Shared by the feed, ``/listen`` and
later the JSON API (EAR-B26).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
from typing import Any, Literal

SIGNATURE_LENGTH = 32

MediaKind = Literal["audio", "chapters"]

_PATHS = {"audio": "/audio/{id}.mp3", "chapters": "/chapters/{id}.json"}


def media_signature(key: str, listener_id: int, episode_id: int) -> str:
    """The ``s`` value for one listener's episode: 128 bits of HMAC-SHA256."""
    message = f"media:{listener_id}:{episode_id}".encode()
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()[:SIGNATURE_LENGTH]


def signature_ok(key: str, listener_id: int, episode_id: int, given: str | None) -> bool:
    """Constant-time check of ``given`` (EI-8); a missing signature never matches."""
    if not given:
        return False
    expected = media_signature(key, listener_id, episode_id)
    return hmac.compare_digest(given.encode(), expected.encode())


def signed_media_path(config: Any, kind: MediaKind, listener_id: int, episode_id: int) -> str:
    """The path for ``kind``, with ``?s=`` when ``config.media_signing_key`` is set."""
    path = _PATHS[kind].format(id=episode_id)
    key = config.media_signing_key
    if not key:
        return path
    return f"{path}?s={media_signature(key, listener_id, episode_id)}"


_SIGNATURE_PARAM = re.compile(r"([?&])s=[^&\s]*")


class RedactSignature(logging.Filter):
    """Blank ``s=`` in a logged request line (uvicorn's access log carries the query string)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _SIGNATURE_PARAM.sub(r"\1s=REDACTED", a) if isinstance(a, str) else a
                for a in record.args
            )
        return True


def install_log_redaction() -> None:
    """Attach :class:`RedactSignature` to uvicorn's access logger, once (EI-8)."""
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactSignature) for f in access.filters):
        access.addFilter(RedactSignature())
