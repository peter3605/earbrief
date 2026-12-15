"""The staging check's three commands: ``python -m earbrief.staging reset|probe|alert``.

``box/deploy-box.sh`` runs one fake-provider morning against the ``earbrief_staging``
database before it touches production (decision 0022, ``docs/specs/staging.md``, EAR-64).
This module is what runs inside the staging containers:

- ``reset`` empties the staging database's ``public`` schema and ``AUDIO_DIR``, so every
  check migrates from zero. It refuses unless it is told it is staging *and* the database
  name ends in ``_staging``, so it can never be pointed at production (EI-10).
- ``probe`` fetches the staging feed and requires an item for the run's date whose audio
  answers. The feed token is read from the environment and never printed (EI-8).
- ``alert`` sends the one ntfy push that says production was not deployed.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import os
import shutil
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from earbrief.db import database_url
from earbrief.guards import AlertConfig, AlertError, notify
from earbrief.ingest import new_client
from earbrief.publish import episode_title
from earbrief.tts import DEFAULT_AUDIO_DIR

DB_SUFFIX = "_staging"
HEALTH_WAIT_SECONDS = 60.0
DEFAULT_BASE_URL = "http://localhost:8000"


class StagingError(Exception):
    """A check failed; the message is one line and never holds the token."""


def refusal(env: dict[str, str] | os._Environ[str], url: str) -> str | None:
    """Why ``reset`` must not run, or None when it may."""
    if env.get("EARBRIEF_STAGING") != "1":
        return "EARBRIEF_STAGING is not 1"
    name = make_url(url).database or ""
    if not name.endswith(DB_SUFFIX):
        return f"the database name must end in {DB_SUFFIX}"
    return None


def clear_dir(path: Path) -> int:
    """Delete everything under ``path`` but not ``path`` itself (it may be a mount)."""
    count = 0
    if not path.is_dir():
        return 0
    for child in path.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
        count += 1
    return count


def reset(env: dict[str, str] | os._Environ[str] = os.environ) -> int:
    url = database_url()
    reason = refusal(env, url)
    if reason is not None:
        print(f"staging reset: refused: {reason}", file=sys.stderr)
        return 2
    audio_dir = Path(env.get("AUDIO_DIR") or DEFAULT_AUDIO_DIR)
    engine = create_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()
    removed = clear_dir(audio_dir)
    print(f"staging reset: schema emptied, {removed} audio entries removed")
    return 0


def _scrub(value: str, token: str) -> str:
    return value.replace(token, "***") if token else value


def feed_item_audio(feed_xml: str, episode_date: dt.date) -> str | None:
    """The enclosure URL of the feed item titled for ``episode_date``, or None.

    Raises :class:`StagingError` when the feed is not XML.
    """
    try:
        root = ET.fromstring(feed_xml)
    except ET.ParseError:
        raise StagingError("feed is not valid XML") from None
    title = episode_title(episode_date)
    for item in root.iter("item"):
        if (item.findtext("title") or "").strip() != title:
            continue
        enclosure = item.find("enclosure")
        return enclosure.get("url") if enclosure is not None else ""
    return None


def probe(
    episode_date: dt.date,
    *,
    base_url: str,
    token: str,
    client: httpx.Client,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Raise :class:`StagingError` unless the feed serves ``episode_date``'s audio."""
    base = base_url.rstrip("/")
    deadline = clock() + HEALTH_WAIT_SECONDS
    while True:
        try:
            if client.get(f"{base}/healthz").status_code == 200:
                break
        except httpx.HTTPError:
            pass
        if clock() >= deadline:
            raise StagingError(f"/healthz did not answer 200 within {HEALTH_WAIT_SECONDS:.0f}s")
        sleep(2.0)

    try:
        feed = client.get(f"{base}/feed.xml", params={"t": token})
    except httpx.HTTPError as exc:
        # Not chained or formatted: httpx errors can carry the URL, and the URL the token.
        raise StagingError(f"feed request failed ({type(exc).__name__})") from None
    if feed.status_code != 200:
        raise StagingError(f"/feed.xml answered {feed.status_code}")
    enclosure = feed_item_audio(feed.text, episode_date)
    if enclosure is None:
        raise StagingError(f"the feed has no item for {episode_date}")
    if not enclosure:
        raise StagingError(f"the item for {episode_date} has no enclosure")
    # The feed names itself by PUBLIC_BASE_URL; fetch from where the probe is.
    parts = urlsplit(enclosure)
    target = base + parts.path + (f"?{parts.query}" if parts.query else "")
    shown = _scrub(parts.path, token)
    try:
        audio = client.get(target)
    except httpx.HTTPError as exc:
        raise StagingError(f"enclosure request failed ({type(exc).__name__})") from None
    if audio.status_code != 200:
        raise StagingError(f"enclosure {shown} answered {audio.status_code}")
    if not audio.headers.get("content-type", "").startswith("audio/"):
        raise StagingError(f"enclosure {shown} is not audio")
    if not audio.content:
        raise StagingError(f"enclosure {shown} is empty")


def alert_message(sha: str, step: str) -> str:
    return f"earbrief staging check failed at {step} for {sha}. Production was not deployed."


async def send_alert(sha: str, step: str, *, client: httpx.AsyncClient | None = None) -> int:
    config = AlertConfig.from_env()
    if config is None:
        print("staging alert: NTFY_TOPIC is not set; nothing sent", file=sys.stderr)
        return 2
    owned = client is None
    http = client or new_client()
    try:
        await notify(http, config, alert_message(sha, step), title="earbrief staging check")
    except AlertError as exc:
        print(f"staging alert: not delivered: {exc}", file=sys.stderr)
        return 1
    finally:
        if owned:
            await http.aclose()
    print("staging alert: sent")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    client: httpx.Client | None = None,
    async_client: httpx.AsyncClient | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.staging", description="The pre-deploy staging check."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("reset", help="empty the staging schema and AUDIO_DIR")
    probe_cmd = commands.add_parser("probe", help="check the feed serves the date's audio")
    probe_cmd.add_argument("--date", type=dt.date.fromisoformat, required=True)
    probe_cmd.add_argument("--base-url", default=DEFAULT_BASE_URL)
    alert_cmd = commands.add_parser("alert", help="push: the staging check failed")
    alert_cmd.add_argument("--sha", required=True)
    alert_cmd.add_argument("--step", required=True)
    args = parser.parse_args(argv)

    if args.command == "reset":
        return reset()
    if args.command == "alert":
        return asyncio.run(send_alert(args.sha, args.step, client=async_client))

    token = os.environ.get("FEED_TOKEN", "")
    if not token:
        print("staging probe: failed: FEED_TOKEN is not set", file=sys.stderr)
        return 1
    http = client or httpx.Client(timeout=30.0)
    try:
        probe(args.date, base_url=args.base_url, token=token, client=http)
    except StagingError as exc:
        print(f"staging probe: failed: {_scrub(str(exc), token)}")
        return 1
    finally:
        if client is None:
            http.close()
    print(f"staging probe: ok {args.date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
