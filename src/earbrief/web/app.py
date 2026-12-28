"""The FastAPI application: health, the private feed, and the episode audio.

- ``GET /`` — the public product page (EAR-61, ``docs/specs/public-site.md``): what
  earbrief is, the checked-in sample episode with an inline player, why it can be
  trusted, and the waitlist form when sign-in is on. ``GET /how-it-works`` is the
  architecture write-up. Both read the sample's files and the sign-in switch,
  ``PUBLIC_BASE_URL`` (for Open Graph URLs), ``FIRST_EPISODE_JOBS`` (the
  first-episode sentence) and ``DELIVERY_BY_TIME_ZONE`` (the run's start time)
  only, all config: never the database or the
  request, so neither a token nor any listening data can reach them. The
  sample and its JSON are served from ``/static``, outside listen logging: a
  demo visitor is not the listener. :mod:`earbrief.web.sample` installs one.
- ``GET /privacy`` and ``GET /terms`` — the draft legal pages (EAR-62), public,
  rendered from templates and ``LEGAL_CONTACT_EMAIL`` only (EI-5).
- ``GET/POST /signin``, ``GET/POST /signin/confirm``, ``POST /signout`` and
  ``GET /account`` and ``GET /account/settings`` — accounts (EAR-54,
  ``docs/specs/accounts.md``). Sign-in is on
  only when the mail settings, ``LISTEN_SALT`` and ``PUBLIC_BASE_URL`` are all
  set; off, ``/signin`` says so and the rest are 404. The logic is in
  :mod:`earbrief.accounts`; the session cookie is read by one dependency,
  :func:`current_user`. No existing route accepts the cookie.
- ``GET/POST /onboarding/topics``, ``GET /onboarding/subscribe``,
  ``GET /onboarding/first-episode`` (the first-episode job's progress, JSON, EAR-59) and
  ``POST /onboarding/feed-link`` — onboarding for an unstarted listener (EAR-58,
  ``docs/specs/onboarding.md``); the logic is in :mod:`earbrief.onboarding`. The old
  ``/onboarding/about`` step only redirects (EAR-B44).
- ``GET /healthz`` — for the deploy target to probe.
- ``GET /feed.xml?t=<token>`` — RSS 2.0 with the iTunes namespace, one item per
  published episode (the latest :data:`FEED_LIMIT`). The token is the only
  access control (design section 12), so a missing or wrong token gets the
  same 404 as a path that does not exist: the feed does not admit it is there.
  An app with no token or no public base URL configured serves no feed at all
  rather than an open one or one full of wrong links. The token can be
  rotated (``python -m earbrief.admin rotate-feed-token``): the rotated-out
  one keeps working for seven days, then 404s (:mod:`earbrief.feed_tokens`).
  **The token also says whose feed it is** (EAR-B11): each listener's token
  lists only their own episodes. ``FEED_TOKEN`` is the primary listener's.
- ``GET /audio/<id>.mp3`` — the published file from ``AUDIO_DIR``, as-is
  (it starts with the ID3v2.3 tag publish wrote), with ``Range`` support.
  Audio goes through the app rather than a direct storage URL because v1's
  listen tracking (section 8) is built on seeing these requests: each one it
  serves is logged to ``listen_events`` by :mod:`earbrief.listens`, IP and user
  agent keyed-hashed with ``LISTEN_SALT``. Without the salt, audio is served
  and nothing is logged.
- ``GET /chapters/<id>.json`` — Podcasting 2.0 chapters
  (``application/json+chapters``) for a published episode, linked from its
  feed item with ``podcast:chapters``. Built from the segment rows by the same
  :func:`~earbrief.publish.chapters` that wrote the file's ID3 chapters, so
  apps that read either see the same ones.
- ``GET /admin?t=<token>`` — the companion web app's admin page: a
  server-rendered Jinja page (design section 5.1: no SPA) showing today's
  episode, in whatever state the run left it, and the sources. Guarded like
  the feed but by its own ``ADMIN_TOKEN``: a missing or wrong token is a 404,
  and with the variable unset there is no admin at all.
- ``GET /admin/metrics?t=<token>`` — the last 30 days as charts (EAR-B6):
  devices that fetched each episode, rating rate, thumbs-up share by story
  position and for exploration against baseline, grounding pass rate, cost
  against the daily cap, on-time publishing, the seed fading into the learned
  profile, the bandit arms and the latest ``pipeline_runs`` rows
  (:mod:`earbrief.metrics`). Inline SVG drawn on the server, no script. Same
  guard as ``/admin``.
- ``GET /feedback?e=<id>&t=<token>`` — the feedback page for one published
  episode (design section 8): a textarea for typed preferences, the rules
  parsed from everything typed so far with a switch each, and thumbs up/down
  per story segment. ``POST /feedback`` saves typed text, ``POST
  /feedback/rules`` switches a rule, ``POST /feedback/rate`` records a thumb.
  Plain forms that redirect back (303), no script.
- ``GET /listen/<id>?t=<token>`` — the web player for one published episode
  (EAR-B12): the audio from ``/audio/<id>.mp3``, a chapter list built by the
  same :func:`~earbrief.publish.chapters` as the feed's, that seeks the player,
  and thumbs up/down on each story chapter. ``POST /listen/<id>/rate`` records
  a thumb through the very function ``POST /feedback/rate`` uses, so both
  write ``segment_ratings`` identically. A small script posts it with
  ``fetch`` so playback is not interrupted (it asks for JSON back); without
  script the form posts and redirects back to the player. Guarded by the feed
  token, like the feedback page, and a token opens only its own episodes.
  Audio played here is logged like any other ``/audio`` request; the player
  reports no play or skip events of its own.

  **Its token is the feed's**, not the admin's. The design puts the feedback
  link in the episode notes, and the only people who see those already hold
  the feed token; the admin token must never appear in a feed. Like the feed,
  a token opens only its own listener's episodes, rules and thumbs; another
  listener's episode is a 404. Typed text is
  parsed by :mod:`earbrief.preferences` with the client ``LLM_PROVIDER``
  selects. With none configured the text is still saved, with no rules.
- ``GET /setup?t=<admin token>`` — the one-time setup conversation (design
  section 9.0): what to hear most mornings, and what not to, pre-filled from
  ``config/interests.md``. ``POST /setup`` parses the answer with the feedback
  parser, stores its rules in place of the last setup's, and seeds the profile
  vector and the bandit priors from its interest statements
  (:mod:`earbrief.profile`). An optional OPML upload of podcast subscriptions
  adds each show's title and description to the statements the seed is the
  mean of (:mod:`earbrief.opml`). Behind the **admin** token, not the feed's: it
  rewrites the profile wholesale, which a leaked feed URL must not be able to.
  It sets up the primary listener; another listener's setup is answered with
  ``python -m earbrief.admin add-listener NAME --interests FILE`` until the
  companion app has real per-listener auth. ``/admin`` and ``/admin/metrics``
  show the primary listener too.
- ``POST /email-in`` — the webhook the Cloudflare Email Worker
  (``email-worker/``) posts each forwarded newsletter to: the raw RFC 822
  message as the body, ``Authorization: Bearer <EMAIL_IN_SECRET>``. Stored as
  one ``raw_items`` row under the ``email`` source named by ``EMAIL_IN_SOURCE``
  (:mod:`earbrief.email_in`). With the secret unset, or a wrong one, it is a
  404 like every other guarded route. A message too big is 413, one with
  nothing to store is 422, and no enabled email source is 503 — any non-2xx
  makes the Worker bounce the message, so the sender hears about it.

Every URL in the feed is ``PUBLIC_BASE_URL`` plus the row's app-relative
``audio_url``, so the box's hostname lives in config, not here.
"""

from __future__ import annotations

import datetime as dt
import hmac
import json
import logging
import mimetypes
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from email.utils import format_datetime
from functools import partial
from html import escape
from pathlib import Path
from typing import Annotated, Any, TypeVar
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET

import anyio.from_thread
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool
from starlette.datastructures import Headers
from starlette.responses import MalformedRangeHeader, RangeNotSatisfiable

from earbrief import (
    __version__,
    account,
    accounts,
    delivery,
    delivery_words,
    email_in,
    episodes,
    feed_tokens,
    jobs,
    listener_report,
    listens,
    mailer,
    metrics,
    onboarding,
    opml,
    preferences,
)
from earbrief import listeners as listener_zones
from earbrief import profile as profiles
from earbrief.db import database_url
from earbrief.guards import SpendConfig
from earbrief.ingest import FeedItem
from earbrief.listeners import PRIMARY
from earbrief.llm import LLMClient, ProviderNotConfiguredError, client_from_env
from earbrief.mailer import Mailer, MailError
from earbrief.publish import (
    PublishConfig,
    chapters,
    episode_title,
    load_segments,
    story_words,
)
from earbrief.script import visible_raw_item
from earbrief.tts import DEFAULT_AUDIO_DIR
from earbrief.web import media
from earbrief.web import sample as samples
from earbrief.web.media import signed_media_path
from earbrief.why import segment_why

log = logging.getLogger(__name__)

#: How many episodes the feed lists (design section 7, stage 7).
FEED_LIMIT = 50

ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
ET.register_namespace("itunes", ITUNES_NS)
PODCAST_NS = "https://podcastindex.org/namespace/1.0"
ET.register_namespace("podcast", PODCAST_NS)

#: Podcasting 2.0 JSON chapters: the media type and the format version.
CHAPTERS_TYPE = "application/json+chapters"
CHAPTERS_VERSION = "1.2.0"


def _shell_context(request: Request) -> dict[str, object]:
    # The public header shows "Sign in" only when sign-in is on (EI-11). Config only: no database.
    return {"signin_on": request.app.state.config.signin_on}


TEMPLATES = Jinja2Templates(
    directory=Path(__file__).parent / "templates", context_processors=[_shell_context]
)

TEMPLATES.env.globals["time_zones"] = listener_zones.TIME_ZONES

_R = TypeVar("_R", bound="Response")

#: Every page or redirect that carries a token in its URL sends these.
PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    # The token is in the URL: a source link followed from the page must not
    # carry it to that site in a Referer.
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
}

_AUDIO_NAME = re.compile(r"(\d{1,18})\.mp3")
_CHAPTERS_NAME = re.compile(r"(\d{1,18})\.json")
_EPISODE_ID = re.compile(r"\d{1,18}")


DEFAULT_MAX_ACTIVE = 10


def _max_active_from_env() -> int:
    """``MAX_ACTIVE_LISTENERS``: a non-negative integer; unset or bad means 10 (EI-11)."""
    raw = os.environ.get("MAX_ACTIVE_LISTENERS")
    if raw is None or not raw.strip():
        return DEFAULT_MAX_ACTIVE
    if re.fullmatch(r"\d{1,6}", raw.strip()):
        return int(raw)
    log.warning("MAX_ACTIVE_LISTENERS is not a non-negative integer; using %s", DEFAULT_MAX_ACTIVE)
    return DEFAULT_MAX_ACTIVE


