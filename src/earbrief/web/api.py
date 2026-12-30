"""The JSON API for the iOS app: sign-in, sessions, ``me`` and account deletion (EAR-B26a), then
topics, rules, episodes, ratings and the feed link (EAR-B26b), then onboarding (EAR-B26c).

``docs/specs/api.md`` and decision 0016. Handlers parse JSON, call a service function and shape the
reply; there is no SQL here. Auth is ``Authorization: Bearer <session token>`` and nothing else, so
cookies are never read. A missing or bad token is 401 ``unauthenticated`` with
``WWW-Authenticate: Bearer`` (EI-4 as amended, EAR-B26d); another listener's object is 404; sign-in
off means the whole API is 404. No token, link or identity token is logged or echoed (EI-8). The
schema is served at ``/api/v1/openapi.json`` and committed at ``docs/api/openapi.json``;
``python -m earbrief.web.api --write-schema`` rewrites the copy.

Handlers that write something that must survive a refusal (a rate-limit event) return their error
response instead of raising, because the request's transaction rolls back on an exception.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy import Connection

from earbrief import (
    account,
    accounts,
    delivery,
    delivery_words,
    episodes,
    jobs,
    listen_events,
    listeners,
    listens,
    onboarding,
    opml,
    sections,
)
from earbrief.apple import (
    AppleIdentity,
    AppleKeys,
    InvalidAppleToken,
    default_fetch,
    verify_identity_token,
)
from earbrief.publish import episode_title
from earbrief.sections import SectionTag
from earbrief.web.app import (
    ONBOARDING_LIMIT,
    RULES_LIMIT,
    SIGNIN_WINDOW,
    Now,
    Transactions,
    Tx,
    WebConfig,
    request_signin_link,
)
from earbrief.web.media import signed_media_path
from earbrief.why import Why, segment_why

log = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi.json"
#: Session and Apple sign-ins per client address per hour (docs/specs/api.md).
SESSION_LIMIT = 20
#: Listening-event batches per user per hour (decision 0018).
LISTEN_EVENTS_LIMIT = 60
_MAX_TOKEN = 200
_MAX_SMALLINT = 32767
_MAX_INT = 2**31 - 1
_MAX_BIGINT = 2**63 - 1
_ID = re.compile(r"\d{1,18}")


class ApiError(Exception):
    """An error answered as ``{"error": code}`` (raised only where nothing needs to be kept)."""

    def __init__(self, status: int, code: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.status, self.code, self.headers = status, code, headers or {}


def _error(status: int, code: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status, headers=headers)


# ── Models ─────────────────────────────────────────────────────────────────


class ErrorOut(BaseModel):
    error: str


class SigninLinkIn(BaseModel):
    email: str = Field(max_length=320)


class SessionIn(BaseModel):
    link_token: str = Field(max_length=_MAX_TOKEN)


class AppleIn(BaseModel):
    identity_token: str = Field(max_length=8192)
    nonce: str = Field(max_length=_MAX_TOKEN)


class SessionOut(BaseModel):
    token: str
    expires_at: dt.datetime


class ListenerOut(BaseModel):
    name: str
    started: bool
    time_zone: str
    #: When episodes are made, as a sentence to show as it is (EAR-B56).
    delivery: str


class MeOut(BaseModel):
    email: str
    status: str
    apple_linked: bool
    listener: ListenerOut | None


class SectionOut(BaseModel):
    key: str
    label: str


def _section_out(tag: SectionTag | None) -> SectionOut | None:
    return None if tag is None else SectionOut(key=tag.key, label=tag.label)


def _topic_sections() -> dict[str, SectionTag]:
    """Each catalog topic's section by topic key, for ``GET /topics`` (``docs/specs/api.md``).

    The catalog names each topic's section key; ``config/sections.yaml`` gives its label. A file
    that cannot be read leaves topics without a section (EI-11).
    """
    try:
        by_key = {tag.key: tag for tag in sections.load().display.values()}
    except Exception:  # whatever is wrong with the file, the topics still go out
        log.warning("sections: file unreadable, replying without sections")
        return {}
    return {
        key: by_key[card.section]
        for key, card in onboarding.topic_cards().items()
        if card.section in by_key
    }


class TopicOut(BaseModel):
    key: str
    name: str
    description: str
    region: str | None
    region_name: str | None
    chosen: bool
    section: SectionOut | None = None


class TopicsOut(BaseModel):
    topics: list[TopicOut]


class KeysIO(BaseModel):
    keys: list[str] = Field(max_length=200)


class RuleOut(BaseModel):
    index: int
    text: str
    active: bool


class RuleGroupOut(BaseModel):
    id: int
    text: str
    created_at: dt.datetime
    from_signup: bool
    rules: list[RuleOut]


class RulesOut(BaseModel):
    groups: list[RuleGroupOut]


class RuleIn(BaseModel):
    text: str


class RuleAddedOut(BaseModel):
    status: Literal["saved", "no-rules", "unparsed"]
    preference_id: int
    rule_count: int


class RuleActiveIn(BaseModel):
    active: bool


class EpisodeOut(BaseModel):
    id: int
    date: dt.date
    title: str
    duration_s: int | None


class StoryOut(BaseModel):
    section: SectionOut | None
    duration_s: float


class EpisodeListItemOut(EpisodeOut):
    """Its own class, so ``stories`` stays out of the detail reply."""

    stories: list[StoryOut] | None = None


class EpisodesOut(BaseModel):
    episodes: list[EpisodeListItemOut]
    missed: str | None = None


class SourceOut(BaseModel):
    title: str
    url: str


class OutletOut(BaseModel):
    name: str
    url: str | None


class WhyOut(BaseModel):
    outlets: list[OutletOut]
    independent_sources: int
    exploration: bool
    reasons: list[str]
    recorded: bool


def _why_out(w: Why | None) -> WhyOut | None:
    if w is None:
        return None
    return WhyOut(
        outlets=[OutletOut(name=o.name, url=o.url) for o in w.outlets],
        independent_sources=w.independent_sources,
        exploration=w.exploration,
        reasons=w.reasons,
        recorded=w.recorded,
    )


class SegmentOut(BaseModel):
    segment_id: int | None
    title: str
    start_s: float
    end_s: float
    rating: int | None
    source: SourceOut | None
    why: WhyOut | None = None
    section: SectionOut | None = None


class EpisodeDetailOut(EpisodeOut):
    audio_url: str
    chapters_url: str
    segments: list[SegmentOut]


class RatingIn(BaseModel):
    rating: Literal[1, -1]

    @field_validator("rating", mode="before")
    @classmethod
    def _plain_int(cls, value: object) -> object:
        """Pydantic's strict mode still lets ``true`` and ``1.0`` match ``Literal[1]``, so check
        the type here: a JSON ``true`` is not a thumb (B26b review)."""
        if type(value) is not int:
            raise ValueError("rating must be 1 or -1")
        return value


class RatingOut(BaseModel):
    segment_id: int
    rating: int


class ListenEventIn(BaseModel):
    id: UUID
    episode_id: int = Field(ge=0, le=_MAX_BIGINT)
    chapter: int = Field(ge=0, le=_MAX_SMALLINT)
    kind: Literal["start", "complete", "skip", "stop"]
    position_ms: int = Field(ge=0, le=_MAX_INT)
    occurred_at: AwareDatetime

    @field_validator("episode_id", "chapter", "position_ms", mode="before")
    @classmethod
    def _plain_int(cls, value: object) -> object:
        """A JSON ``true`` or ``1.5`` is not an integer here (as for ``RatingIn``)."""
        if type(value) is not int:
            raise ValueError("must be an integer")
        return value

    @field_validator("occurred_at", mode="before")
    @classmethod
    def _text_only(cls, value: object) -> object:
        """Only an ISO 8601 string with an offset; a bare number would be read as a timestamp."""
        if not isinstance(value, str):
            raise ValueError("must be an ISO 8601 string with an offset")
        return value


class ListenEventsIn(BaseModel):
    events: list[ListenEventIn] = Field(min_length=1, max_length=listen_events.MAX_BATCH)


class ListenEventsOut(BaseModel):
    accepted: int
    duplicates: int
    rejected: int


class FeedLinkOut(BaseModel):
    feed_url: str


def _check_opml_size(value: str) -> str:
    """At most ``opml.MAX_OPML_BYTES`` bytes of UTF-8, not characters."""
    if len(value.encode()) > opml.MAX_OPML_BYTES:
        raise ValueError("too long")
    return value


class TimeZoneIn(BaseModel):
    time_zone: str = Field(max_length=100)


class TimeZoneOut(BaseModel):
    time_zone: str
    #: When episodes are made, as ``ListenerOut.delivery``.
    delivery: str


class ShowsIn(BaseModel):
    opml: str

    @field_validator("opml")
    @classmethod
    def _opml_size(cls, value: str) -> str:
        return _check_opml_size(value)


class ShowsOut(BaseModel):
    added: int


class AboutIn(BaseModel):
    want: str = Field("", max_length=2000)
    dont_want: str = Field("", max_length=2000)
    opml: str | None = None
    time_zone: str | None = Field(None, max_length=100)

    @field_validator("opml")
    @classmethod
    def _opml_size(cls, value: str | None) -> str | None:
        return value if value is None else _check_opml_size(value)


class AboutOut(BaseModel):
    feed_url: str | None


class FirstEpisodeOut(BaseModel):
    state: str
    message: str


def _responses(*codes: int) -> dict[int | str, dict[str, object]]:
    return {code: {"model": ErrorOut} for code in codes}


# ── Dependencies ───────────────────────────────────────────────────────────

_bearer = HTTPBearer(auto_error=False, description="The token from POST /api/v1/session.")


def require_api(request: Request) -> None:
    """Sign-in off (the web's switch) means no API."""
    if not request.app.state.config.signin_on:
        raise HTTPException(status_code=404)


def require_apple(request: Request) -> None:
    """``APPLE_BUNDLE_ID`` unset means Apple sign-in is off (EI-11)."""
    if not request.app.state.config.apple_bundle_id:
        raise HTTPException(status_code=404)


@dataclass(frozen=True)
class ApiAuth:
    user: accounts.SessionUser
    token: str


def api_user(credentials: Annotated[object, Depends(_bearer)], conn: Tx, now: Now) -> ApiAuth:
    """The user the bearer token belongs to. Cookies are never read here."""
    return _bearer_auth(credentials, conn, now)


def _bearer_auth(credentials: object, conn: Connection, now: dt.datetime) -> ApiAuth:
    """``api_user`` on a connection of the caller's choosing."""
    # EI-4 as amended 2026-12-06: on /api/v1 a failed bearer is a 401, so the app can tell
    # "sign in again" from "gone". Ownership failures stay 404 elsewhere.
    unauthorized = ApiError(401, "unauthenticated", {"WWW-Authenticate": "Bearer"})
    token = getattr(credentials, "credentials", None)
    if not token or len(token) > _MAX_TOKEN:
        raise unauthorized
    user = accounts.resolve_session(conn, token, kind="api", now=now)
    if user is None or user.status != "active":
        raise unauthorized
    return ApiAuth(user, token)


Auth = Annotated[ApiAuth, Depends(api_user)]


def api_listener(auth: Auth) -> int:
    """The bearer user's listener id; a user with none gets 404 (nothing to show)."""
    if auth.user.listener_id is None:
        raise ApiError(404, "not_found")
    return auth.user.listener_id


Listener = Annotated[int, Depends(api_listener)]


def _id(value: str) -> int:
    """An id in a path, checked as the web checks it: anything else is a 404, not a 422."""
    if _ID.fullmatch(value) is None:
        raise ApiError(404, "not_found")
    return int(value)


router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api)])


