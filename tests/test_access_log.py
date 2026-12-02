"""The web service's access log has no client address and no credential (EI-8, EAR-62a).

Spec: docs/specs/access-logs.md. Covers: the ``uvicorn.access`` filter writing the client
address as ``-`` and the value of every ``t=`` and ``s=`` (repeated, percent-encoded names) as
``REDACTED`` while keeping other parameters; real requests to the feed, the admin page and
an audio URL through ``create_app`` leaving no token, signature or client IP in the logged
line; and the ``web`` entry point installing the filter before ``uvicorn.run``.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Connection

from earbrief.web import __main__ as entry
from earbrief.web import media
from earbrief.web.app import WebConfig
from test_audio_range import SALT
from test_multi_listener import ENV_TOKEN, client
from test_web import BASE, DAY, published

ADMIN = "adm-" + "x7Q" * 12
KEY = "k" * 40
CLIENT_IP = "198.51.100.9"
PEER_IP = "203.0.113.7"
FORMAT = '%s - "%s %s HTTP/%s" %d'


@pytest.fixture(autouse=True)
def restore_access_logger() -> Iterator[None]:
    access = logging.getLogger("uvicorn.access")
    filters, level = list(access.filters), access.level
    yield
    access.filters[:] = filters
    access.setLevel(level)


def record(path: str, addr: str = f"{PEER_IP}:5000", status: int = 200) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, FORMAT, (addr, "GET", path, "1.1", status), None
    )


def filtered(path: str) -> str:
    r = record(path)
    media.RedactSignature().filter(r)
    return r.getMessage()


def test_the_client_address_is_written_as_a_dash() -> None:
    assert filtered("/healthz") == '- - "GET /healthz HTTP/1.1" 200'


def test_every_credential_value_in_a_logged_path_is_redacted() -> None:
    line = filtered("/setup?t=AAA&m=ok&t=BBB&s=CCC&at=keep&ts=keep")
    assert line == (
        '- - "GET /setup?t=REDACTED&m=ok&t=REDACTED&s=REDACTED&at=keep&ts=keep HTTP/1.1" 200'
    )


def test_a_percent_encoded_credential_name_is_redacted() -> None:
    line = filtered("/feed.xml?%74=secrettok&%73=sigval&m=keep")
    assert "secrettok" not in line and "sigval" not in line
    assert "%74=REDACTED" in line and "%73=REDACTED" in line and "m=keep" in line


def test_the_filter_is_installed_once() -> None:
    access = logging.getLogger("uvicorn.access")
    access.filters.clear()
    media.install_log_redaction()
    media.install_log_redaction()
    assert sum(isinstance(f, media.RedactSignature) for f in access.filters) == 1


def test_the_web_entry_point_installs_the_filter_before_serving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    access = logging.getLogger("uvicorn.access")
    installed_at_run: list[bool] = []

    def fake_run(*args: object, **kwargs: object) -> None:
        installed_at_run.append(any(isinstance(f, media.RedactSignature) for f in access.filters))

    monkeypatch.setattr(entry.uvicorn, "run", fake_run)
    access.filters.clear()
    entry.main()
    assert installed_at_run == [True]


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return WebConfig(
        feed_token=ENV_TOKEN,
        public_base_url=BASE,
        audio_dir=tmp_path,
        listen_salt=SALT,
        admin_token=ADMIN,
        media_signing_key=KEY,
    )


def test_real_requests_leave_no_credential_or_client_address_in_the_access_log(
    conn: Connection, config: WebConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FEED_TOKEN", ENV_TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    episode = published(conn, config, DAY)
    sig = media.media_signature(KEY, 1, episode)
    urls = [
        (f"/feed.xml?t={ENV_TOKEN}", "/feed.xml"),
        (f"/admin?t={ADMIN}", "/admin"),
        (f"/audio/{episode}.mp3?s={sig}&x=1", f"/audio/{episode}.mp3"),
    ]
    seen: list[str] = []

    class Grab(logging.Handler):
        def emit(self, rec: logging.LogRecord) -> None:
            seen.append(rec.getMessage())

    access = logging.getLogger("uvicorn.access")
    access.filters.clear()
    with client(conn, config) as http:  # create_app installs the filter itself
        assert any(isinstance(f, media.RedactSignature) for f in access.filters)
        grab = Grab()
        access.addHandler(grab)
        access.setLevel(logging.INFO)
        try:
            for url, path in urls:
                status = http.get(url, headers={"X-Forwarded-For": CLIENT_IP}).status_code
                assert status == 200
                # TestClient bypasses uvicorn: emit the record it would write for this request.
                access.info(FORMAT, f"{CLIENT_IP}:5000", "GET", url, "1.1", status)
                line = seen[-1]
                assert path in line and re.search(rf" {status}$", line), line
        finally:
            access.removeHandler(grab)

    assert len(seen) == 3
    output = "\n".join(seen)
    for secret in (ENV_TOKEN, ADMIN, sig, CLIENT_IP):
        assert secret not in output


# Tester (EAR-62a): the same requests through uvicorn's own HTTP protocol, logging config and
# access formatter, started the way the ``web`` entry point starts it. No socket is opened: the
# protocol is fed bytes through an in-memory transport, as the box's Caddy would send them.

import asyncio  # noqa: E402

import uvicorn  # noqa: E402
from uvicorn.protocols.http.h11_impl import H11Protocol  # noqa: E402
from uvicorn.server import ServerState  # noqa: E402

from earbrief.web import create_app  # noqa: E402
from earbrief.web.app import get_conn, get_now, get_today, get_tx  # noqa: E402
from test_multi_listener import NOW  # noqa: E402

UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture
def restore_uvicorn_logging() -> Iterator[None]:
    saved = []
    for name in UVICORN_LOGGERS:
        lg = logging.getLogger(name)
        saved.append((lg, list(lg.handlers), list(lg.filters), lg.level, lg.propagate))
    yield
    for lg, handlers, filters, level, propagate in saved:
        lg.handlers[:] = handlers
        lg.filters[:] = filters
        lg.setLevel(level)
        lg.propagate = propagate


class _Transport(asyncio.Transport):
    def __init__(self) -> None:
        super().__init__()
        self.out = bytearray()
        self.closed = False

    def get_extra_info(self, name: str, default: object = None) -> object:
        return {"peername": (PEER_IP, 41000), "sockname": ("10.0.0.2", 8000)}.get(name, default)

    def write(self, data: bytes) -> None:  # type: ignore[override]
        self.out += data

    def is_closing(self) -> bool:
        return self.closed

    def close(self) -> None:
        self.closed = True

    def pause_reading(self) -> None:
        pass

    def resume_reading(self) -> None:
        pass


async def _serve(server_config: uvicorn.Config, url: str) -> bytes:
    state = ServerState()
    protocol = H11Protocol(config=server_config, server_state=state, app_state={})
    transport = _Transport()
    protocol.connection_made(transport)
    protocol.data_received(
        f"GET {url} HTTP/1.1\r\nHost: earbrief.example\r\n"
        f"X-Forwarded-For: {CLIENT_IP}\r\nX-Forwarded-Proto: https\r\n"
        "Connection: close\r\n\r\n".encode()
    )
    for _ in range(1000):
        if not state.tasks and transport.out:
            break
        await asyncio.sleep(0.01)
    protocol.connection_lost(None)
    return bytes(transport.out)


def test_uvicorn_as_the_entry_point_starts_it_logs_no_credential_or_client_address(
    conn: Connection,
    config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    restore_uvicorn_logging: None,
) -> None:
    monkeypatch.setenv("FEED_TOKEN", ENV_TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    episode = published(conn, config, DAY)
    sig = media.media_signature(KEY, 1, episode)

    app = create_app(config)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_today] = lambda: DAY

    # Only the entry point installs the filter here; uvicorn then applies its logging config.
    logging.getLogger("uvicorn.access").filters.clear()
    started: list[uvicorn.Config] = []

    def fake_run(target: object, **kwargs: object) -> None:
        kwargs.pop("factory", None)
        started.append(uvicorn.Config(app, forwarded_allow_ips="*", **kwargs))  # type: ignore[arg-type]

    monkeypatch.setattr(entry.uvicorn, "run", fake_run)
    entry.main()
    assert len(started) == 1
    capsys.readouterr()

    urls = {
        f"/feed.xml?t={ENV_TOKEN}": "/feed.xml?t=REDACTED",
        f"/admin?t={ADMIN}": "/admin?t=REDACTED",
        f"/audio/{episode}.mp3?s={sig}": f"/audio/{episode}.mp3?s=REDACTED",
    }
    for url in urls:
        response = asyncio.run(_serve(started[0], url))
        assert response.startswith(b"HTTP/1.1 200"), (url, response[:200])

    output = capsys.readouterr().out
    for logged in urls.values():
        assert f'- - "GET {logged} HTTP/1.1" 200' in output, output
    for secret in (ENV_TOKEN, ADMIN, sig, CLIENT_IP, PEER_IP):
        assert secret not in output, output