@dataclass(frozen=True)
class WebConfig:
    #: The feed's secret. ``None`` means no feed is served.
    feed_token: str | None
    #: Where listeners reach the app, e.g. ``https://earbrief.peterho.dev``.
    public_base_url: str | None
    audio_dir: Path
    #: The key IP and user agent are hashed under in ``listen_events``.
    #: ``None`` means audio requests are not logged. A secret in the platform
    #: store rather than a row in the database, so a leaked dump cannot be
    #: brute-forced back to IPv4 addresses.
    listen_salt: str | None = None
    #: The admin page's secret, separate from the feed's so a feed URL pasted
    #: into a podcast app cannot open the admin. ``None`` means no admin.
    admin_token: str | None = None
    #: The model that parses typed preferences.
    preferences_model: str = "small"
    #: The embeddings model, which must be the one normalize embeds items with:
    #: the profile is compared to their vectors.
    embed_model: str = "embed"
    #: The interests file that pre-fills the setup form.
    interests_path: Path = profiles.DEFAULT_INTERESTS_PATH
    #: The secret the email Worker authenticates with. ``None`` means no
    #: ``/email-in``.
    email_in_secret: str | None = None
    #: The ``sources.name`` forwarded newsletters are stored under.
    email_in_source: str = email_in.DEFAULT_SOURCE
    #: Signs audio and chapters URLs (EAR-40, ``web/media.py``). ``None`` means
    #: they are served and emitted unsigned, as before.
    media_signing_key: str | None = None
    #: Shown on /privacy and /terms as the address for questions and deletion
    #: requests (EAR-62). ``None`` shows a placeholder sentence; nothing else uses it.
    legal_contact_email: str | None = None
    #: Sends sign-in links (EAR-54). ``None`` turns sign-in off.
    mailer: Mailer | None = None
    #: The most active listeners plus live invites (EAR-55). 0 invites no one.
    max_active_listeners: int = DEFAULT_MAX_ACTIVE
    #: Finishing onboarding queues a first-episode job (EAR-59). Off until the timer that
    #: runs the jobs exists (``FIRST_EPISODE_JOBS=1``).
    first_episode_jobs: bool = False
    #: The ``aud`` Sign in with Apple tokens must carry (EAR-B26a). ``None`` turns the API's Apple
    #: routes off.
    apple_bundle_id: str | None = None
    #: ``DELIVERY_BY_TIME_ZONE`` as the worker reads it (EAR-B56). The web app uses it only for
    #: what it says about when an episode arrives (:mod:`earbrief.delivery_words`).
    delivery_by_time_zone: bool = False

    @classmethod
    def from_env(cls) -> WebConfig:
        return cls(
            feed_token=os.environ.get("FEED_TOKEN") or None,
            public_base_url=os.environ.get("PUBLIC_BASE_URL") or None,
            audio_dir=Path(os.environ.get("AUDIO_DIR") or DEFAULT_AUDIO_DIR),
            listen_salt=os.environ.get("LISTEN_SALT") or None,
            admin_token=os.environ.get("ADMIN_TOKEN") or None,
            preferences_model=os.environ.get("PREFERENCES_MODEL") or "small",
            embed_model=os.environ.get("EMBED_MODEL") or "embed",
            interests_path=profiles.interests_path(),
            email_in_secret=os.environ.get("EMAIL_IN_SECRET") or None,
            email_in_source=os.environ.get("EMAIL_IN_SOURCE") or email_in.DEFAULT_SOURCE,
            media_signing_key=os.environ.get("MEDIA_SIGNING_KEY") or None,
            legal_contact_email=os.environ.get("LEGAL_CONTACT_EMAIL") or None,
            mailer=mailer.from_env(),
            max_active_listeners=_max_active_from_env(),
            first_episode_jobs=os.environ.get("FIRST_EPISODE_JOBS", "").strip() == "1",
            apple_bundle_id=os.environ.get("APPLE_BUNDLE_ID", "").strip() or None,
            delivery_by_time_zone=delivery.DeliveryConfig.from_env().enabled,
        )

    @property
    def signin_on(self) -> bool:
        """Sign-in needs mail, the key that hashes rate-limit keys, and the link's host."""
        return bool(self.mailer and self.listen_salt and self.public_base_url)

    @property
    def serves_feed(self) -> bool:
        return bool(self.feed_token and self.public_base_url)

    def feed_listener(self, conn: Connection, token: str | None, now: dt.datetime) -> int | None:
        """Whose feed ``token`` opens, or None: a listener's current token, or
        a rotated-out one still inside its grace period (:mod:`earbrief.feed_tokens`)."""
        if not self.serves_feed:
            return None
        return feed_tokens.resolve(conn, token, self.feed_token, now)

    def admin_token_ok(self, token: str | None) -> bool:
        return _same_secret(token, self.admin_token)

    def feedback_listener(
        self, conn: Connection, token: str | None, now: dt.datetime
    ) -> int | None:
        # The feed's token, rotation included, but not gated on
        # PUBLIC_BASE_URL: the page builds no absolute links.
        return feed_tokens.resolve(conn, token, self.feed_token, now)

    def absolute(self, path: str) -> str:
        assert self.public_base_url is not None
        return self.public_base_url.rstrip("/") + path


#: What ``/account/mix?done=`` says. An unknown value says nothing.
MIX_MESSAGES = {
    "topics": "Saved. Your next episode takes them into account.",
    "zone": "Saved.",
    "words": "Added.",
    "no-change": (
        "Saved your words, but we couldn\u2019t turn them into a change. Try saying it another way."
    ),
    "shows": "Imported. Your next episode takes them into account.",
    "shows-known": "There was nothing new to add from that list.",
}

#: The status and alert for each ``OnboardingError`` of an import.
IMPORT_ERRORS = {
    "opml": (400, "That file isn\u2019t a podcast list we can read. Nothing was saved."),
    "no-shows": (400, "We found no podcasts in that file. Nothing was saved."),
    "unavailable": (
        503,
        "We couldn\u2019t read that right now. Nothing was saved. Try again later.",
    ),
}


def _origin_of(url: str) -> tuple[str, str, int | None] | None:
    """``(scheme, host, port)`` of a URL with the default port filled in, or None if unusable."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if not parts.scheme or not parts.hostname:
        return None
    default = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, parts.hostname.lower(), port or default


def _same_secret(given: str | None, secret: str | None) -> bool:
    """Constant-time comparison; an unset secret matches nothing."""
    if not (given and secret):
        return False
    return hmac.compare_digest(given.encode(), secret.encode())


# ── Database ───────────────────────────────────────────────────────────────


def get_conn(request: Request) -> Iterator[Connection]:
    """A read-only connection per request.

    A dependency so tests can hand the routes their rolled-back connection
    through ``app.dependency_overrides``.
    """
    engine: Engine = request.app.state.engine
    with engine.connect() as conn:
        yield conn


Conn = Annotated[Connection, Depends(get_conn)]


def _send_link(
    mailer: Mailer,
    to: str,
    body: str,
    user_id: int | None,
    subject: str = "Your Earbrief sign-in link",
) -> None:
    try:
        mailer.send(to, subject, body)
    except MailError as exc:
        log.warning("mail not sent for user %s (%s)", user_id, exc)


def signin_mail_body(link: str) -> str:
    """The sign-in email's text: the web's ``/signin`` and the API's ``/api/v1/signin-link``."""
    return (
        "Use this link to sign in to Earbrief:\n\n"
        f"{link}\n\n"
        "It works once and expires in 15 minutes. If you did not ask for it, "
        "ignore this email.\n"
    )


def request_signin_link(
    conn: Connection,
    config: WebConfig,
    raw_email: str,
    client_host: str,
    now: dt.datetime,
    background: BackgroundTasks,
) -> bool:
    """The sign-in request shared by the web ``/signin`` and ``POST /api/v1/signin-link``.

    Applies the per-address and per-client limits, then looks the address up and queues the mail.
    False means over a limit (nothing was looked up or sent); True otherwise, whether or not the
    address was valid or known, so every address gets the same answer (EI-5). The caller turns an
    invalid address into its own error. Keys are keyed hashes, never the raw value (EI-8).
    """
    assert config.listen_salt and config.mailer and config.public_base_url
    normalized = accounts.normalize_email(raw_email)
    keys = (
        ("signin_email", normalized or raw_email or "-", SIGNIN_EMAIL_LIMIT),
        ("signin_ip", client_host, SIGNIN_IP_LIMIT),
    )
    within = True
    for scope, value, limit in keys:
        key = listens.keyed_hash(config.listen_salt, value) or ""
        ok = accounts.allow(conn, scope, key, limit=limit, window=SIGNIN_WINDOW, now=now)
        within = within and ok
    if not within:
        return False
    if normalized is None:
        return True
    token = accounts.request_signin(conn, normalized, now=now)
    if token is not None:
        link = config.absolute("/signin/confirm?" + urlencode({"t": token}))
        # After the commit, off the request: every address gets the same quick answer (EI-5).
        background.add_task(
            _send_link,
            config.mailer,
            normalized,
            signin_mail_body(link),
            accounts.find_user_id(conn, normalized),
        )
    return True


def get_tx(request: Request) -> Iterator[Connection]:
    """A connection in a transaction that commits when the route returns.

    For the routes that write. Scoped to the function, not the request, so the
    commit happens and the connection is released before the response body is
    sent: an episode streams for minutes and must not hold a transaction open.
    """
    engine: Engine = request.app.state.engine
    with engine.begin() as conn:
        yield conn


Tx = Annotated[Connection, Depends(get_tx, scope="function")]


def get_transactions(request: Request) -> onboarding.Transactions:
    """Opens short transactions, for a route that must hold none across a model call (EAR-B57).

    Such a route takes this and neither ``Tx`` nor ``CurrentUser``, which hold a transaction
    until it returns. A dependency so tests can hand it their rolled-back connection.
    """
    engine: Engine = request.app.state.engine
    return engine.begin


Transactions = Annotated[onboarding.Transactions, Depends(get_transactions)]


def get_today() -> dt.date:
    """Today's episode date: UTC, as the run's ``--date`` default has it.

    A dependency so tests can pin the day.
    """
    return dt.datetime.now(dt.UTC).date()


Today = Annotated[dt.date, Depends(get_today)]


def get_now() -> dt.datetime:
    """The moment a rotated-out feed token is checked against.

    A dependency so tests can step past the grace period.
    """
    return dt.datetime.now(dt.UTC)


Now = Annotated[dt.datetime, Depends(get_now)]


def get_listener(request: Request) -> int:
    """The listener a route's token guard resolved the request's token to.

    The guard (``require_feedback_listener``) runs first, as a route dependency,
    and leaves the id on ``request.state``.
    """
    return request.state.listener_id


Listener = Annotated[int, Depends(get_listener)]