def _within_limit(request: Request, conn: Tx, now: dt.datetime, scope: str) -> bool:
    config: WebConfig = request.app.state.config
    assert config.listen_salt
    host = request.client.host if request.client else "-"
    key = listens.keyed_hash(config.listen_salt, host) or ""
    return accounts.allow(conn, scope, key, limit=SESSION_LIMIT, window=SIGNIN_WINDOW, now=now)


def _verified_identity(request: Request, body: AppleIn, now: dt.datetime) -> AppleIdentity | None:
    config: WebConfig = request.app.state.config
    assert config.apple_bundle_id
    try:
        return verify_identity_token(
            body.identity_token,
            keys=request.app.state.apple_keys,
            audience=config.apple_bundle_id,
            nonce=body.nonce,
            now=now,
        )
    except InvalidAppleToken as exc:
        log.info("apple identity token rejected: %s", exc.reason)  # a label, never the token
        return None


# ── Routes ─────────────────────────────────────────────────────────────────


@router.post(
    "/signin-link", status_code=202, summary="Email a sign-in link", responses=_responses(404, 429)
)
def signin_link(
    request: Request, body: SigninLinkIn, conn: Tx, now: Now, background: BackgroundTasks
) -> Response:
    """Always 202, whether or not the address can sign in, as the web's ``/signin``."""
    config: WebConfig = request.app.state.config
    host = request.client.host if request.client else "-"
    if not request_signin_link(conn, config, body.email, host, now, background):
        return _error(429, "rate_limited")
    return JSONResponse({}, status_code=202)


