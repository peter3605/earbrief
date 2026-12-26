"""``listeners.build_order``: who a run builds first (EAR-B39, decision 0028).

Covers "Who goes first" in ``docs/specs/run-concurrency.md``: the primary, then the longest wait,
then the date-keyed rotation; a listener never published; ``skipped``, ``failed`` and half-built
episodes, and ones from the date being built on, not counting. The runs that use it are in
``test_build_order_run``.
"""

from __future__ import annotations

import datetime as dt
import hashlib

from sqlalchemy import Connection, text

from earbrief.listeners import PRIMARY, Listener, build_order, create
from test_script import DAY

STARTED = dt.date(2026, 1, 10)


def ago(days: int) -> dt.date:
    return DAY - dt.timedelta(days=days)


def add(conn: Connection, name: str, started: dt.date = STARTED) -> Listener:
    listener = create(conn, name)
    conn.execute(
        text("UPDATE listeners SET started_at = :s WHERE id = :l"),
        {"s": dt.datetime.combine(started, dt.time(12), dt.UTC), "l": listener.id},
    )
    return listener


def episode(conn: Connection, who: Listener, day: dt.date, status: str = "published") -> None:
    conn.execute(
        text("INSERT INTO episodes (listener_id, episode_date, status) VALUES (:l, :d, :s)"),
        {"l": who.id, "d": day, "s": status},
    )


def order(conn: Connection, people: list[Listener], day: dt.date = DAY) -> list[Listener]:
    return build_order(conn, [(who, day) for who in people])


def by_hash(people: list[Listener], day: dt.date) -> list[Listener]:
    return sorted(
        people, key=lambda p: hashlib.sha256(f"{day.isoformat()}:{p.id}".encode()).hexdigest()
    )


def test_the_primary_is_first_then_the_longest_wait(conn: Connection) -> None:
    primary = Listener(PRIMARY, "primary")
    recent, older, oldest = (add(conn, n) for n in ("recent", "older", "oldest"))
    episode(conn, primary, ago(1))
    episode(conn, recent, ago(1))
    episode(conn, older, ago(2))
    episode(conn, older, ago(30))  # only the latest counts
    episode(conn, oldest, ago(3))

    assert order(conn, [recent, older, primary, oldest]) == [primary, oldest, older, recent]


def test_a_listener_never_published_waits_from_the_day_they_started(conn: Connection) -> None:
    new = add(conn, "new", ago(1))
    waiting = add(conn, "waiting", ago(20))
    served = add(conn, "served", ago(100))
    episode(conn, served, ago(10))

    assert order(conn, [new, served, waiting]) == [waiting, served, new]


def test_the_start_date_is_the_utc_date(conn: Connection) -> None:
    late, served = add(conn, "late"), add(conn, "served")
    # 23:30 on the 9th in New York is the 10th in UTC: the same wait as served's, so a tie.
    conn.execute(
        text("UPDATE listeners SET started_at = '2026-01-09T23:30-05:00' WHERE id = :l"),
        {"l": late.id},
    )
    episode(conn, served, dt.date(2026, 1, 10))
    conn.execute(text("SET LOCAL TimeZone = 'America/New_York'"))
    # A date whose tie-break puts served first, so a wait from the 9th would show.
    days = (DAY + dt.timedelta(days=n) for n in range(100))
    day = next(d for d in days if by_hash([late, served], d) == [served, late])

    assert order(conn, [late, served], day) == [served, late]


def test_only_an_episode_published_before_the_date_counts(conn: Connection) -> None:
    served = add(conn, "served")
    episode(conn, served, ago(5))
    others = []
    for n, status in enumerate(("skipped", "failed", "scripted", "rendered")):
        who = add(conn, f"w{n}")
        episode(conn, who, ago(9))
        episode(conn, who, ago(1), status)
        others.append(who)
    today, later = add(conn, "today"), add(conn, "later")
    for who, day in ((today, DAY), (later, DAY + dt.timedelta(days=1))):
        episode(conn, who, ago(8))
        episode(conn, who, day)

    found = order(conn, [served, *others, today, later])

    assert found[-1] == served
    assert found[:4] == by_hash(others, DAY)
    assert found[4:6] == by_hash([today, later], DAY)


def test_ties_rotate_by_date_and_do_not_depend_on_who_else_runs(conn: Connection) -> None:
    people = [add(conn, f"g{n}") for n in range(5)]
    days = [DAY + dt.timedelta(days=n) for n in range(10)]
    orders = [order(conn, people, day) for day in days]

    assert orders == [by_hash(people, day) for day in days]
    assert orders == [order(conn, people[::-1], day) for day in days]
    assert len({tuple(p.id for p in found) for found in orders}) > 1
    assert order(conn, people[1:], DAY) == [p for p in orders[0] if p != people[0]]


def test_each_listener_is_judged_by_their_own_date(conn: Connection) -> None:
    ahead, behind = add(conn, "ahead"), add(conn, "behind")
    episode(conn, ahead, ago(10))
    episode(conn, ahead, DAY)  # before their own date, DAY + 1
    episode(conn, behind, ago(5))

    found = build_order(conn, [(ahead, DAY + dt.timedelta(days=1)), (behind, DAY)])

    assert found == [behind, ahead]


def test_nobody_is_dropped(conn: Connection) -> None:
    gone = Listener(10**9, "gone")
    there = add(conn, "there")

    assert order(conn, [gone, there]) == [there, gone]
    assert order(conn, []) == []