#: The session cookie (EAR-54). Always Secure: local testing goes through https.
SESSION_COOKIE = "earbrief_session"
#: Rate limits for ``POST /signin`` (docs/specs/accounts.md).
SIGNIN_EMAIL_LIMIT = 5
SIGNIN_IP_LIMIT = 20
SIGNIN_WINDOW = dt.timedelta(hours=1)
#: Rate limits for ``POST /waitlist`` (docs/specs/waitlist.md).
WAITLIST_EMAIL_LIMIT = 3
WAITLIST_IP_LIMIT = 20
#: Most waitlisted people /admin lists; the heading carries the full count.
WAITLIST_SHOWN = 200
#: Most people one ``POST /admin/invite`` may invite.
MAX_INVITE_BATCH = 100
#: Onboarding submits per user per hour: each costs a parse and an embedding (decision 0010).
ONBOARDING_LIMIT = 5
#: Rules added in your own words per user per hour: each is a model call (decision 0012).
RULES_LIMIT = 5


def _session_user(
    request: Request, conn: Connection, now: dt.datetime
) -> accounts.SessionUser | None:
    """The signed-in user for the request's session cookie, or None.

    The one place the cookie is read. The account pages (through ``current_user``) and the no-``t``
    path of ``/feedback`` and ``/listen`` (``require_feedback_listener``) use it; no feed, audio or
    admin route does (EI-4).
    """
    token = request.cookies.get(SESSION_COOKIE)
    if not token or len(token) > 200:
        return None
    return accounts.resolve_session(conn, token, kind="web", now=now)


def current_user(request: Request, conn: Tx, now: Now) -> accounts.SessionUser | None:
    """The signed-in user for the request's session cookie, or None (``_session_user``)."""
    return _session_user(request, conn, now)


