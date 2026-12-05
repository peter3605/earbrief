"""The JSON API for the iOS app, part 1: sign-in, sessions, ``me`` and account deletion (EAR-B26a).

``docs/specs/api.md`` and decision 0016. Handlers parse JSON, call a service function and shape the
reply; there is no SQL here. Auth is ``Authorization: Bearer <session token>`` and nothing else, so
cookies are never read. A missing or bad token is 404 ``not_found``, as on the web (EI-4); sign-in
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
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field

from earbrief import account, accounts, listens
from earbrief.apple import (
    AppleIdentity,
    AppleKeys,
    InvalidAppleToken,
    default_fetch,
    verify_identity_token,
)
from earbrief.web.app import (
    SIGNIN_WINDOW,
    Now,
    Tx,
    WebConfig,
    request_signin_link,
)

log = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi.json"
#: Session and Apple sign-ins per client address per hour (docs/specs/api.md).
SESSION_LIMIT = 20
_MAX_TOKEN = 200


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


class MeOut(BaseModel):
    email: str
    status: str
    apple_linked: bool
    listener: ListenerOut | None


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
    unauthorized = ApiError(404, "not_found")  # EI-4: a bad credential is a 404
    token = getattr(credentials, "credentials", None)
    if not token or len(token) > _MAX_TOKEN:
        raise unauthorized
    user = accounts.resolve_session(conn, token, kind="api", now=now)
    if user is None or user.status != "active":
        raise unauthorized
    return ApiAuth(user, token)


Auth = Annotated[ApiAuth, Depends(api_user)]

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


@router.delete("/session", status_code=204, summary="Sign out", responses=_responses(404))
def end_session(auth: Auth, conn: Tx) -> Response:
    accounts.end_session(conn, auth.token)
    return Response(status_code=204)


@router.get(
    "/me", response_model=MeOut, summary="Who the token belongs to", responses=_responses(404)
)
def me(auth: Auth, conn: Tx) -> MeOut:
    summary = accounts.account_summary(conn, auth.user.user_id)
    assert summary is not None  # the session's join found this user a moment ago
    listener = None
    if summary.listener is not None:
        name, started, time_zone = summary.listener
        listener = ListenerOut(name=name, started=started, time_zone=time_zone)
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
    "/me", status_code=204, summary="Delete the account", responses=_responses(403, 404, 409)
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