@router.post(
    "/session",
    status_code=201,
    response_model=SessionOut,
    summary="Trade an emailed link token for a bearer token",
    responses=_responses(401, 404, 429),
)
def create_session(
    request: Request, body: SessionIn, conn: Tx, now: Now
) -> SessionOut | JSONResponse:
    if not _within_limit(request, conn, now, "api-session"):
        return _error(429, "rate_limited")
    user_id = accounts.consume_link(conn, body.link_token, now=now)
    if user_id is None:
        return _error(401, "invalid_link")
    token = accounts.create_session(conn, user_id, kind="api", now=now)
    return SessionOut(token=token, expires_at=now + accounts.SESSION_TTL)


@router.post(
    "/session/apple",
    status_code=201,
    response_model=SessionOut,
    summary="Sign in with Apple",
    dependencies=[Depends(require_apple)],
    responses=_responses(401, 403, 404, 409, 429),
)
def create_apple_session(
    request: Request, body: AppleIn, conn: Tx, now: Now
) -> SessionOut | JSONResponse:
    if not _within_limit(request, conn, now, "api-session"):
        return _error(429, "rate_limited")
    identity = _verified_identity(request, body, now)
    if identity is None:
        return _error(401, "invalid_token")
    try:
        user_id = accounts.apple_signin(conn, identity, now=now)
    except accounts.NotInvited:
        return _error(403, "not_invited")
    except accounts.AppleConflict:
        return _error(409, "apple_conflict")
    token = accounts.create_session(conn, user_id, kind="api", now=now)
    return SessionOut(token=token, expires_at=now + accounts.SESSION_TTL)


