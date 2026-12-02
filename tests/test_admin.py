"""``python -m earbrief.admin why`` (EAR-39): the candidate log from a shell.

Covered: best score first with NULLs last, the title filter (case-insensitive),
the listener choice, and the one-line message for a date with no rows. The
command runs here in the test's rolled-back transaction.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, text

from earbrief import admin
from earbrief import candidates as candidate_log
from earbrief.candidates import Entry
from earbrief.cluster import cluster
from earbrief.listeners import PRIMARY, create
from test_script import DAY, Items
from test_script import items as items  # the fixture


@pytest.fixture
def begin(conn: Connection):
    @contextmanager
    def _begin() -> Iterator[Connection]:
        with conn.begin_nested():
            yield conn

    return _begin


def story_ids(conn: Connection, items: Items) -> dict[str, int]:
    items.add("Alpha wins the cup", importance=5)
    items.add("Beta Chess final", importance=4)
    items.add("Gamma storm warning", importance=3)
    items.add("Delta budget vote", importance=2)
    cluster(conn, episode_date=DAY)
    rows = conn.execute(
        text("SELECT i.title, st.id FROM stories st JOIN items i ON i.id = st.canonical_item_id")
    )
    return {title.split()[0]: story_id for title, story_id in rows}


def test_why_prints_best_score_first_with_missing_scores_last(
    conn: Connection, items: Items, begin, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = story_ids(conn, items)
    candidate_log.write(
        conn,
        PRIMARY,
        DAY,
        [
            Entry(ids["Alpha"], "not_selected", 0.2),
            Entry(ids["Beta"], "picked", 0.9, 1),
            Entry(ids["Gamma"], "claim_type", None, detail={"claim_type": "speculation"}),
            Entry(ids["Delta"], "exploration", 0.5, 4),
        ],
    )
    capsys.readouterr()

    assert admin.main(["why", "--date", DAY.isoformat()], begin=begin) == 0

    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[1] for line in lines] == [
        "picked",
        "exploration",
        "not_selected",
        "claim_type",
    ]
    assert lines[0].split()[0] == "0.900" and "#1" in lines[0] and "Beta Chess final" in lines[0]
    assert "#4" in lines[1]
    assert lines[3].split()[0] == "-" and "claim_type=speculation" in lines[3]
    assert "2 src" in lines[0] or "1 src" in lines[0]
    assert "trust 0.9" in lines[0]


def test_grep_filters_on_the_title_ignoring_case(
    conn: Connection, items: Items, begin, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = story_ids(conn, items)
    candidate_log.write(conn, PRIMARY, DAY, [Entry(i, "picked", 0.5, 1) for i in ids.values()])
    capsys.readouterr()

    assert admin.main(["why", "--date", DAY.isoformat(), "--grep", "cHeSs"], begin=begin) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and "Beta Chess final" in out[0]

    assert admin.main(["why", "--date", DAY.isoformat(), "--grep", "zzz"], begin=begin) == 0
    assert capsys.readouterr().out.count("\n") == 1


def test_listener_picks_whose_rows_are_printed(
    conn: Connection, items: Items, begin, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = story_ids(conn, items)
    guest = create(conn, "guest").id
    candidate_log.write(conn, PRIMARY, DAY, [Entry(ids["Alpha"], "picked", 0.9, 1)])
    candidate_log.write(conn, guest, DAY, [Entry(ids["Beta"], "preference_exclude", 0.4)])
    capsys.readouterr()

    assert admin.main(["why", "--date", DAY.isoformat()], begin=begin) == 0
    primary = capsys.readouterr().out
    assert admin.main(["why", "--date", DAY.isoformat(), "--listener", "guest"], begin=begin) == 0
    other = capsys.readouterr().out

    assert "Alpha" in primary and "Beta" not in primary
    assert "Beta" in other and "Alpha" not in other


def test_a_date_with_no_rows_prints_one_line_and_exits_zero(
    conn: Connection, begin, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin.main(["why", "--date", "2026-01-02"], begin=begin) == 0

    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "2026-01-02" in out


def test_an_unknown_listener_is_an_error(
    conn: Connection, begin, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin.main(["why", "--date", "2026-01-02", "--listener", "nobody"], begin=begin) == 2
    assert capsys.readouterr().err


# ── add-user (EAR-54) ───────────────────────────────────────────────────────


def run_add_user(begin, monkeypatch: pytest.MonkeyPatch, email: str, *args: str) -> int:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("builtins.input", lambda *_: email)
    return admin.main(["add-user", *args], begin=begin)


def stored_users(conn: Connection):  # type: ignore[no-untyped-def]
    return conn.execute(
        text("SELECT email, status, listener_id, is_admin, activated_at FROM users")
    ).all()


def test_add_user_adds_an_active_user_with_a_normalized_email(
    conn: Connection, begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_add_user(begin, monkeypatch, "  Ada@Example.TEST ") == 0
    ((email, status, listener_id, is_admin, activated),) = stored_users(conn)
    assert (email, status, listener_id, is_admin) == ("ada@example.test", "active", None, False)
    assert activated is not None


def test_add_user_links_the_primary_listener_and_can_make_an_admin(
    conn: Connection, begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_add_user(begin, monkeypatch, "a@x.test", "--admin", "--listener", "primary") == 0
    ((_, _, listener_id, is_admin, _),) = stored_users(conn)
    assert (listener_id, is_admin) == (PRIMARY, True)


@pytest.mark.parametrize(
    ("email", "args", "message"),
    [
        ("not an email", [], "not a valid email"),
        ("taken@x.test", [], "already a user"),
        ("b@x.test", ["--listener", "999999"], "no listener 999999"),
        ("b@x.test", ["--listener", "primary"], "already has a user"),
        ("b@x.test", ["--listener", "nope"], "primary"),
    ],
)
def test_add_user_exits_2_with_one_line(
    conn: Connection,
    begin,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    email: str,
    args: list[str],
    message: str,
) -> None:
    assert run_add_user(begin, monkeypatch, "taken@x.test", "--listener", "primary") == 0
    capsys.readouterr()
    assert run_add_user(begin, monkeypatch, email, *args) == 2
    err = capsys.readouterr().err
    assert message in err and len(err.strip().splitlines()) == 1
    assert len(stored_users(conn)) == 1
