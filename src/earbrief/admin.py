"""Operator commands that change the running service's state from a shell.

``python -m earbrief.admin rotate-feed-token`` issues a new feed token and
prints it. The token it replaces keeps working for seven days
(:data:`earbrief.feed_tokens.GRACE`), long enough to paste the new feed URL
into the podcast app, and then 404s. No restart is needed: the web service
reads the tokens from the database on every request.

The first rotation reads the token it retires from ``FEED_TOKEN``, so run it
where that is set to the service's value. Leave ``FEED_TOKEN`` set on the
service afterwards: it stays the feed's on/off switch. ``--listener NAME``
rotates another listener's token instead of the primary listener's.

``python -m earbrief.admin add-listener NAME`` adds a listener (EAR-B11) with
their own feed token, profile and preference rules, and prints the token. From
the next morning's run on they get an episode of their own, picked from the
same day's stories. ``--interests FILE`` answers their setup conversation from
a file shaped like ``config/interests.md``: it seeds their profile and their
rules exactly as ``/setup`` does, which takes the LLM provider (``LLM_PROVIDER``,
``PREFERENCES_MODEL``, ``EMBED_MODEL``). Without it they start on the general
brief, as the primary listener did before setup.

``python -m earbrief.admin why --date YYYY-MM-DD`` prints why each candidate
story was or was not in that day's episode (EAR-39), best score first, from the
log the script stage writes (:mod:`earbrief.candidates`). ``--listener NAME``
picks whose episode (default: the primary listener) and ``--grep TEXT`` keeps
the stories whose title contains it, ignoring case.

``python -m earbrief.admin add-user [--admin] [--listener primary|ID]`` adds an
active account (EAR-54). The email is typed at a prompt, never an argument, so it
stays out of shell history. ``--listener`` ties the account to a listener (``primary``
is listener 1); without it the account only signs in.
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import anyio
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from earbrief import accounts, candidates, feed_tokens, llm, preferences
from earbrief import profile as profiles
from earbrief.db import database_url, display_database_url
from earbrief.listeners import PRIMARY, ListenerError, by_name, create

#: Opens the transaction a command runs in. Tests hand in their rolled-back one.
Transaction = Callable[[], AbstractContextManager[Connection]]


@contextmanager
def _database() -> Iterator[Connection]:
    engine = create_engine(database_url(), poolclass=NullPool, hide_parameters=True)
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def _print_token(token: str) -> None:
    # The token alone on stdout, so it can be captured; the rest is for people.
    print(token)
    base = os.environ.get("PUBLIC_BASE_URL")
    if base:
        print(f"feed URL: {base.rstrip('/')}/feed.xml?t={token}", file=sys.stderr)


def rotate_feed_token(begin: Transaction, now: dt.datetime, listener: str | None = None) -> int:
    env_token = os.environ.get("FEED_TOKEN") or None
    try:
        with begin() as conn:
            listener_id = by_name(conn, listener).id if listener else PRIMARY
            rotation = feed_tokens.rotate(conn, env_token, now, listener_id=listener_id)
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    except (feed_tokens.UnknownCurrentTokenError, ListenerError) as exc:
        print(exc, file=sys.stderr)
        return 2

    _print_token(rotation.token)
    if rotation.old_expires_at is not None:
        until = rotation.old_expires_at.isoformat(timespec="seconds")
        print(f"the previous token keeps working until {until}", file=sys.stderr)
    return 0


#: What :func:`add_listener` calls to answer the setup conversation. Tests hand in a fake.
Interpret = Callable[
    [str, Sequence[str], Sequence[str]],
    tuple[preferences.Parsed, profiles.Seed | None],
]


def interpret_from_env(
    text_raw: str, known: Sequence[str], arm_topics: Sequence[str]
) -> tuple[preferences.Parsed, profiles.Seed | None]:
    """Parse and embed a setup answer with the configured provider, as ``/setup`` does."""
    client = llm.client_from_env(preferences.RESPONDERS)
    return anyio.run(
        functools.partial(
            profiles.interpret_setup,
            client,
            text_raw,
            known_topics=known,
            arm_topics=arm_topics,
            parse_model=os.environ.get("PREFERENCES_MODEL") or "small",
            embed_model=os.environ.get("EMBED_MODEL") or "embed",
            budget=llm.TokenBudget.from_env(),
        )
    )


def add_listener(
    begin: Transaction,
    now: dt.datetime,
    name: str,
    interests: Path | None = None,
    interpret: Interpret = interpret_from_env,
) -> int:
    """Add a listener with a feed token and a profile, seeded from ``interests`` if given.

    All or nothing: a setup answer that cannot be parsed leaves no listener
    behind, so the command can simply be run again.
    """
    text_raw = None
    if interests is not None:
        try:
            want, dont_want = profiles.answers_from_markdown(interests.read_text(encoding="utf-8"))
        except OSError as exc:
            print(f"cannot read {interests}: {exc}", file=sys.stderr)
            return 2
        if not want.strip():
            print(
                f"{interests} lists nothing under '{profiles.WANT_HEADING}'; nothing to seed from",
                file=sys.stderr,
            )
            return 2
        text_raw = preferences.setup_text(want, dont_want)
    seeded = False
    try:
        with begin() as conn:
            listener = create(conn, name)
            rotation = feed_tokens.rotate(conn, None, now, listener_id=listener.id)
            # The profile row exists from the start, unseeded: the general brief.
            conn.execute(
                text("INSERT INTO profile (listener_id) VALUES (:id)"), {"id": listener.id}
            )
            if text_raw is not None:
                known = preferences.known_topics(conn)
                arm_topics = profiles.arm_topics(conn, listener_id=listener.id)
                parsed, seed = interpret(text_raw, known, arm_topics)
                profiles.apply_setup(conn, text_raw, parsed, seed, listener_id=listener.id)
                seeded = seed is not None
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    except ListenerError as exc:
        print(exc, file=sys.stderr)
        return 2
    except Exception as exc:  # the parse failed; nothing was written
        print(f"setup answer not interpreted, no listener added: {exc}", file=sys.stderr)
        return 1

    _print_token(rotation.token)
    if text_raw is None:
        state = "unseeded: the general brief until their setup is answered"
    elif seeded:
        state = "profile seeded from " + str(interests)
    else:
        state = "rules from " + str(interests) + ", but no interests to seed the profile with"
    print(f"listener {listener.name} (id {listener.id}) added; {state}", file=sys.stderr)
    return 0


def why(
    begin: Transaction,
    episode_date: dt.date,
    listener: str | None = None,
    grep: str | None = None,
) -> int:
    """Print one line per candidate story of ``episode_date``: how it fared and why."""
    try:
        with begin() as conn:
            listener_id = by_name(conn, listener).id if listener else PRIMARY
            rows = candidates.for_day(conn, listener_id, episode_date, grep=grep)
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    except ListenerError as exc:
        print(exc, file=sys.stderr)
        return 2

    if not rows:
        what = f" matching {grep!r}" if grep else ""
        print(f"no candidate log for {episode_date.isoformat()}{what}")
        return 0
    for row in rows:
        score = f"{row.score:.3f}" if row.score is not None else "-"
        position = f"#{row.position}" if row.position is not None else "-"
        extra = " ".join(f"{k}={v}" for k, v in row.detail.items())
        print(
            f"{score:>6}  {row.outcome:<18} {position:>3}  {row.sources} src  "
            f"trust {row.max_trust}  {row.topic or '-'}  {row.title}"
            + (f"  [{extra}]" if extra else "")
        )
    return 0


def add_user(
    begin: Transaction, now: dt.datetime, *, is_admin: bool = False, listener: str | None = None
) -> int:
    """Add an active user, reading the email from a prompt. Exit 2 with one line on bad input."""
    email = accounts.normalize_email(input("Email: "))
    if email is None:
        print("that is not a valid email address", file=sys.stderr)
        return 2
    listener_id: int | None = None
    if listener is not None:
        if listener == "primary":
            listener_id = PRIMARY
        elif listener.isdecimal():
            listener_id = int(listener)
        else:
            print(f"--listener must be 'primary' or an id, not {listener!r}", file=sys.stderr)
            return 2
    try:
        with begin() as conn:
            if listener_id is not None:
                known = conn.execute(
                    text("SELECT 1 FROM listeners WHERE id = :id"), {"id": listener_id}
                ).scalar()
                if known is None:
                    print(f"there is no listener {listener_id}", file=sys.stderr)
                    return 2
                taken = conn.execute(
                    text("SELECT 1 FROM users WHERE listener_id = :id"), {"id": listener_id}
                ).scalar()
                if taken is not None:
                    print(f"listener {listener_id} already has a user", file=sys.stderr)
                    return 2
            user_id = accounts.add_user(
                conn, email, status="active", is_admin=is_admin, listener_id=listener_id, now=now
            )
    except OperationalError as exc:
        print(f"cannot reach {display_database_url()}: {exc}", file=sys.stderr)
        return 1
    except accounts.AccountError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"user {user_id} added", file=sys.stderr)
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    begin: Transaction = _database,
    now: dt.datetime | None = None,
    interpret: Interpret = interpret_from_env,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m earbrief.admin", description="Operator commands for earbrief."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    rotate = commands.add_parser(
        "rotate-feed-token",
        help="issue a new feed token; the old one keeps working for 7 days, then 404s",
    )
    rotate.add_argument(
        "--listener", metavar="NAME", help="whose token to rotate (default: the primary listener)"
    )
    add = commands.add_parser(
        "add-listener",
        help="add a listener with their own feed token, profile and preferences",
    )
    add.add_argument("name", help="lowercase letters, digits, '-' or '_'")
    add.add_argument(
        "--interests",
        type=Path,
        metavar="FILE",
        help="answer their setup from a file shaped like config/interests.md (calls the LLM)",
    )
    explain = commands.add_parser(
        "why", help="print why each candidate story was or was not in a day's episode"
    )
    explain.add_argument("--date", required=True, type=dt.date.fromisoformat, metavar="YYYY-MM-DD")
    explain.add_argument(
        "--listener", metavar="NAME", help="whose episode (default: the primary listener)"
    )
    explain.add_argument(
        "--grep", metavar="TEXT", help="only stories whose title contains TEXT, ignoring case"
    )
    user = commands.add_parser(
        "add-user", help="add an active account; the email is read from a prompt"
    )
    user.add_argument("--admin", action="store_true", help="make the user an admin")
    user.add_argument(
        "--listener", metavar="primary|ID", help="tie the user to this listener (primary is 1)"
    )
    args = parser.parse_args(argv)
    now = now or dt.datetime.now(dt.UTC)
    if args.command == "why":
        return why(begin, args.date, args.listener, args.grep)
    if args.command == "add-user":
        return add_user(begin, now, is_admin=args.admin, listener=args.listener)
    if args.command == "add-listener":
        return add_listener(begin, now, args.name, args.interests, interpret)
    return rotate_feed_token(begin, now, args.listener)


if __name__ == "__main__":
    sys.exit(main())