@router.delete("/session", status_code=204, summary="Sign out", responses=_responses(401, 404))
def end_session(auth: Auth, conn: Tx) -> Response:
    accounts.end_session(conn, auth.token)
    return Response(status_code=204)


@router.get(
    "/me", response_model=MeOut, summary="Who the token belongs to", responses=_responses(401, 404)
)
def me(request: Request, auth: Auth, conn: Tx) -> MeOut:
    summary = accounts.account_summary(conn, auth.user.user_id)
    assert summary is not None  # the session's join found this user a moment ago
    listener = None
    if summary.listener is not None:
        name, started, time_zone = summary.listener
        config: WebConfig = request.app.state.config
        listener = ListenerOut(
            name=name,
            started=started,
            time_zone=time_zone,
            delivery=delivery_words.schedule(config.delivery_by_time_zone),
        )
    return MeOut(
        email=summary.email,
        status=summary.status,
        apple_linked=summary.apple_linked,
        listener=listener,
    )


@router.post(
    "/me/apple",
    status_code=204,
    summary="Link an Apple identity to the signed-in account",
    dependencies=[Depends(require_apple)],
    responses=_responses(401, 404, 409),
)
def link_apple(request: Request, body: AppleIn, auth: Auth, conn: Tx, now: Now) -> Response:
    identity = _verified_identity(request, body, now)
    if identity is None:
        return _error(401, "invalid_token")
    try:
        accounts.link_apple(conn, auth.user.user_id, identity)
    except accounts.AppleConflict:
        return _error(409, "apple_conflict")
    return Response(status_code=204)