CurrentUser = Annotated["accounts.SessionUser | None", Depends(current_user)]


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(accounts.SESSION_TTL.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


_PUBLISHED = text("""
    SELECT id, episode_date, audio_url, duration_ms, published_at
    FROM episodes
    WHERE listener_id = :listener AND status = 'published' AND audio_url IS NOT NULL
    ORDER BY episode_date DESC
    LIMIT :limit
""")

# In this and ``_SEGMENT_STORIES``, title and url are NULL for an item the episode's listener may
# not see (EI-4, EAR-B54).
_STORIES = text(f"""
    SELECT g.episode_id,
           CASE WHEN {visible_raw_item("e.listener_id")} THEN i.title END AS title,
           CASE WHEN {visible_raw_item("e.listener_id")} THEN r.url END AS url
    FROM segments g
    JOIN episodes e ON e.id = g.episode_id
    JOIN stories st ON st.id = g.story_id
    JOIN items i ON i.id = COALESCE(g.item_id, st.canonical_item_id)
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE g.episode_id = ANY(:ids) AND g.kind = 'story'
    ORDER BY g.episode_id, g.position
""")

_IS_PUBLISHED = text("""
    SELECT listener_id FROM episodes WHERE id = :id AND status = 'published'
""")

_PUBLISHED_DATE = text("""
    SELECT episode_date, listener_id FROM episodes WHERE id = :id AND status = 'published'
""")


_EPISODE_ON = text("""
    SELECT id, episode_date, status, audio_url, duration_ms, cost_cents, published_at
    FROM episodes
    WHERE listener_id = 1 AND episode_date = :day
""")

_SEGMENT_STORIES = text(f"""
    SELECT g.position,
           CASE WHEN {visible_raw_item("e.listener_id")} THEN i.title END AS title,
           CASE WHEN {visible_raw_item("e.listener_id")} THEN r.url END AS url
    FROM segments g
    JOIN episodes e ON e.id = g.episode_id
    JOIN stories st ON st.id = g.story_id
    JOIN items i ON i.id = COALESCE(g.item_id, st.canonical_item_id)
    JOIN raw_items r ON r.id = i.raw_item_id
    JOIN sources s ON s.id = r.source_id
    WHERE g.episode_id = :id AND g.kind = 'story'
    ORDER BY g.position
""")

_SOURCES = text("""
    SELECT id, name, kind, class, url, trust_score, enabled, last_ok_at, fail_count
    FROM sources
    ORDER BY enabled DESC, name
""")


# ── Feed ───────────────────────────────────────────────────────────────────


def _sub(parent: ET.Element, tag: str, value: str | None = None, **attrs: str) -> ET.Element:
    element = ET.SubElement(parent, tag, attrs)
    if value is not None:
        element.text = value
    return element


def _numbered(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Story rows, in order, with "Story N" for a hidden headline; its url stays None."""
    return [
        {**row, "title": row["title"] if row["title"] is not None else story_words(n)}
        for n, row in enumerate(rows, start=1)
    ]


def _description(
    stories: list[tuple[str | None, str | None]], links: list[tuple[str, str]] | None = None
) -> str:
    # Plain HTML in the item description; ElementTree escapes it, which is
    # the RSS 2.0 way to carry markup (equivalent to CDATA for readers).
    # ``links`` (label, absolute URL) open the notes: the feedback page and the
    # player, so a listener in a podcast app can reach the thumbs (EAR-37).
    lines = [
        f'<a href="{escape(url, quote=True)}">{escape(label)}</a>' for label, url in links or []
    ]
    lines += [
        f'{n}. {escape(title)} — <a href="{escape(url, quote=True)}">source</a>'
        if title is not None and url is not None
        else f"{n}. {story_words(n)}"
        for n, (title, url) in enumerate(stories, start=1)
    ]
    return "<br/>\n".join(lines) or "Today's briefing."


def build_feed(
    conn: Connection, config: WebConfig, *, listener_id: int = PRIMARY, token: str | None = None
) -> bytes:
    """The RSS document for every one of ``listener_id``'s published episodes with audio on disk.

    ``token`` is the one the request carried; the notes' feedback and player links reuse it, so
    each listener's feed (and a rotated token in its grace period) links with its own (EAR-37).
    """
    episodes = (
        conn.execute(_PUBLISHED, {"listener": listener_id, "limit": FEED_LIMIT}).mappings().all()
    )
    stories: dict[int, list[tuple[str | None, str | None]]] = {}
    if episodes:
        for row in conn.execute(_STORIES, {"ids": [e["id"] for e in episodes]}).mappings():
            stories.setdefault(row["episode_id"], []).append((row["title"], row["url"]))

    rss = ET.Element("rss", {"version": "2.0"})
    channel = _sub(rss, "channel")
    _sub(channel, "title", "earbrief")
    _sub(channel, "link", config.absolute("/"))
    _sub(channel, "description", "A private daily news briefing.")
    _sub(channel, "language", "en")
    _sub(channel, f"{{{ITUNES_NS}}}author", "earbrief")
    _sub(channel, f"{{{ITUNES_NS}}}explicit", "false")
    # Private feed: keep it out of any directory it is ever submitted to.
    _sub(channel, f"{{{ITUNES_NS}}}block", "Yes")
    if episodes and episodes[0]["published_at"] is not None:
        _sub(channel, "lastBuildDate", format_datetime(episodes[0]["published_at"]))

    publish = PublishConfig(audio_dir=config.audio_dir)
    for episode in episodes:
        path = publish.episode_path(episode["id"])
        try:
            length = path.stat().st_size
        except FileNotFoundError:
            # A published row whose file is gone would give the podcast app an
            # enclosure that 404s. Leave it out and say so.
            log.warning("episode %s is published but %s is missing", episode["id"], path)
            continue

        item = _sub(channel, "item")
        _sub(item, "title", episode_title(episode["episode_date"]))
        links = (
            [
                (
                    "Rate this episode",
                    config.absolute(f"/feedback?{urlencode({'e': episode['id'], 't': token})}"),
                ),
                ("Play in the browser", config.absolute(_listen_path(episode["id"], token))),
            ]
            if token
            else None
        )
        _sub(item, "description", _description(stories.get(episode["id"], []), links))
        _sub(item, "guid", f"earbrief-episode-{episode['id']}", isPermaLink="false")
        published_at = episode["published_at"] or dt.datetime.combine(
            episode["episode_date"], dt.time(), tzinfo=dt.UTC
        )
        _sub(item, "pubDate", format_datetime(published_at))
        _sub(
            item,
            "enclosure",
            url=config.absolute(
                signed_media_path(config, "audio", listener_id, episode["id"])
                if config.media_signing_key
                else episode["audio_url"]
            ),
            length=str(length),
            type="audio/mpeg",
        )
        if episode["duration_ms"] is not None:
            _sub(item, f"{{{ITUNES_NS}}}duration", str(round(episode["duration_ms"] / 1000)))
        _sub(
            item,
            f"{{{PODCAST_NS}}}chapters",
            url=config.absolute(signed_media_path(config, "chapters", listener_id, episode["id"])),
            type=CHAPTERS_TYPE,
        )

    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


# ── Chapters ───────────────────────────────────────────────────────────────


def build_chapters(conn: Connection, episode_id: int, episode_date: dt.date) -> dict:
    """The Podcasting 2.0 chapters document for one episode.

    Times are seconds, as the format has them. Each chapter carries its end
    too, so an app shows the same back-to-back spans as the ID3 chapters.
    """
    segments = [s for s in load_segments(conn, episode_id) if s.start_ms is not None]
    return {
        "version": CHAPTERS_VERSION,
        "title": episode_title(episode_date),
        "chapters": [
            {
                "startTime": c.start_ms / 1000,
                "endTime": c.end_ms / 1000,
                "title": c.title,
            }
            for c in chapters(segments)
        ],
    }


# ── Listen logging ─────────────────────────────────────────────────────────


def served_ranges(
    headers: Headers, response: FileResponse, size: int
) -> list[listens.ByteRange] | None:
    """The byte ranges ``response`` will send, end exclusive; ``None`` if an error.

    Decided by Starlette's own parser, the one ``FileResponse`` uses, so what
    is logged is what was served: a whole-file answer to a stale ``If-Range``
    or too many ranges is the whole file, and a range it refuses (400/416) is
    no listen at all.
    """
    header = headers.get("range")
    if_range = headers.get("if-range")
    if header is None or (if_range is not None and not response._should_use_range(if_range)):
        return [(0, size)]
    try:
        ranges = FileResponse._parse_range_header(header, size)
    except (MalformedRangeHeader, RangeNotSatisfiable):
        return None
    return ranges or [(0, size)]


def log_listen(
    conn: Connection,
    request: Request,
    *,
    episode_id: int,
    ranges: list[listens.ByteRange],
    salt: str,
) -> None:
    """Record a served request, never at the cost of serving it.

    In a savepoint: a logging failure rolls back only its own rows and is
    logged, and the listener still gets the audio.
    """
    try:
        with conn.begin_nested():
            listens.record(
                conn,
                episode_id=episode_id,
                ranges=ranges,
                range_header=request.headers.get("range"),
                ip=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
                salt=salt,
            )
    except SQLAlchemyError:
        log.exception("could not log a listen for episode %s", episode_id)


# ── Admin ──────────────────────────────────────────────────────────────────


INVITE_SUBJECT = "Your Earbrief invite"


def _waitlist_rows(conn: Connection, now: dt.datetime) -> list[dict]:
    """The waitlist for the admin page, with each person's requested topics as names."""
    names = {key: name for key, name, _ in accounts.topic_names(conn)}
    return [
        {
            "email": e.email,
            "topics": [names.get(k, k) for k in e.requested_topics],
            "joined": e.created_at,
            "invited_before": e.invited_at is not None,
        }
        for e in accounts.waitlist(conn, now=now, limit=WAITLIST_SHOWN)
    ]


def admin_context(conn: Connection, today: dt.date) -> dict:
    """What the admin page shows: today's episode (or ``None``) and the sources."""
    episode = conn.execute(_EPISODE_ON, {"day": today}).mappings().first()
    stories = (
        _numbered(conn.execute(_SEGMENT_STORIES, {"id": episode["id"]}).mappings().all())
        if episode
        else []
    )
    return {
        "today": today,
        "episode": episode,
        "title": episode_title(today),
        "stories": stories,
        "sources": conn.execute(_SOURCES).mappings().all(),
    }


# ── Feedback ───────────────────────────────────────────────────────────────

#: What the page says after a redirect, keyed by the ``m`` parameter.
FEEDBACK_MESSAGES = {
    "saved": "Saved. The changes below apply from the next episode.",
    "no-rules": "Saved, but nothing changed. Try saying what to have more or less of.",
    "unparsed": "Saved, but it could not be turned into changes right now.",
    "empty": "Nothing to save: the box was empty.",
    "too-long": f"Too long to save: keep it under {preferences.MAX_TEXT} characters.",
    "updated": "Updated.",
    "rated": "Thanks.",
}


def feedback_context(
    conn: Connection,
    episode: dict,
    token: str | None,
    message: str | None,
    *,
    listener_id: int = PRIMARY,
    now: dt.datetime | None = None,
) -> dict:
    """What the feedback page shows. ``token`` is None on a page reached by the session: no URL
    on it then carries a ``t`` (EAR-60)."""
    tags = episodes.story_sections(conn, listener_id=listener_id, episode_ids=[episode["id"]])
    now = now or dt.datetime.now(dt.UTC)
    zone = listener_zones.listener_time_zone(conn, listener_id)
    return {
        "episode": episode,
        "title": episode_title(episode["episode_date"]),
        "query": _query(episode["id"], token),
        "listen_url": _listen_path(episode["id"], token),
        "segments": [
            {**segment, "section": tags.get(segment["id"])}
            for segment in _numbered(episodes.rated_stories(conn, episode["id"]))
        ],
        "said": [(g, said_day(g.created_at, now, zone)) for g in account.rules(conn, listener_id)],
        "message": FEEDBACK_MESSAGES.get(message or ""),
    }


def rate(conn: Connection, episode_id: int, listener_id: int, segment_id: int, rating: int) -> dict:
    """Record a thumb on one story segment of ``listener_id``'s published episode.

    The one write path for thumbs on the web: ``POST /feedback/rate`` and the player's
    ``POST /listen/<id>/rate`` both call it, and it calls :func:`episodes.rate_segment`. A rating
    other than -1 or 1 is 422; another listener's episode, an unpublished one, or a segment that
    is not a story of this episode is 404. Returns the episode.
    """
    if rating not in (-1, 1):
        raise HTTPException(status_code=422)
    episode = _published_episode(conn, episode_id, listener_id)
    try:
        episodes.rate_segment(conn, episode["id"], listener_id, segment_id, rating)
    except episodes.NotFound:
        raise HTTPException(status_code=404) from None
    return episode


def _query(episode_id: int, token: str | None, **extra: str) -> str:
    """``e``, then ``t`` when the page was reached by a token, then any extras."""
    params = {"e": str(episode_id), **({"t": token} if token else {}), **extra}
    return urlencode(params)


def _feedback_redirect(episode_id: int, token: str | None, message: str) -> RedirectResponse:
    query = _query(episode_id, token, m=message)
    return RedirectResponse(f"/feedback?{query}", status_code=303, headers=PRIVATE_HEADERS)


def _published_episode(conn: Connection, episode_id: int, listener_id: int) -> dict:
    """``listener_id``'s published episode, or 404: a token opens only its own episodes."""
    try:
        return episodes.published_episode(conn, episode_id, listener_id)
    except episodes.NotFound:
        raise HTTPException(status_code=404) from None


# ── Player ─────────────────────────────────────────────────────────────────


def _listen_path(episode_id: int, token: str | None, suffix: str = "") -> str:
    return f"/listen/{episode_id}{suffix}" + (f"?{urlencode({'t': token})}" if token else "")


def _timestamp(ms: int) -> str:
    minutes, seconds = divmod(ms // 1000, 60)
    return f"{minutes}:{seconds:02d}"


def day_heading(episode_date: dt.date, today: dt.date) -> str:
    """The player's heading: the weekday for the last seven days, else the date.

    ``today`` is the date now in the listener's zone (``docs/specs/today-page.md``).
    """
    if 0 <= (today - episode_date).days <= 6:
        return f"{episode_date:%A}\u2019s episode"
    year = "" if episode_date.year == today.year else f", {episode_date.year}"
    return f"Episode for {episode_date:%B} {episode_date.day}{year}"


def said_day(said: dt.datetime, now: dt.datetime, zone: dt.tzinfo) -> str:
    """The day something was said, in the listener's zone (``docs/specs/your-mix.md``)."""
    day, today = said.astimezone(zone).date(), now.astimezone(zone).date()
    if day == today:
        return "Today"
    if day == today - dt.timedelta(days=1):
        return "Yesterday"
    year = "" if day.year == today.year else f", {day.year}"
    return f"{day:%B} {day.day}{year}"


def player_context(
    conn: Connection,
    episode: dict,
    token: str | None,
    config: WebConfig | None = None,
    listener_id: int = PRIMARY,
    *,
    now: dt.datetime | None = None,
) -> dict:
    """What the player shows: the episode's chapters, each story's with its thumb and section.

    Chapters come from :func:`~earbrief.publish.chapters`, as the feed's do, so
    the player seeks to the same spans an app shows. ``listed`` chapters (all but the open and
    the sign-off, told apart by segment kind) make the running order and the scrubber.
    """
    segments = [s for s in load_segments(conn, episode["id"]) if s.start_ms is not None]
    ratings = episodes.ratings(conn, episode["id"])
    whys = segment_why(conn, listener_id=listener_id, episode_id=episode["id"])
    tags = episodes.story_sections(conn, listener_id=listener_id, episode_ids=[episode["id"]])
    zone = listener_zones.listener_time_zone(conn, listener_id)
    today = (now or dt.datetime.now(dt.UTC)).astimezone(zone).date()
    return {
        "episode": episode,
        "heading": day_heading(episode["episode_date"], today),
        "audio_src": (
            signed_media_path(config, "audio", listener_id, episode["id"])
            if config is not None and config.media_signing_key
            else episode["audio_url"]
        ),
        "duration": _timestamp(episode["duration_ms"]) if episode["duration_ms"] else None,
        "rate_url": _listen_path(episode["id"], token, "/rate"),
        "feedback_url": f"/feedback?{_query(episode['id'], token)}",
        "chapters": [
            {
                "start_s": c.start_ms / 1000,
                "end_s": c.end_ms / 1000,
                "length": _timestamp(c.end_ms - c.start_ms),
                "listed": s.kind not in ("open", "signoff"),
                "title": c.title,
                "segment_id": s.id if s.kind == "story" else None,
                "rating": ratings.get(s.id),
                "why": whys.get(s.id) if s.kind == "story" else None,
                "section": tags.get(s.id),
            }
            for s, c in zip(segments, chapters(segments), strict=True)
        ],
    }


def _episode_id(name: str) -> int:
    """The id in a ``/listen/<id>`` path; anything else is a 404, not a 422."""
    if _EPISODE_ID.fullmatch(name) is None:
        raise HTTPException(status_code=404)
    return int(name)


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


SETUP_MESSAGES = {
    "seeded": "Saved. The profile is seeded and applies from the next episode.",
    "no-interests": "Saved the rules, but no interests came out of it; the profile is unchanged.",
    "unseeded": "Saved the rules, but the interests could not be embedded right now. Try again.",
    "unparsed": "Saved, but it could not be read right now. Nothing else changed.",
    "empty": "Nothing to save: say what you want to hear.",
    "too-long": f"Too long to save: keep it under {preferences.MAX_SETUP_TEXT} characters.",
    "bad-opml": "That file is not an OPML subscription export. Nothing was saved.",
    "no-shows": "No podcasts were found in that OPML file. Nothing was saved.",
}


def arm_signal(arm: dict) -> str:
    """What an arm has learned, in plain words: the thumbs it has had, or that it has none yet."""
    trials = arm["trials"]
    if not trials:
        return "no signal yet"
    liked = max(0, min(trials, round(arm["alpha"] - profiles.PRIORS[arm["prior"]].alpha)))
    return f"liked {liked} of {trials} {'time' if trials == 1 else 'times'}"


def setup_context(conn: Connection, config: WebConfig, token: str, message: str | None) -> dict:
    want, dont_want = profiles.default_answers(config.interests_path)
    return {
        "query": urlencode({"t": token}),
        "want": want,
        "dont_want": dont_want,
        "profile": profiles.load(conn),
        "arms": [{**arm, "signal": arm_signal(arm)} for arm in profiles.arms(conn)],
        "message": SETUP_MESSAGES.get(message or ""),
    }


def _setup_redirect(token: str, message: str) -> RedirectResponse:
    query = urlencode({"t": token, "m": message})
    return RedirectResponse(f"/setup?{query}", status_code=303, headers=PRIVATE_HEADERS)


# ── Email-in ───────────────────────────────────────────────────────────────


async def email_message(request: Request) -> FeedItem:
    """The posted message, parsed into the row it becomes.

    An async dependency so the body is read with a cap rather than buffered
    whole, while the route stays sync like the other writers and takes its
    transaction from ``get_tx``.
    """
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > email_in.MAX_EMAIL_BYTES:
            raise HTTPException(status_code=413)
    try:
        return email_in.parse_message(bytes(raw))
    except email_in.EmailInError as exc:
        log.warning("email-in: refused a message: %s", exc)
        raise HTTPException(status_code=422, detail=str(exc)) from None


EmailItem = Annotated[FeedItem, Depends(email_message)]


# ── App ────────────────────────────────────────────────────────────────────


def create_app(
    config: WebConfig | None = None,
    engine: Engine | None = None,
    llm_client: LLMClient | None = None,
) -> FastAPI:
    """Build the app.

    A factory rather than a module-level singleton so tests get a fresh
    instance with their own config. The engine is created here but connects
    lazily, so ``/healthz`` answers without a database. ``llm_client`` parses
    typed preferences; by default it is the one ``LLM_PROVIDER`` selects, and
    none if that is unset.
    """
    config = config or WebConfig.from_env()
    if llm_client is None:
        try:
            llm_client = client_from_env(preferences.RESPONDERS)
        except ProviderNotConfiguredError as exc:
            log.warning("%s Typed feedback will be saved without rules.", exc)
    if not config.serves_feed:
        log.warning("FEED_TOKEN or PUBLIC_BASE_URL is unset: /feed.xml will 404")
    if not config.listen_salt:
        log.warning("LISTEN_SALT is unset: audio requests will not be logged")
    if not config.admin_token:
        log.warning("ADMIN_TOKEN is unset: /admin will 404")
    if not config.email_in_secret:
        log.warning("EMAIL_IN_SECRET is unset: /email-in will 404")
    if not config.media_signing_key:
        log.warning("MEDIA_SIGNING_KEY is unset: audio and chapters URLs are not signed")

    media.install_log_redaction()
    # The framework's /openapi.json and /docs listed only /healthz; the API serves its own schema.
    app = FastAPI(
        title="earbrief", version=__version__, openapi_url=None, docs_url=None, redoc_url=None
    )
    app.state.config = config
    app.state.llm_client = llm_client
    app.state.engine = engine or create_engine(
        database_url(), poolclass=NullPool, hide_parameters=True
    )

    # Loaded once: the sample is part of the deploy, not something that changes
    # under a running app.
    sample = samples.load()
    if sample is None:
        log.warning("no demo sample in %s: / will say so", samples.SAMPLE_DIR)
    # The slim image has no system MIME table to tell Python what a .woff2 is.
    mimetypes.add_type("font/woff2", ".woff2")
    app.mount("/static", StaticFiles(directory=samples.STATIC_DIR, check_dir=False), name="static")

    def share_context(path: str) -> dict[str, str | None]:
        """Open Graph URLs for a public page: absolute, so only with ``PUBLIC_BASE_URL`` (EI-11)."""
        if not config.public_base_url:
            return {"og_url": None, "og_image": None}
        return {
            "og_url": config.absolute(path),
            "og_image": config.absolute("/static/og/earbrief-og.png"),
        }

    # Public (EI-5): the context is the sample, the sign-in switch and the base URL's
    # derivatives; no database and no listener data.
    @app.get("/", include_in_schema=False)
    def home(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {"sample": sample, "waitlist_on": config.signin_on, **share_context("/")},
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/how-it-works", include_in_schema=False)
    def how_it_works(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "how_it_works.html",
            {
                **share_context("/how-it-works"),
                "first_episode_jobs": config.first_episode_jobs,
                "run_start": delivery_words.run_start(config.delivery_by_time_zone),
            },
            headers={"Cache-Control": "public, max-age=3600"},
        )

    # Public and credential-free (EI-5): the context is the contact setting and nothing else.
    # Jinja autoescapes the address.
    @app.get("/privacy", include_in_schema=False)
    def privacy(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "privacy.html",
            {"contact_email": config.legal_contact_email},
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/terms", include_in_schema=False)
    def terms(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "terms.html",
            {"contact_email": config.legal_contact_email},
            headers={"Cache-Control": "public, max-age=3600"},
        )

    # ── Accounts (EAR-54) ──────────────────────────────────────────────────

    def page(request: Request, template: str, status: int = 200, **context: object) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request, template, context, status_code=status, headers=PRIVATE_HEADERS
        )

    def notice(request: Request, title: str, message: str, status: int) -> HTMLResponse:
        return page(request, "signin_notice.html", status, title=title, message=message)

    def require_same_origin(request: Request) -> None:
        """Reject a session-authenticated POST whose ``Origin`` is present and not ours.

        A second guard beside ``SameSite=Lax`` (decision 0012). No ``Origin``: allowed. No
        ``PUBLIC_BASE_URL``: no check. Token-authenticated POSTs do not call this.

        Our pages are sent with ``Referrer-Policy: no-referrer``, so a browser posts our own
        forms with ``Origin: null``. That is accepted only with ``Sec-Fetch-Site: same-origin``,
        which the browser sets and a page cannot (decision 0032).
        """
        origin = request.headers.get("origin")
        if origin is None or not config.public_base_url:
            return
        if origin == "null" and request.headers.get("sec-fetch-site") == "same-origin":
            return
        if _origin_of(origin) != _origin_of(config.public_base_url):
            raise HTTPException(status_code=403)

    session_post_guard = Depends(require_same_origin)

    def require_signin() -> None:
        if not config.signin_on:
            raise HTTPException(status_code=404)

    signin_guard = [Depends(require_signin)]

    @app.get("/signin", include_in_schema=False)
    def signin_form(request: Request) -> HTMLResponse:
        if not config.signin_on:
            return notice(request, "Sign in", "Sign-in is not open yet.", 200)
        return page(request, "signin.html", error=None)

    @app.post("/signin", include_in_schema=False, dependencies=signin_guard)
    def signin(
        request: Request,
        conn: Tx,
        now: Now,
        background: BackgroundTasks,
        email: Annotated[str, Form()] = "",
    ) -> HTMLResponse:
        assert config.listen_salt and config.mailer and config.public_base_url
        host = request.client.host if request.client else "-"
        if not request_signin_link(conn, config, email, host, now, background):
            return notice(request, "Too many attempts", "Too many attempts. Try again later.", 429)
        if accounts.normalize_email(email) is None:
            return page(request, "signin.html", 400, error="Enter a valid email address.")
        return page(request, "signin_sent.html")

    @app.get("/signin/confirm", include_in_schema=False, dependencies=signin_guard)
    def signin_confirm_form(request: Request, t: str = "") -> HTMLResponse:
        # Mail scanners fetch links, so this only shows a button (decision 0006).
        return page(request, "signin_confirm.html", token=t)

    @app.post("/signin/confirm", include_in_schema=False, dependencies=signin_guard)
    def signin_confirm(
        request: Request, conn: Tx, now: Now, t: Annotated[str, Form()] = ""
    ) -> Response:
        user_id = accounts.consume_link(conn, t, now=now) if t else None
        if user_id is None:
            return notice(
                request,
                "Link not valid",
                "This link has expired or was already used.",
                400,
            )
        # A user whose listener is not started yet goes on to onboarding (EAR-58).
        target = "/onboarding/topics" if onboarding.needs_onboarding(conn, user_id) else "/account"
        response = RedirectResponse(target, status_code=303, headers=PRIVATE_HEADERS)
        _set_session_cookie(response, accounts.create_session(conn, user_id, now=now))
        return response

    @app.post("/signout", include_in_schema=False, dependencies=signin_guard)
    def signout(request: Request, conn: Tx) -> Response:
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            accounts.end_session(conn, token)
        response = RedirectResponse("/", status_code=303, headers=PRIVATE_HEADERS)
        response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return response

    def redirect_to(request: Request, user: accounts.SessionUser, path: str) -> Response:
        response = RedirectResponse(path, status_code=303, headers=PRIVATE_HEADERS)
        if user.renewed:
            _set_session_cookie(response, request.cookies[SESSION_COOKIE])
        return response

    def started_listener(
        request: Request, conn: Connection, user: accounts.SessionUser | None
    ) -> Response | int:
        """The session user's started listener id, or the response to send instead.

        Every account page and form: no session or no listener is the 404 notice; an unstarted
        listener goes to onboarding (docs/specs/account-pages.md).
        """
        if user is None or user.listener_id is None:
            return notice(request, "Not found", "Not found.", 404)
        if not onboarding.is_started(conn, user.listener_id):
            return redirect_to(request, user, "/onboarding/topics")
        return user.listener_id

    def account_page(
        request: Request,
        user: accounts.SessionUser,
        template: str,
        status: int = 200,
        **ctx: object,
    ) -> HTMLResponse:
        response = page(request, template, status, **ctx)
        if user.renewed:
            _set_session_cookie(response, request.cookies[SESSION_COOKIE])
        return response

    @app.get("/account", include_in_schema=False, dependencies=signin_guard)
    def account_home(request: Request, conn: Tx, now: Now, user: CurrentUser) -> Response:
        if user is None:
            return notice(request, "Not found", "Not found.", 404)
        if user.listener_id is None:
            # A user with no listener has nothing to show but who they are.
            return account_page(request, user, "account.html", email=user.email)
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        summary = account.latest_episode(conn, listener)
        context: dict[str, object] = {"episode": None, "podcast_app": True}
        if summary is None:
            state = jobs.first_episode_state(conn, listener)
            context["first_message"] = jobs.message(state, config.delivery_by_time_zone)
            context["check_again"] = state in jobs.LIVE_STATES
        else:
            episode = _published_episode(conn, summary.id, listener)
            context.update(player_context(conn, episode, None, config, listener, now=now))
        return account_page(request, user, "account_episode.html", **context)

    @app.get("/account/settings", include_in_schema=False, dependencies=signin_guard)
    def account_settings(request: Request, conn: Tx, user: CurrentUser) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        return account_page(
            request,
            user,
            "account_settings.html",
            email=user.email,
            can_delete=not (user.is_admin or listener == PRIMARY),
        )

    # ── Waitlist (EAR-55) ──────────────────────────────────────────────────

    @app.get("/waitlist", include_in_schema=False, dependencies=signin_guard)
    def waitlist_form(request: Request, conn: Conn) -> HTMLResponse:
        return page(
            request,
            "waitlist.html",
            error=None,
            offered=accounts.offered_topics(conn),
            cards=onboarding.topic_cards(),
        )

    @app.post("/waitlist", include_in_schema=False, dependencies=signin_guard)
    def waitlist_join(
        request: Request,
        conn: Tx,
        now: Now,
        email: Annotated[str, Form()] = "",
        topics: Annotated[list[str] | None, Form()] = None,
    ) -> HTMLResponse:
        assert config.listen_salt
        normalized = accounts.normalize_email(email)
        # Limits first, before any lookup, and the same page whatever the email is (EI-5).
        keys = (
            ("waitlist_email", normalized or email or "-", WAITLIST_EMAIL_LIMIT),
            ("waitlist_ip", request.client.host if request.client else "-", WAITLIST_IP_LIMIT),
        )
        within = True
        for scope, value, limit in keys:
            key = listens.keyed_hash(config.listen_salt, value) or ""
            ok = accounts.allow(conn, scope, key, limit=limit, window=SIGNIN_WINDOW, now=now)
            within = within and ok
        if not within:
            return notice(request, "Too many attempts", "Too many attempts. Try again later.", 429)
        if normalized is None:
            return page(
                request,
                "waitlist.html",
                400,
                error="Enter a valid email address.",
                offered=accounts.offered_topics(conn),
                cards=onboarding.topic_cards(),
            )
        accounts.join_waitlist(conn, normalized, topics or [], now=now)
        return page(request, "waitlist_done.html")

    # ── Onboarding (EAR-58, docs/specs/onboarding.md) ──────────────────────
    # Every route works on the session user's own listener and reads no id or name from the
    # request (EI-4). The pages are rendered by ``page`` and so are ``no-store``.

    def onboarding_page(
        request: Request,
        user: accounts.SessionUser,
        template: str,
        status: int = 200,
        **ctx: object,
    ) -> HTMLResponse:
        response = page(request, template, status, **ctx)
        if user.renewed:
            _set_session_cookie(response, request.cookies[SESSION_COOKIE])
        return response

    def subscribe_page(
        request: Request, user: accounts.SessionUser, conn: Connection, token: str | None
    ) -> HTMLResponse:
        """Step 2. ``token`` is the raw token just issued, or None for the page without a URL."""
        assert user.listener_id is not None
        state = jobs.first_episode_state(conn, user.listener_id)
        feed_url = config.absolute("/feed.xml?t=" + token) if token and config.serves_feed else None
        return onboarding_page(
            request,
            user,
            "onboarding_subscribe.html",
            feed_url=feed_url,
            app_links=onboarding.app_links(feed_url) if feed_url else [],
            started_only=token is None,
            links_on=config.serves_feed,
            first_state=state,
            first_message=jobs.message(state, config.delivery_by_time_zone),
            time_zone=listener_zones.listener_time_zone(conn, user.listener_id).key,
        )

    def topics_page(
        request: Request,
        user: accounts.SessionUser,
        conn: Connection,
        checked: set[str],
        status: int = 200,
        error: str | None = None,
        want: str = "",
        time_zone: str = listener_zones.DEFAULT_TIME_ZONE,
    ) -> HTMLResponse:
        offered, regions = onboarding.topic_groups(conn)
        return onboarding_page(
            request,
            user,
            "onboarding_topics.html",
            status,
            topics=offered,
            regions=regions,
            cards=onboarding.topic_cards(),
            checked=checked,
            error=error,
            want=want,
            time_zone=time_zone,
            first_episode_jobs=config.first_episode_jobs,
            first_episode_words=delivery_words.first_episode(config.delivery_by_time_zone),
            schedule_words=delivery_words.schedule(config.delivery_by_time_zone),
        )

    def posted_zone(request: Request, missing: str = listener_zones.DEFAULT_TIME_ZONE) -> str:
        """The form's ``time_zone``: ``missing`` when the field is absent, ``""`` when empty.

        Onboarding keeps ET for a missing field (an old cached page); the account route passes
        ``""`` so a missing field is invalid and cannot move a listener's delivery time.
        FastAPI turns an empty form value into the default, so read the (cached) form itself.
        """
        form = anyio.from_thread.run(request.form)
        value = form.get("time_zone")
        return missing if value is None else str(value)

    def not_found(request: Request) -> HTMLResponse:
        return notice(request, "Not found", "Not found.", 404)

    @app.get("/onboarding/topics", include_in_schema=False, dependencies=signin_guard)
    def onboarding_topics_form(request: Request, conn: Tx, user: CurrentUser) -> Response:
        if user is None or user.listener_id is None:
            return not_found(request)
        if onboarding.is_started(conn, user.listener_id):
            return redirect_to(request, user, "/account")
        checked = onboarding.prechecked(conn, user.user_id, user.listener_id)
        return topics_page(request, user, conn, checked)

    # Sync with one async step, like POST /setup: the parse and the embeddings run on the event
    # loop, the database work in this thread, all in one transaction.
    @app.post("/onboarding/topics", include_in_schema=False, dependencies=signin_guard)
    def onboarding_topics_save(
        request: Request,
        conn: Tx,
        user: CurrentUser,
        now: Now,
        topics: Annotated[list[str] | None, Form()] = None,
        want: Annotated[str, Form()] = "",
    ) -> Response:
        assert config.listen_salt
        if user is None or user.listener_id is None:
            return not_found(request)
        listener_id = user.listener_id
        if onboarding.is_started(conn, listener_id):
            return redirect_to(request, user, "/account")
        picked = set(topics or [])
        # A missing field (an old cached page) means the default; a bad one is refused.
        zone = posted_zone(request)

        def refuse(status: int, error: str) -> HTMLResponse:
            # A zone the list lacks would select nothing, and the browser would take the first.
            shown = (
                zone if listener_zones.valid_time_zone(zone) else listener_zones.DEFAULT_TIME_ZONE
            )
            return topics_page(request, user, conn, picked, status, error, want, shown)

        if not picked & {t.key for t in onboarding.onboarding_topics(conn)}:
            return refuse(400, "Pick at least one topic.")
        if not listener_zones.valid_time_zone(zone):
            return refuse(400, "Pick a time zone from the list.")
        key = listens.keyed_hash(config.listen_salt, str(user.user_id)) or ""
        if not accounts.allow(
            conn, "onboarding", key, limit=ONBOARDING_LIMIT, window=SIGNIN_WINDOW, now=now
        ):
            return refuse(429, "Too many tries. Wait an hour and try again.")
        if onboarding.lock_listener(conn, listener_id):
            # A double submit: the first request did the work. Only a working link is owed.
            token = onboarding.finish(conn, listener_id, now=now)
        else:
            onboarding.save_topics(conn, listener_id, topics or [], now=now)
            token = onboarding.submit_about(
                conn,
                listener_id,
                want=want,
                dont_want="",
                opml_data=None,
                time_zone=zone,
                llm=llm_client,
                parse_model=config.preferences_model,
                embed_model=config.embed_model,
                first_episode_jobs=config.first_episode_jobs,
                now=now,
            )
        return subscribe_page(request, user, conn, token)

    @app.api_route(
        "/onboarding/about",
        methods=["GET", "POST"],
        include_in_schema=False,
        dependencies=signin_guard,
    )
    def onboarding_about(request: Request, conn: Tx, user: CurrentUser) -> Response:
        """The old step 2: a redirect for bookmarks and open tabs. Writes nothing."""
        if user is None or user.listener_id is None:
            return not_found(request)
        started = onboarding.is_started(conn, user.listener_id)
        return redirect_to(request, user, "/account" if started else "/onboarding/topics")

    @app.get("/onboarding/subscribe", include_in_schema=False, dependencies=signin_guard)
    def onboarding_subscribe(request: Request, conn: Tx, user: CurrentUser) -> Response:
        if user is None or user.listener_id is None:
            return not_found(request)
        if not onboarding.is_started(conn, user.listener_id):
            return redirect_to(request, user, "/onboarding/topics")
        return subscribe_page(request, user, conn, None)

    @app.get("/onboarding/first-episode", include_in_schema=False, dependencies=signin_guard)
    def onboarding_first_episode(request: Request, conn: Tx, user: CurrentUser) -> Response:
        """The session user's own first-episode state, for the subscribe page's polling script.

        No token, URL or email in it (EI-4, EI-8).
        """
        if user is None or user.listener_id is None:
            return not_found(request)
        state = jobs.first_episode_state(conn, user.listener_id)
        response = JSONResponse(
            {"state": state, "message": jobs.message(state, config.delivery_by_time_zone)},
            headers={"Cache-Control": "no-store"},
        )
        if user.renewed:
            _set_session_cookie(response, request.cookies[SESSION_COOKIE])
        return response

    @app.post("/onboarding/feed-link", include_in_schema=False, dependencies=signin_guard)
    def onboarding_feed_link(request: Request, conn: Tx, user: CurrentUser, now: Now) -> Response:
        if user is None or user.listener_id is None:
            return not_found(request)
        if not onboarding.is_started(conn, user.listener_id):
            return redirect_to(request, user, "/onboarding/topics")
        token = onboarding.finish(conn, user.listener_id, now=now)
        return subscribe_page(request, user, conn, token)

    # ── Account pages (EAR-60, docs/specs/account-pages.md) ────────────────
    # Signed-in, started listeners only; each reads and changes the session user's own listener
    # (EI-4). POSTs also pass the same-origin check. The logic is in :mod:`earbrief.account`.

    account_post = [*signin_guard, session_post_guard]

    def mix_page(
        request: Request,
        user: accounts.SessionUser,
        conn: Connection,
        listener: int,
        now: dt.datetime,
        status: int = 200,
        error: str | None = None,
        message: str | None = None,
        typed: str = "",
        checked: set[str] | None = None,
    ) -> HTMLResponse:
        """Your mix. ``typed`` and ``checked`` keep what a refused form held."""
        offered, regions = onboarding.topic_groups(conn)
        zone = listener_zones.listener_time_zone(conn, listener)
        said = [(g, said_day(g.created_at, now, zone)) for g in account.rules(conn, listener)]
        return account_page(
            request,
            user,
            "account_mix.html",
            status,
            topics=offered,
            regions=regions,
            cards=onboarding.topic_cards(),
            checked=set(onboarding.saved_keys(conn, listener)) if checked is None else checked,
            said=said,
            error=error,
            message=message,
            typed=typed,
            max_text=preferences.MAX_TEXT,
            time_zone=zone.key,
            schedule_words=delivery_words.schedule(config.delivery_by_time_zone),
        )

    @app.get("/account/mix", include_in_schema=False, dependencies=signin_guard)
    def account_mix(
        request: Request, conn: Tx, user: CurrentUser, now: Now, done: str | None = None
    ) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        return mix_page(request, user, conn, listener, now, message=MIX_MESSAGES.get(done or ""))

    @app.get("/account/topics", include_in_schema=False, dependencies=signin_guard)
    @app.get("/account/rules", include_in_schema=False, dependencies=signin_guard)
    def account_old_pages(request: Request, conn: Tx, user: CurrentUser) -> Response:
        """The pages Your mix replaced: a redirect for bookmarks and open tabs."""
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        return redirect_to(request, user, "/account/mix")

    @app.post("/account/time-zone", include_in_schema=False, dependencies=account_post)
    def account_time_zone_save(
        request: Request,
        conn: Tx,
        user: CurrentUser,
        now: Now,
    ) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        zone = posted_zone(request, missing="")
        if not listener_zones.valid_time_zone(zone):
            return mix_page(
                request,
                user,
                conn,
                listener,
                now,
                400,
                error="Pick a time zone from the list.",
            )
        listener_zones.set_time_zone(conn, listener, zone)
        return redirect_to(request, user, "/account/mix?done=zone")

    @app.post("/account/topics", include_in_schema=False, dependencies=account_post)
    def account_topics_save(
        request: Request,
        conn: Tx,
        user: CurrentUser,
        now: Now,
        topics: Annotated[list[str] | None, Form()] = None,
    ) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        try:
            onboarding.save_topics(conn, listener, topics or [], now=now)
        except onboarding.OnboardingError:
            return mix_page(
                request,
                user,
                conn,
                listener,
                now,
                400,
                error="Pick at least one topic.",
                checked=set(topics or []),
            )
        return redirect_to(request, user, "/account/mix?done=topics")

    # Sync with one async step, like POST /feedback: the model call runs on the event loop.
    @app.post("/account/rules", include_in_schema=False, dependencies=account_post)
    def account_rules_add(
        request: Request,
        conn: Tx,
        user: CurrentUser,
        now: Now,
        rules_text: Annotated[str, Form(alias="text")] = "",
    ) -> Response:
        assert config.listen_salt
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        # The limit comes first: each add is a model call (decision 0012). The key is a keyed hash.
        key = listens.keyed_hash(config.listen_salt, str(user.user_id)) or ""
        if not accounts.allow(conn, "rules", key, limit=RULES_LIMIT, window=SIGNIN_WINDOW, now=now):
            return mix_page(
                request,
                user,
                conn,
                listener,
                now,
                429,
                error="Too many tries. Wait an hour and try again.",
                typed=rules_text,
            )
        result = account.add_rules(
            conn,
            listener,
            rules_text,
            llm=llm_client,
            now=now,
            model=config.preferences_model,
        )
        if result.status == "empty":
            return mix_page(
                request, user, conn, listener, now, 400, error="Say what you want to change."
            )
        if result.status == "too-long":
            return mix_page(
                request,
                user,
                conn,
                listener,
                now,
                400,
                error=f"Too long: keep it under {preferences.MAX_TEXT} characters.",
                typed=rules_text,
            )
        done = "words" if result.rule_count else "no-change"
        return redirect_to(request, user, f"/account/mix?done={done}")

    @app.post("/account/rules/toggle", include_in_schema=False, dependencies=account_post)
    def account_rules_toggle(
        request: Request,
        conn: Tx,
        user: CurrentUser,
        preference_id: Annotated[int, Form()],
        index: Annotated[int, Form()],
        active: Annotated[bool, Form()],
    ) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        try:
            account.set_rule(conn, listener, preference_id, index, active)
        except account.NotFound:
            return notice(request, "Not found", "Not found.", 404)
        return redirect_to(request, user, "/account/mix#words")

    # Sync with one async step, like POST /account/rules: the embedding runs on the event loop.
    # No ``Tx`` or ``CurrentUser``: nothing may be open or locked during that call (EAR-B57).
    @app.post("/account/mix/shows", include_in_schema=False, dependencies=account_post)
    def account_mix_shows(
        request: Request,
        transactions: Transactions,
        now: Now,
        subscriptions: Annotated[UploadFile | None, File()] = None,
    ) -> Response:
        assert config.listen_salt
        # Committed before the import: the session's renewal and the rate-limit event.
        with transactions() as conn:
            user = _session_user(request, conn, now)
            listener = started_listener(request, conn, user)
            if isinstance(listener, Response):
                return listener
            assert user is not None
            key = listens.keyed_hash(config.listen_salt, str(user.user_id)) or ""
            allowed = accounts.allow(
                conn, "import", key, limit=RULES_LIMIT, window=SIGNIN_WINDOW, now=now
            )

        def refused(status: int, error: str) -> Response:
            with transactions() as conn:
                # The account may have been deleted since the check above.
                if not onboarding.is_started(conn, listener):
                    return notice(request, "Not found", "Not found.", 404)
                return mix_page(request, user, conn, listener, now, status, error=error)

        if not allowed:
            return refused(429, "Too many tries. Wait an hour and try again.")
        # A browser sends an unfilled file field as a part with no file name.
        if subscriptions is None or not subscriptions.filename:
            return refused(400, "Choose a file first.")
        try:
            added = onboarding.import_shows(
                transactions,
                listener,
                subscriptions.file.read(opml.MAX_OPML_BYTES + 1),
                llm=llm_client,
                embed_model=config.embed_model,
            )
        except onboarding.OnboardingError as exc:
            if exc.args[0] == "gone":
                return notice(request, "Not found", "Not found.", 404)
            return refused(*IMPORT_ERRORS[exc.args[0]])
        done = "shows" if added else "shows-known"
        return redirect_to(request, user, f"/account/mix?done={done}")

    @app.get("/account/feed", include_in_schema=False, dependencies=signin_guard)
    def account_feed(request: Request, conn: Tx, user: CurrentUser) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        return account_page(
            request, user, "account_feed.html", feed_on=config.serves_feed, feed_url=None
        )

    @app.post("/account/feed-link", include_in_schema=False, dependencies=account_post)
    def account_feed_link(request: Request, conn: Tx, user: CurrentUser, now: Now) -> Response:
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        if not config.serves_feed:
            # Feeds are off (EI-11): no link is issued and nothing changes.
            return account_page(request, user, "account_feed.html", feed_on=False, feed_url=None)
        token = account.new_feed_link(conn, listener, now=now, env_token=config.feed_token)
        feed_url = config.absolute("/feed.xml?t=" + token)
        return account_page(
            request,
            user,
            "account_feed.html",
            feed_on=True,
            feed_url=feed_url,
            app_links=onboarding.app_links(feed_url),
        )

    # ── Delete account (EAR-60b, docs/specs/account-deletion.md) ───────────

    def deletable_listener(
        request: Request, conn: Connection, user: accounts.SessionUser | None
    ) -> Response | int:
        """The listener the session user may delete, or the response to send instead.

        The admin and the primary listener's user get the 404 notice: no page, no form.
        """
        listener = started_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        if user.is_admin or listener == PRIMARY:
            return notice(request, "Not found", "Not found.", 404)
        return listener

    @app.get("/account/delete", include_in_schema=False, dependencies=signin_guard)
    def account_delete_form(request: Request, conn: Tx, user: CurrentUser) -> Response:
        listener = deletable_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        return account_page(request, user, "account_delete.html", error=None)

    @app.post("/account/delete", include_in_schema=False, dependencies=account_post)
    def account_delete(
        request: Request,
        conn: Tx,
        user: CurrentUser,
        now: Now,
        confirm: Annotated[str, Form()] = "",
    ) -> Response:
        listener = deletable_listener(request, conn, user)
        if isinstance(listener, Response):
            return listener
        assert user is not None
        if confirm.strip().lower() != "delete":
            return account_page(
                request,
                user,
                "account_delete.html",
                400,
                error="Type delete in the box to confirm.",
            )
        try:
            account.delete_account(conn, user.user_id, now=now)
        except account.CannotDelete as refused:
            if refused.reason == "admin":
                return notice(request, "Not found", "Not found.", 404)
            return account_page(
                request,
                user,
                "account_delete.html",
                409,
                error="We're making episodes right now. Try again in an hour.",
            )
        response = page(request, "account_deleted.html")
        response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return response

    from earbrief.web import api  # here: api.py imports this module's dependencies

    api.install(app)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    def require_feed(t: str | None = None) -> None:
        # No database needed to refuse an unconfigured feed or a missing token.
        if not (config.serves_feed and t):
            raise HTTPException(status_code=404)

    def require_token(request: Request, conn: Conn, now: Now, t: str | None = None) -> None:
        listener_id = config.feed_listener(conn, t, now)
        if listener_id is None:
            raise HTTPException(status_code=404)
        request.state.listener_id = listener_id

    # The token is checked by route-level dependencies, which FastAPI resolves
    # in order and before the parameters' dependencies. The first refuses an
    # unconfigured feed or a request with no token before a connection is
    # opened, so a bare probe costs nothing. Any other token needs the
    # database: rotated tokens live there (earbrief.feed_tokens), read per
    # request because the admin command cannot change this process's env.
    # The route then reuses that same connection.
    feed_guard = [Depends(require_feed), Depends(require_token)]

    @app.get("/feed.xml", include_in_schema=False, dependencies=feed_guard)
    def feed(request: Request, conn: Conn) -> Response:
        return Response(
            build_feed(
                conn, config, listener_id=request.state.listener_id, token=request.query_params["t"]
            ),
            media_type="application/rss+xml; charset=utf-8",
            headers={"Cache-Control": "private, max-age=300"},
        )

    def require_admin_token(t: str | None = None) -> None:
        if not config.admin_token_ok(t):
            raise HTTPException(status_code=404)

    # Route-level for the same reason as the feed: refuse before a connection.
    @app.get("/admin", include_in_schema=False, dependencies=[Depends(require_admin_token)])
    def admin(
        request: Request,
        conn: Conn,
        today: Today,
        now: Now,
        t: str | None = None,
        invited: Annotated[int | None, Query(ge=0, le=MAX_INVITE_BATCH)] = None,
        capped: bool = False,
    ) -> HTMLResponse:
        context = admin_context(conn, today)
        context["waitlist_on"] = config.signin_on
        if config.signin_on:
            # Reads only: the lapse rule is computed (decision 0007), so no write is needed.
            context.update(
                slots=accounts.slots(conn, cap=config.max_active_listeners, now=now),
                demand=accounts.topic_demand(conn, now=now),
                entries=_waitlist_rows(conn, now),
                waiting=accounts.waitlist_count(conn, now=now),
                shown=WAITLIST_SHOWN,
                token=t,
                invited=invited,
                capped=capped,
            )
        return TEMPLATES.TemplateResponse(request, "admin.html", context, headers=PRIVATE_HEADERS)

    @app.post(
        "/admin/invite",
        include_in_schema=False,
        dependencies=[Depends(require_admin_token), *signin_guard],
    )
    def admin_invite(
        conn: Tx,
        now: Now,
        background: BackgroundTasks,
        t: str = "",
        n: Annotated[str, Form()] = "",
    ) -> Response:
        assert config.mailer and config.public_base_url
        count = int(n) if re.fullmatch(r"\d{1,4}", n.strip()) else 0
        if not 1 <= count <= MAX_INVITE_BATCH:
            raise HTTPException(status_code=400, detail="n must be a whole number from 1 to 100")
        accounts.lapse_invites(conn, now=now)
        free = accounts.slots(conn, cap=config.max_active_listeners, now=now).free
        invites = accounts.invite_next(conn, count, cap=config.max_active_listeners, now=now)
        for invite in invites:
            link = config.absolute("/signin/confirm?" + urlencode({"t": invite.token}))
            body = (
                "You are in. Use this link to start with Earbrief:\n\n"
                f"{link}\n\n"
                "It works once and expires in 14 days. If you did not ask to join, "
                "ignore this email.\n"
            )
            background.add_task(
                _send_link, config.mailer, invite.email, body, invite.user_id, INVITE_SUBJECT
            )
        query = {"t": t, "invited": len(invites)}
        if count > free:
            query["capped"] = "1"
        return RedirectResponse(
            "/admin?" + urlencode(query) + "#waitlist", status_code=303, headers=PRIVATE_HEADERS
        )

    @app.get("/admin/metrics", include_in_schema=False, dependencies=[Depends(require_admin_token)])
    def admin_metrics(request: Request, conn: Conn, today: Today) -> HTMLResponse:
        m = metrics.collect(conn, today)
        cap_cents = SpendConfig.from_env().cap_cents
        return TEMPLATES.TemplateResponse(
            request,
            "metrics.html",
            {
                "m": m,
                "charts": metrics.charts(m, cap_cents),
                "cap_cents": cap_cents,
                **metrics.TEMPLATE_HELPERS,
            },
            headers=PRIVATE_HEADERS,
        )

    @app.get(
        "/admin/listeners", include_in_schema=False, dependencies=[Depends(require_admin_token)]
    )
    def admin_listeners(
        request: Request, conn: Conn, today: Today, t: str | None = None, sort: str = ""
    ) -> HTMLResponse:
        sort = sort if sort in listener_report.SORTS else listener_report.DEFAULT_SORT
        rows = listener_report.listener_rows(conn, today, sort=sort)
        return TEMPLATES.TemplateResponse(
            request,
            "admin_listeners.html",
            {
                "today": today,
                "rows": rows,
                "totals": listener_report.totals(conn, today, rows),
                "sort": sort,
            },
            headers=PRIVATE_HEADERS,
        )

    def require_credential(request: Request) -> None:
        # Refuse a request with nothing to check before a connection is opened. A present ``t``
        # always decides: it never falls back to the session (decision 0012).
        if "t" in request.query_params:
            if not (config.feed_token and request.query_params["t"]):
                raise HTTPException(status_code=404)
        elif not (config.signin_on and request.cookies.get(SESSION_COOKIE)):
            raise HTTPException(status_code=404)

    def require_feedback_listener(request: Request, conn: Tx, now: Now) -> None:
        """The listener for ``/feedback`` and ``/listen``: the token's, or else the session's.

        A present ``t`` is resolved as it always was, grace period included, and an invalid one is
        404 even with a valid session. With no ``t`` the session user's started listener is used,
        and a POST must pass the same-origin check (DESIGN 18.2, EAR-60).
        """
        request.state.session_user = None
        if "t" in request.query_params:
            listener_id = config.feedback_listener(conn, request.query_params["t"], now)
            if listener_id is None:
                raise HTTPException(status_code=404)
            request.state.listener_id = listener_id
            return
        if request.method == "POST":
            require_same_origin(request)
        user = _session_user(request, conn, now)
        if (
            user is None
            or user.listener_id is None
            or not onboarding.is_started(conn, user.listener_id)
        ):
            raise HTTPException(status_code=404)
        request.state.listener_id = user.listener_id
        request.state.session_user = user

    feedback_guard = [Depends(require_credential), Depends(require_feedback_listener)]

    def renewed(request: Request, response: _R) -> _R:
        """Set the session cookie again on a response for a session that was just extended."""
        user = request.state.session_user
        if user is not None and user.renewed:
            _set_session_cookie(response, request.cookies[SESSION_COOKIE])
        return response

    @app.get("/feedback", include_in_schema=False, dependencies=feedback_guard)
    def feedback(
        request: Request,
        conn: Conn,
        listener: Listener,
        now: Now,
        e: int,
        t: str | None = None,
        m: str | None = None,
    ) -> HTMLResponse:
        episode = _published_episode(conn, e, listener)
        return renewed(
            request,
            TEMPLATES.TemplateResponse(
                request,
                "feedback.html",
                feedback_context(conn, episode, t, m, listener_id=listener, now=now),
                headers=PRIVATE_HEADERS,
            ),
        )

    # Sync, so the database work runs in a worker thread; the parse is the one
    # async call, run on the event loop from here. The transaction is open
    # across that call, which is one small request from the only listener.
    @app.post("/feedback", include_in_schema=False, dependencies=feedback_guard)
    def submit_feedback(
        request: Request,
        conn: Tx,
        now: Now,
        listener: Listener,
        e: int,
        t: str | None = None,
        feedback_text: Annotated[str, Form(alias="text")] = "",
    ) -> RedirectResponse:
        episode = _published_episode(conn, e, listener)
        result = account.add_rules(
            conn,
            listener,
            feedback_text,
            llm=llm_client,
            now=now,
            model=config.preferences_model,
            episode_id=episode["id"],
        )
        return renewed(request, _feedback_redirect(episode["id"], t, result.status))

    @app.post("/feedback/rules", include_in_schema=False, dependencies=feedback_guard)
    def toggle_rule(
        request: Request,
        conn: Tx,
        listener: Listener,
        e: int,
        preference_id: Annotated[int, Form()],
        index: Annotated[int, Form()],
        active: Annotated[bool, Form()],
        t: str | None = None,
    ) -> RedirectResponse:
        episode = _published_episode(conn, e, listener)
        if not preferences.set_active(conn, preference_id, index, active, listener_id=listener):
            raise HTTPException(status_code=404)
        return renewed(request, _feedback_redirect(episode["id"], t, "updated"))

    @app.post("/feedback/rate", include_in_schema=False, dependencies=feedback_guard)
    def rate_segment(
        request: Request,
        conn: Tx,
        listener: Listener,
        e: int,
        segment_id: Annotated[int, Form()],
        rating: Annotated[int, Form()],
        t: str | None = None,
    ) -> RedirectResponse:
        episode = rate(conn, e, listener, segment_id, rating)
        return renewed(request, _feedback_redirect(episode["id"], t, "rated"))

    # Behind the feedback guard: the feed's token or the session, and only its own episodes.
    @app.get("/listen/{name}", include_in_schema=False, dependencies=feedback_guard)
    def listen(
        request: Request,
        conn: Conn,
        listener: Listener,
        now: Now,
        name: str,
        t: str | None = None,
    ) -> HTMLResponse:
        episode = _published_episode(conn, _episode_id(name), listener)
        return renewed(
            request,
            TEMPLATES.TemplateResponse(
                request,
                "player.html",
                player_context(conn, episode, t, config, listener, now=now),
                headers=PRIVATE_HEADERS,
            ),
        )

    @app.post("/listen/{name}/rate", include_in_schema=False, dependencies=feedback_guard)
    def listen_rate(
        request: Request,
        conn: Tx,
        listener: Listener,
        name: str,
        segment_id: Annotated[int, Form()],
        rating: Annotated[int, Form()],
        t: str | None = None,
    ) -> Response:
        episode = rate(conn, _episode_id(name), listener, segment_id, rating)
        if _wants_json(request):
            # The player's script: playback goes on, the page updates in place.
            return renewed(
                request,
                JSONResponse({"segment_id": segment_id, "rating": rating}, headers=PRIVATE_HEADERS),
            )
        return renewed(
            request,
            RedirectResponse(
                _listen_path(episode["id"], t) + f"#chapter-{segment_id}",
                status_code=303,
                headers=PRIVATE_HEADERS,
            ),
        )

    admin_guard = [Depends(require_admin_token)]

    @app.get("/setup", include_in_schema=False, dependencies=admin_guard)
    def setup(request: Request, conn: Conn, t: str, m: str | None = None) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request, "setup.html", setup_context(conn, config, t, m), headers=PRIVATE_HEADERS
        )

    # Sync with one async step, like POST /feedback: the parse and the
    # embeddings run on the event loop, the database work in this thread, all
    # in one transaction so a half-applied setup is never visible.
    @app.post("/setup", include_in_schema=False, dependencies=admin_guard)
    def submit_setup(
        conn: Tx,
        t: str,
        want: Annotated[str, Form()] = "",
        dont_want: Annotated[str, Form()] = "",
        subscriptions: Annotated[UploadFile | None, File()] = None,
    ) -> RedirectResponse:
        if not want.strip():
            return _setup_redirect(t, "empty")
        text_raw = preferences.setup_text(want, dont_want)
        if len(text_raw) > preferences.MAX_SETUP_TEXT:
            return _setup_redirect(t, "too-long")
        # A browser sends an empty, unnamed part when no file was chosen.
        data = subscriptions.file.read(opml.MAX_OPML_BYTES + 1) if subscriptions else b""
        shows: list[str] = []
        if data:
            try:
                shows = opml.statements(opml.parse(data))
            except opml.OPMLError as exc:
                log.info("setup: OPML upload refused: %s", exc)
                return _setup_redirect(t, "bad-opml")
            if not shows:
                return _setup_redirect(t, "no-shows")
        known = preferences.known_topics(conn)
        result = anyio.from_thread.run(
            partial(
                onboarding.interpret_setup,
                llm_client,
                text_raw,
                known,
                profiles.arm_topics(conn),
                parse_model=config.preferences_model,
                embed_model=config.embed_model,
                shows=shows,
            )
        )
        if result is None:
            # The answer is kept, but with no rules it must not retire the last
            # setup's: a provider outage is not the listener changing their mind.
            preferences.store(conn, text_raw, [], episode_id=None, setup=True)
            return _setup_redirect(t, "unparsed")
        parsed, seed = result
        profiles.apply_setup(conn, text_raw, parsed, seed)
        if seed is not None:
            return _setup_redirect(t, "seeded")
        return _setup_redirect(t, "unseeded" if parsed.interests else "no-interests")

    def require_email_in_secret(request: Request) -> None:
        scheme, _, given = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not _same_secret(given.strip(), config.email_in_secret):
            raise HTTPException(status_code=404)

    # Route-level, so a bad secret is refused before the body is read or a
    # connection opened (EmailItem and Tx resolve after it).
    @app.post("/email-in", include_in_schema=False, dependencies=[Depends(require_email_in_secret)])
    def receive_email(item: EmailItem, conn: Tx) -> dict[str, int | bool]:
        try:
            stored = email_in.store(conn, item, source_name=config.email_in_source)
        except email_in.NoEmailSourceError as exc:
            log.error("email-in: %s; run `python -m earbrief.sources sync`", exc)
            raise HTTPException(status_code=503, detail=str(exc)) from None
        log.info(
            "email-in: raw_item %s %s (%r)",
            stored.raw_item_id,
            "stored" if stored.inserted else "already stored",
            item.raw_title,
        )
        return {"raw_item_id": stored.raw_item_id, "inserted": stored.inserted}

    def _signed_ok(owner: int, episode_id: int, request: Request) -> bool:
        # Unset key: as before, ``s`` ignored. Set: the episode's own listener's
        # signature or 404, the same 404 as an unknown id (EI-4, EI-8).
        if not config.media_signing_key:
            return True
        return media.signature_ok(
            config.media_signing_key, owner, episode_id, request.query_params.get("s")
        )

    @app.get("/audio/{name}", include_in_schema=False)
    def audio(name: str, request: Request, conn: Tx) -> FileResponse:
        match = _AUDIO_NAME.fullmatch(name)
        if match is None:
            raise HTTPException(status_code=404)
        episode_id = int(match.group(1))
        owner = conn.execute(_IS_PUBLISHED, {"id": episode_id}).scalar_one_or_none()
        if owner is None or not _signed_ok(owner, episode_id, request):
            raise HTTPException(status_code=404)
        path = PublishConfig(audio_dir=config.audio_dir).episode_path(episode_id)
        if not path.is_file():
            log.warning("episode %s is published but %s is missing", episode_id, path)
            raise HTTPException(status_code=404)
        # FileResponse answers Range with 206 and Content-Range, and sets
        # Accept-Ranges on the full response. No long Cache-Control: a cache in
        # front of the app would answer requests that v1 tracking needs to see.
        stat = path.stat()
        response = FileResponse(path, media_type="audio/mpeg", stat_result=stat)
        if config.listen_salt:
            ranges = served_ranges(request.headers, response, stat.st_size)
            if ranges is not None:
                log_listen(
                    conn, request, episode_id=episode_id, ranges=ranges, salt=config.listen_salt
                )
        return response

    @app.get("/chapters/{name}", include_in_schema=False)
    def chapters_json(name: str, request: Request, conn: Conn) -> Response:
        match = _CHAPTERS_NAME.fullmatch(name)
        if match is None:
            raise HTTPException(status_code=404)
        episode_id = int(match.group(1))
        row = conn.execute(_PUBLISHED_DATE, {"id": episode_id}).first()
        if row is None or not _signed_ok(row.listener_id, episode_id, request):
            raise HTTPException(status_code=404)
        episode_date = row.episode_date
        return Response(
            json.dumps(build_chapters(conn, episode_id, episode_date), ensure_ascii=False),
            media_type=CHAPTERS_TYPE,
        )

    return app
