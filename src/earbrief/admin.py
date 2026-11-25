"""Operator commands that change the running service's state from a shell.

``python -m earbrief.admin rotate-feed-token`` issues a new feed token and
prints it. The token it replaces keeps working for seven days
(:data:`earbrief.feed_tokens.GRACE`), long enough to paste the new feed URL
into the podcast app, and then 404s. No restart is needed: the web service
reads the tokens from the database on every request.

The first rotation reads the token it retires from ``FEED_TOKEN``, so run it
where that is set to the service's value. Leave ``FEED_TOKEN`` set on the
service afterwards: it stays the feed's on/off switch.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager

from sqlalchemy import Connection, create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import feed_tokens
from earbrief.db import database_url, display_database_url

#: Opens the transaction a command runs in. Tests hand in their rolled-back one.
Transaction = Callable[[], AbstractContextManager[Connection]]


@contextmanager
def _database() -> Iterator[Connection]:
    engine = create_engine(database_url(), poolclass=NullPool)
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def rotate_feed_token(begin: Transaction, now: dt.datetime) -> int:
    env_token = os.environ.get("FEED_TOKEN") or None
    try:
        with begin() as conn:
            rotation = feed_tokens.rotate(conn, env_token, now)
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    except feed_tokens.UnknownCurrentTokenError as exc:
        print(exc, file=sys.stderr)
        return 2

    # The token alone on stdout, so it can be captured; the rest is for people.
    print(rotation.token)
    base = os.environ.get("PUBLIC_BASE_URL")
    if base:
        print(f"feed URL: {base.rstrip('/')}/feed.xml?t={rotation.token}", file=sys.stderr)
    until = rotation.old_expires_at.isoformat(timespec="seconds")
    print(f"the previous token keeps working until {until}", file=sys.stderr)
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    begin: Transaction = _database,
    now: dt.datetime | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.admin", description="Operator commands for earbrief."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "rotate-feed-token",
        help="issue a new feed token; the old one keeps working for 7 days, then 404s",
    )
    parser.parse_args(argv)
    return rotate_feed_token(begin, now or dt.datetime.now(dt.UTC))


if __name__ == "__main__":
    sys.exit(main())