@router.delete(
    "/me", status_code=204, summary="Delete the account", responses=_responses(401, 403, 404, 409)
)
def delete_me(auth: Auth, conn: Tx, now: Now) -> Response:
    try:
        account.delete_account(conn, auth.user.user_id, now=now)
    except account.CannotDelete as refused:
        # Nothing was changed, so answering without raising loses nothing.
        if refused.reason == "admin":
            return _error(403, "admin")
        return _error(409, "busy")
    return Response(status_code=204)


# ── Routes, B26b: topics, rules, episodes, ratings, feed link ───────────────


@router.get(
    "/topics",
    response_model=TopicsOut,
    summary="The topics on offer",
    responses=_responses(401, 404),
)
def get_topics(listener: Listener, conn: Tx) -> TopicsOut:
    chosen = set(onboarding.saved_keys(conn, listener))
    shown = _topic_sections()
    return TopicsOut(
        topics=[
            TopicOut(
                key=t.key,
                name=t.name,
                description=t.description,
                region=t.region,
                region_name=onboarding.region_name(t.region) if t.region else None,
                chosen=t.key in chosen,
                section=_section_out(shown.get(t.key)),
            )
            for t in onboarding.onboarding_topics(conn)
        ]
    )


@router.put(
    "/topics",
    response_model=KeysIO,
    summary="Replace the chosen topics",
    responses=_responses(401, 404, 422),
)
def put_topics(body: KeysIO, listener: Listener, conn: Tx, now: Now) -> KeysIO | JSONResponse:
    try:
        keys = onboarding.save_topics(conn, listener, body.keys, now=now)
    except onboarding.OnboardingError:
        return _error(422, "no_topics")  # nothing was changed, so no rollback is lost
    return KeysIO(keys=keys)


@router.get(
    "/rules",
    response_model=RulesOut,
    summary="The listener's rules",
    responses=_responses(401, 404),
)
def get_rules(listener: Listener, conn: Tx) -> RulesOut:
    return RulesOut(
        groups=[
            RuleGroupOut(
                id=g.id,
                text=g.text,
                created_at=g.created_at,
                from_signup=g.from_signup,
                rules=[RuleOut(index=i, text=r.plain(), active=r.active) for i, r in g.rules],
            )
            for g in account.rules(conn, listener)
        ]
    )


@router.post(
    "/rules",
    status_code=201,
    response_model=RuleAddedOut,
    summary="Add rules in the listener's own words",
    responses=_responses(401, 404, 422, 429),
)
def post_rules(
    request: Request, body: RuleIn, auth: Auth, listener: Listener, conn: Tx, now: Now
) -> RuleAddedOut | JSONResponse:
    config: WebConfig = request.app.state.config
    assert config.listen_salt
    # The limit comes first: each add is a model call, as on the web (decision 0012).
    key = listens.keyed_hash(config.listen_salt, str(auth.user.user_id)) or ""
    if not accounts.allow(conn, "rules", key, limit=RULES_LIMIT, window=SIGNIN_WINDOW, now=now):
        return _error(429, "rate_limited")  # returned, not raised: the event must be kept
    result = account.add_rules(
        conn,
        listener,
        body.text,
        llm=request.app.state.llm_client,
        now=now,
        model=config.preferences_model,
    )
    if result.status == "empty":
        return _error(422, "empty")
    if result.status == "too-long":
        return _error(422, "too_long")
    assert result.preference_id is not None
    return RuleAddedOut(
        status=result.status,  # type: ignore[arg-type]
        preference_id=result.preference_id,
        rule_count=result.rule_count,
    )


@router.patch(
    "/rules/{preference_id}/{index}",
    status_code=204,
    summary="Turn one rule on or off",
    responses=_responses(401, 404),
)
def patch_rule(
    preference_id: str, index: str, body: RuleActiveIn, listener: Listener, conn: Tx
) -> Response:
    try:
        account.set_rule(conn, listener, _id(preference_id), _id(index), body.active)
    except account.NotFound:
        raise ApiError(404, "not_found") from None
    return Response(status_code=204)


def _seconds(duration_ms: int | None) -> int | None:
    return None if duration_ms is None else duration_ms // 1000


@router.get(
    "/episodes",
    response_model=EpisodesOut,
    summary="The listener's published episodes, newest first",
    responses=_responses(401, 404),
)
def get_episodes(request: Request, listener: Listener, conn: Tx, now: Now) -> EpisodesOut:
    config: WebConfig = request.app.state.config
    missed = delivery.missed_date(conn, listener, now, by_time_zone=config.delivery_by_time_zone)
    return EpisodesOut(
        missed=None if missed is None else missed.isoformat(),
        episodes=[
            EpisodeListItemOut(
                id=e.id,
                date=e.episode_date,
                title=e.title,
                duration_s=_seconds(e.duration_ms),
                stories=None
                if e.stories is None
                else [
                    StoryOut(section=_section_out(s.section), duration_s=s.duration_s)
                    for s in e.stories
                ],
            )
            for e in episodes.list_episodes(conn, listener)
        ],
    )


def _media_url(
    config: WebConfig, kind: Literal["audio", "chapters"], listener: int, id: int
) -> str:
    """Absolute when ``PUBLIC_BASE_URL`` is set, else the relative path: never a failure (EI-11)."""
    path = signed_media_path(config, kind, listener, id)
    return config.absolute(path) if config.public_base_url else path


@router.get(
    "/episodes/{episode_id}",
    response_model=EpisodeDetailOut,
    summary="One episode: chapters, sources, ratings, signed audio",
    responses=_responses(401, 404),
)
def get_episode(
    request: Request, episode_id: str, listener: Listener, conn: Tx
) -> EpisodeDetailOut:
    config: WebConfig = request.app.state.config
    eid = _id(episode_id)
    try:
        episode = episodes.published_episode(conn, eid, listener, require_audio=True)
        segments = episodes.episode_segments(conn, eid, listener)
        whys = segment_why(conn, listener_id=listener, episode_id=eid)
    except episodes.NotFound:
        raise ApiError(404, "not_found") from None
    return EpisodeDetailOut(
        id=episode["id"],
        date=episode["episode_date"],
        title=episode_title(episode["episode_date"]),
        duration_s=_seconds(episode["duration_ms"]),
        audio_url=_media_url(config, "audio", listener, eid),
        chapters_url=_media_url(config, "chapters", listener, eid),
        segments=[
            SegmentOut(
                segment_id=s.segment_id,
                title=s.title,
                start_s=s.start_s,
                end_s=s.end_s,
                rating=s.rating,
                source=SourceOut(title=s.source.title, url=s.source.url) if s.source else None,
                why=_why_out(whys.get(s.segment_id)) if s.segment_id is not None else None,
                section=_section_out(s.section),
            )
            for s in segments
        ],
    )


@router.put(
    "/episodes/{episode_id}/segments/{segment_id}/rating",
    response_model=RatingOut,
    summary="Thumb a story up (1) or down (-1)",
    responses=_responses(401, 404, 422),
)
def put_rating(
    episode_id: str, segment_id: str, body: RatingIn, listener: Listener, conn: Tx
) -> RatingOut:
    eid, sid = _id(episode_id), _id(segment_id)
    try:
        episodes.rate_segment(conn, eid, listener, sid, body.rating)
    except episodes.NotFound:
        raise ApiError(404, "not_found") from None
    return RatingOut(segment_id=sid, rating=body.rating)


@router.post(
    "/listen-events",
    response_model=ListenEventsOut,
    summary="Report what the app's player played, in batches",
    responses=_responses(401, 404, 422, 429),
)
def post_listen_events(
    request: Request, body: ListenEventsIn, auth: Auth, listener: Listener, conn: Tx, now: Now
) -> ListenEventsOut | JSONResponse:
    config: WebConfig = request.app.state.config
    assert config.listen_salt
    # The limit comes first, so a refused batch ingests nothing.
    key = listens.keyed_hash(config.listen_salt, str(auth.user.user_id)) or ""
    if not accounts.allow(
        conn, "listen_events", key, limit=LISTEN_EVENTS_LIMIT, window=SIGNIN_WINDOW, now=now
    ):
        return _error(429, "rate_limited")  # returned, not raised: the rate event must be kept
    result = listen_events.ingest(
        conn,
        listener,
        [
            listen_events.EventIn(
                e.id, e.episode_id, e.chapter, e.kind, e.position_ms, e.occurred_at
            )
            for e in body.events
        ],
        now=now,
    )
    return ListenEventsOut(
        accepted=result.accepted, duplicates=result.duplicates, rejected=result.rejected
    )


@router.post(
    "/me/feed-link",
    status_code=201,
    response_model=FeedLinkOut,
    summary="Issue a new feed link (shown once)",
    responses=_responses(401, 404),
)
def new_feed_link(request: Request, listener: Listener, conn: Tx, now: Now) -> Response:
    config: WebConfig = request.app.state.config
    if not config.serves_feed:
        raise ApiError(404, "not_found")  # feeds off (EI-11): nothing is issued
    token = account.new_feed_link(conn, listener, now=now, env_token=config.feed_token)
    body = FeedLinkOut(feed_url=config.absolute("/feed.xml?t=" + token))
    # The one reply that carries the raw token: keep it out of every cache.
    return JSONResponse(body.model_dump(), status_code=201, headers={"Cache-Control": "no-store"})


# ── Routes, B52: time zone and show import ──────────────────────────────────


@router.put(
    "/me/time-zone",
    response_model=TimeZoneOut,
    summary="Change the time zone",
    responses=_responses(401, 404, 422),
)
def put_time_zone(
    request: Request, body: TimeZoneIn, listener: Listener, conn: Tx
) -> TimeZoneOut | JSONResponse:
    if not listeners.valid_time_zone(body.time_zone):
        return _error(422, "time_zone")
    listeners.set_time_zone(conn, listener, body.time_zone)
    config: WebConfig = request.app.state.config
    return TimeZoneOut(
        time_zone=body.time_zone,
        delivery=delivery_words.schedule(config.delivery_by_time_zone),
    )


def short_auth(
    credentials: Annotated[object, Depends(_bearer)], transactions: Transactions, now: Now
) -> ApiAuth:
    """``api_user`` in a transaction of its own, over before the handler runs. A dependency, so a
    bad bearer is a 401 before the body is judged."""
    with transactions() as conn:
        return _bearer_auth(credentials, conn, now)


@router.post(
    "/me/shows",
    response_model=ShowsOut,
    summary="Add the shows of a podcast app's export (OPML) to the mix",
    responses=_responses(401, 404, 422, 429, 503),
)
def post_shows(
    request: Request,
    body: ShowsIn,
    auth: Annotated[ApiAuth, Depends(short_auth)],
    transactions: Transactions,
    now: Now,
) -> ShowsOut | JSONResponse:
    """The web's Your mix import (``POST /account/mix/shows``) with its limit. It takes its own
    short transactions, never ``Tx`` or ``Auth``: none may be open during the model call
    (decision 0037). The file and the show titles are never logged (EI-8)."""
    config: WebConfig = request.app.state.config
    assert config.listen_salt
    listener = api_listener(auth)
    with transactions() as conn:
        if not onboarding.is_started(conn, listener):
            raise ApiError(404, "not_found")
        key = listens.keyed_hash(config.listen_salt, str(auth.user.user_id)) or ""
        allowed = accounts.allow(
            conn, "import", key, limit=RULES_LIMIT, window=SIGNIN_WINDOW, now=now
        )
    if not allowed:
        return _error(429, "rate_limited")  # the event was committed above
    try:
        added = onboarding.import_shows(
            transactions,
            listener,
            body.opml.encode(),
            llm=request.app.state.llm_client,
            embed_model=config.embed_model,
        )
    except onboarding.OnboardingError as exc:
        status, code = {
            "opml": (422, "opml"),
            "no-shows": (422, "no_shows"),
            "unavailable": (503, "unavailable"),
            "gone": (404, "not_found"),
        }[exc.args[0]]
        return _error(status, code)
    return ShowsOut(added=added)


# ── Routes, B26c: onboarding ────────────────────────────────────────────────


@router.post(
    "/onboarding/about",
    status_code=201,
    response_model=AboutOut,
    summary="Finish onboarding: what you want, an optional OPML export, a time zone",
    responses=_responses(401, 404, 409, 422, 429),
)
def post_about(
    request: Request, body: AboutIn, auth: Auth, listener: Listener, conn: Tx, now: Now
) -> Response:
    """The web's about step through the same ``onboarding.submit_about``. The feed URL is in this
    reply only (EI-8); the typed text and the OPML are never logged."""
    config: WebConfig = request.app.state.config
    assert config.listen_salt
    if onboarding.is_started(conn, listener):
        return _error(409, "already_started")
    if not onboarding.saved_keys(conn, listener):
        return _error(409, "topics_needed")
    zone = body.time_zone if body.time_zone is not None else listeners.DEFAULT_TIME_ZONE
    if not listeners.valid_time_zone(zone):
        return _error(422, "time_zone")  # before the limit: a bad zone costs no try
    key = listens.keyed_hash(config.listen_salt, str(auth.user.user_id)) or ""
    if not accounts.allow(
        conn, "onboarding", key, limit=ONBOARDING_LIMIT, window=SIGNIN_WINDOW, now=now
    ):
        return _error(429, "rate_limited")  # returned, not raised: the event must be kept
    try:
        token = onboarding.submit_about(
            conn,
            listener,
            want=body.want,
            dont_want=body.dont_want,
            opml_data=body.opml.encode() if body.opml else None,
            time_zone=zone,
            llm=request.app.state.llm_client,
            parse_model=config.preferences_model,
            embed_model=config.embed_model,
            first_episode_jobs=config.first_episode_jobs,
            now=now,
        )
    except onboarding.OnboardingError as exc:
        # Nothing was written but the rate-limit event, which must survive.
        code = {"time-zone": "time_zone", "opml": "opml", "no-topics": "topics_needed"}[exc.args[0]]
        return _error(409 if code == "topics_needed" else 422, code)
    feed_url = config.absolute("/feed.xml?t=" + token) if config.serves_feed else None
    return JSONResponse(
        AboutOut(feed_url=feed_url).model_dump(),
        status_code=201,
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/onboarding/first-episode",
    response_model=FirstEpisodeOut,
    summary="Where the first episode stands",
    responses=_responses(401, 404),
)
def get_first_episode(request: Request, listener: Listener, conn: Tx) -> Response:
    config: WebConfig = request.app.state.config
    state = jobs.first_episode_state(conn, listener)
    message = jobs.message(state, config.delivery_by_time_zone)
    return JSONResponse(
        FirstEpisodeOut(state=state, message=message).model_dump(),
        headers={"Cache-Control": "no-store"},
    )


# ── Schema ─────────────────────────────────────────────────────────────────


def build_schema() -> dict[str, object]:
    """The OpenAPI document for this router's routes only (not ``/healthz`` or the web pages)."""
    return get_openapi(title="earbrief API", version="1", routes=router.routes)


def schema_text() -> str:
    """The committed form: sorted keys, 2-space indent, trailing newline."""
    return json.dumps(build_schema(), sort_keys=True, indent=2) + "\n"


@router.get("/openapi.json", include_in_schema=False)
def openapi_json() -> Response:
    return JSONResponse(build_schema())


async def _api_error_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ApiError)
    return _error(exc.status, exc.code, exc.headers)


def install(app: FastAPI) -> None:
    """Mount the API on ``app``. Apple's keys are fetched lazily, so no network at start."""
    app.state.apple_keys = AppleKeys(default_fetch)
    app.add_exception_handler(ApiError, _api_error_handler)
    app.include_router(router)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args != ["--write-schema"]:
        print("usage: python -m earbrief.web.api --write-schema", file=sys.stderr)
        return 2
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(schema_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
