"""EAR-66: the admin listeners view (docs/specs/admin-listeners.md).

Covers: access (no token, wrong token, ADMIN_TOKEN unset and a listener's session without the token
are 404 before any connection); the rows (status, sign-up date, alphabetical topics, last published
episode, 7 and 30 day cost, rating rate, failed runs); isolation between listeners; the sort and
an unknown sort; the totals with the deleted accounts' spend; a fixed number of queries; escaping;
and the link from /admin.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, event, text

from conftest import NewSource
from earbrief import accounts, listener_report, listeners
from earbrief.guards import SpendConfig
from earbrief.web import create_app
from earbrief.web.app import SESSION_COOKIE
from test_admin_auth import ADMIN, FEED, UNREACHABLE, client_for, make_config
from test_metrics import History, at

TODAY = dt.date(2026, 11, 20)
NOW = dt.datetime(2026, 11, 20, 12, tzinfo=dt.UTC)


def ago(days: int) -> dt.date:
    return TODAY - dt.timedelta(days=days)


def new_listener(
    conn: Connection, name: str, *, started: bool = True, email: str | None = None
) -> int:
    lid = listeners.create(conn, name).id
    if started:
        conn.execute(text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": lid})
    else:
        conn.execute(text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": lid})
    if email:
        accounts.add_user(conn, email, status="active", now=NOW, listener_id=lid)
    return lid


class Hist(History):
    """``History`` that can write for any listener."""

    def episode_for(self, listener: int, *args: object, **kw: object) -> int:
        eid = self.episode(*args, **kw)  # type: ignore[arg-type]
        self.conn.execute(
            text("UPDATE episodes SET listener_id = :l WHERE id = :e"), {"l": listener, "e": eid}
        )
        return eid

    def run_for(self, listener: int, *args: object, **kw: object) -> None:
        rid = self.run(*args, **kw)  # type: ignore[arg-type]
        self.conn.execute(
            text("UPDATE pipeline_runs SET listener_id = :l WHERE id = :r"),
            {"l": listener, "r": rid},
        )


@pytest.fixture
def hist(conn: Connection, new_source: NewSource) -> Hist:
    return Hist(conn, new_source)


def topic(conn: Connection, key: str, name: str, listener: int) -> None:
    conn.execute(
        text("""
            INSERT INTO topics (key, name, description, position)
            VALUES (:k, :n, 'd', 900) ON CONFLICT (key) DO NOTHING
        """),
        {"k": key, "n": name},
    )
    conn.execute(
        text("INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, :k)"),
        {"l": listener, "k": key},
    )


@pytest.fixture
def world(conn: Connection, hist: Hist) -> dict[str, int]:
    ada = new_listener(conn, "ada", email="ada@example.test")
    cleo = new_listener(conn, "cleo", started=False, email="cleo@example.test")
    conn.execute(
        text("UPDATE users SET created_at = :c WHERE listener_id = :l"),
        {"l": ada, "c": dt.datetime(2026, 10, 1, 9, tzinfo=dt.UTC)},
    )
    topic(conn, "zz_sports", "Zebra sports", ada)
    topic(conn, "zz_art", "Apple art", ada)
    topic(conn, "zz_cleo", "Cleo only", cleo)

    # The primary: 8 days ago (30 days only), 30 days ago (neither), one failed run yesterday.
    hist.run_for(1, ago(8), at(ago(8), 9), cost=100.0)
    hist.run_for(1, ago(30), at(ago(30), 9), cost=999.0, outcome="script")
    hist.run_for(1, ago(1), at(ago(1), 9), cost=50.0, outcome="script")
    hist.episode_for(1, ago(2), [(1, False), (None, False)], status="published")

    # Ada: a published episode, then a newer failed one, which must not show as the last.
    hist.episode_for(ada, ago(3), [(1, False), (-1, False), (None, False)], status="published")
    hist.episode_for(ada, ago(1), [], status="failed")
    hist.run_for(ada, ago(3), at(ago(3), 9), cost=12.0)
    hist.run_for(ada, ago(10), at(ago(10), 9), cost=7.25, outcome="tts")
    return {"ada": ada, "cleo": cleo}


def by_name(rows: list[listener_report.ListenerRow]) -> dict[str, listener_report.ListenerRow]:
    return {r.name: r for r in rows}


# ── Access ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "params",
    [{}, {"t": ""}, {"t": "wrong"}, {"t": FEED}],
    ids=["missing", "empty", "wrong", "feed"],
)
def test_without_the_admin_token_it_is_404_before_any_connection(
    tmp_path: Path, params: dict[str, str]
) -> None:
    with TestClient(create_app(make_config(tmp_path), engine=UNREACHABLE)) as client:
        response = client.get("/admin/listeners", params=params)
    assert response.status_code == 404
    assert response.json() == client.get("/no-such-page").json()


def test_with_admin_token_unset_nothing_opens_it(tmp_path: Path) -> None:
    app = create_app(make_config(tmp_path, admin_token=None), engine=UNREACHABLE)
    with TestClient(app) as client:
        for params in ({}, {"t": ""}, {"t": "None"}, {"t": ADMIN}):
            assert client.get("/admin/listeners", params=params).status_code == 404


def test_a_listener_session_without_the_token_is_404(conn: Connection, tmp_path: Path) -> None:
    lid = new_listener(conn, "ada", email="ada@example.test")
    uid = conn.execute(text("SELECT id FROM users WHERE listener_id = :l"), {"l": lid}).scalar_one()
    conn.execute(text("UPDATE users SET is_admin = true WHERE id = :u"), {"u": uid})
    session = accounts.create_session(conn, uid, now=NOW)
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        client.cookies.set(SESSION_COOKIE, session)
        assert client.get("/admin/listeners").status_code == 404
        assert client.get("/admin/listeners", params={"t": "wrong"}).status_code == 404
    # And with a session cookie and an engine that refuses connections, still 404 first.
    with TestClient(create_app(make_config(tmp_path), engine=UNREACHABLE)) as client:
        client.cookies.set(SESSION_COOKIE, session)
        assert client.get("/admin/listeners").status_code == 404


# ── Rows ───────────────────────────────────────────────────────────────────


def test_rows_for_the_primary_a_user_and_an_onboarding_listener(
    conn: Connection, world: dict[str, int]
) -> None:
    rows = by_name(listener_report.listener_rows(conn, TODAY))
    assert len(rows) == 3

    primary = rows["primary"]
    assert primary.status == "primary"
    assert primary.cost_7d_cents == 50.0  # the 8-day-old and 30-day-old runs are outside
    assert primary.cost_30d_cents == 150.0
    assert (primary.failed_7d, primary.failed_30d) == (1, 1)
    assert primary.topics == ()
    assert primary.last_episode_date == ago(2)

    ada = rows["ada"]
    assert ada.status == "active"
    assert ada.signed_up == dt.date(2026, 10, 1)
    assert ada.topics == ("Apple art", "Zebra sports")
    assert ada.last_episode_date == ago(3)  # not the newer failed episode
    assert ada.last_episode_title == "Tuesday, 17 November 2026"
    assert (ada.cost_7d_cents, ada.cost_30d_cents) == (12.0, 19.25)
    assert (ada.failed_7d, ada.failed_30d) == (0, 1)
    assert ada.rating_rate == pytest.approx(2 / 3)
    assert (ada.cost_7d, ada.rating) == ("$0.12", "67%")

    cleo = rows["cleo"]
    assert cleo.status == "active (onboarding)"
    assert cleo.topics == ("Cleo only",)
    assert cleo.last_episode_date is None
    assert cleo.rating_rate is None and cleo.rating == "—"
    assert cleo.cost_30d == "$0.00"


def test_a_listener_without_a_user_is_no_account(conn: Connection) -> None:
    new_listener(conn, "orphan")
    row = by_name(listener_report.listener_rows(conn, TODAY))["orphan"]
    assert row.status == "no account"


def test_window_edges_are_by_episode_date(conn: Connection, hist: Hist) -> None:
    lid = new_listener(conn, "ada")
    for days, cost in ((0, 1.0), (6, 2.0), (7, 4.0), (29, 8.0), (30, 16.0)):
        hist.run_for(lid, ago(days), at(ago(days), 9), cost=cost)
    row = by_name(listener_report.listener_rows(conn, TODAY))["ada"]
    assert row.cost_7d_cents == 3.0
    assert row.cost_30d_cents == 15.0


def test_one_listeners_data_never_shows_in_another(conn: Connection, hist: Hist) -> None:
    a = new_listener(conn, "ada")
    b = new_listener(conn, "bea")
    hist.run_for(a, ago(1), at(ago(1), 9), cost=40.0, outcome="script")
    hist.episode_for(a, ago(1), [(1, False)], status="published")
    topic(conn, "zz_iso", "Isolated", a)
    row = by_name(listener_report.listener_rows(conn, TODAY))["bea"]
    assert row.cost_30d_cents == 0 and row.failed_30d == 0
    assert row.last_episode_date is None and row.rating_rate is None and row.topics == ()
    assert b != a


# ── Sort ───────────────────────────────────────────────────────────────────


@pytest.fixture
def costs(conn: Connection, hist: Hist) -> dict[str, int]:
    ids = {n: new_listener(conn, n) for n in ("ada", "bea", "cleo")}
    hist.run_for(ids["ada"], ago(10), at(ago(10), 9), cost=500.0)  # most over 30 days
    hist.run_for(ids["bea"], ago(1), at(ago(1), 9), cost=300.0)  # most over 7 days
    hist.run_for(ids["cleo"], ago(1), at(ago(1), 9), cost=300.0)  # ties with bea
    return ids


def test_default_and_cost_30d_sort_by_30_day_cost_then_id(
    conn: Connection, costs: dict[str, int]
) -> None:
    expected = ["ada", "bea", "cleo", "primary"]
    for sort in (None, "cost_30d"):
        kw = {} if sort is None else {"sort": sort}
        assert [r.name for r in listener_report.listener_rows(conn, TODAY, **kw)] == expected


def test_cost_7d_sorts_by_7_day_cost_with_ties_by_id(
    conn: Connection, costs: dict[str, int]
) -> None:
    rows = listener_report.listener_rows(conn, TODAY, sort="cost_7d")
    # bea and cleo tie at 300 and the zero-cost tie (primary, ada) goes by id.
    assert [r.name for r in rows] == ["bea", "cleo", "primary", "ada"]


def test_the_page_sorts_and_an_unknown_sort_is_the_default(
    conn: Connection, costs: dict[str, int], tmp_path: Path
) -> None:
    def order(**params: str) -> list[str]:
        with client_for(conn, make_config(tmp_path), today=TODAY) as client:
            response = client.get("/admin/listeners", params={"t": ADMIN, **params})
        assert response.status_code == 200
        page = response.text
        return sorted(("ada", "bea", "cleo"), key=lambda n: page.index(f">{costs[n]} {n}<"))

    assert order() == ["ada", "bea", "cleo"]
    assert order(sort="bogus") == order()
    assert order(sort="cost_7d") == ["bea", "cleo", "ada"]


def test_the_active_column_header_is_marked(
    conn: Connection, costs: dict[str, int], tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        default = client.get("/admin/listeners", params={"t": ADMIN}).text
        seven = client.get("/admin/listeners", params={"t": ADMIN, "sort": "cost_7d"}).text
    assert default.count('aria-sort="descending"') == 1
    assert seven.count('aria-sort="descending"') == 1
    assert 'aria-sort="descending"><a href="?sort=cost_30d"' in default
    assert 'href="?sort=cost_7d"' in default
    assert ADMIN not in default and ADMIN not in seven
    assert default.index('aria-sort="descending"') > default.index("Cost, 7 days")
    assert seven.index('aria-sort="descending"') < seven.index("Cost, 30 days")


# ── Totals ─────────────────────────────────────────────────────────────────


def test_totals_add_deleted_accounts_priced_as_spend(
    conn: Connection, world: dict[str, int]
) -> None:
    for day, tokens, chars in (
        (ago(2), 1_000_000, 10_000),
        (ago(20), 2_000_000, 0),
        (ago(40), 9, 9),
    ):
        conn.execute(
            text(
                "INSERT INTO retired_spend (episode_date, tokens, tts_characters) VALUES (:d,:t,:c)"
            ),
            {"d": day, "t": tokens, "c": chars},
        )
    spend = SpendConfig(cents_per_million_tokens=50.0, cents_per_thousand_characters=3.0)
    rows = listener_report.listener_rows(conn, TODAY)
    total = listener_report.totals(conn, TODAY, rows, spend=spend)
    assert total.deleted_cost_7d_cents == pytest.approx(50.0 + 30.0)
    assert total.deleted_cost_30d_cents == pytest.approx(50.0 + 30.0 + 100.0)
    assert total.cost_7d_cents == pytest.approx(sum(r.cost_7d_cents for r in rows) + 80.0)
    assert total.cost_30d_cents == pytest.approx(sum(r.cost_30d_cents for r in rows) + 180.0)
    assert (total.failed_7d, total.failed_30d) == (1, 2)


def test_the_page_shows_deleted_accounts_and_the_total(
    conn: Connection, world: dict[str, int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_CENTS_PER_MILLION_TOKENS", "100")
    conn.execute(
        text("INSERT INTO retired_spend (episode_date, tokens, tts_characters) VALUES (:d,:t,0)"),
        {"d": ago(2), "t": 1_000_000},
    )
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        page = client.get("/admin/listeners", params={"t": ADMIN}).text
    assert "Deleted accounts" in page and "All listeners" in page
    assert "<td>$1.00</td>" in page  # deleted, both windows
    assert "<td>$1.62</td>" in page  # 7 days: 0.50 + 0.12 + 1.00
    assert "<td>$2.69</td>" in page  # 30 days: 1.50 + 0.1925 + 1.00


# ── Queries, escaping, the page ────────────────────────────────────────────


def count_statements(conn: Connection, tmp_path: Path) -> int:
    seen: list[str] = []

    def before(_c, _cur, statement, *_a):
        seen.append(statement)

    event.listen(conn.engine, "before_cursor_execute", before)
    try:
        with client_for(conn, make_config(tmp_path), today=TODAY) as client:
            assert client.get("/admin/listeners", params={"t": ADMIN}).status_code == 200
    finally:
        event.remove(conn.engine, "before_cursor_execute", before)
    return len(seen)


def test_the_query_count_does_not_grow_with_the_listeners(
    conn: Connection, hist: Hist, tmp_path: Path
) -> None:
    for i in range(2):
        lid = new_listener(conn, f"l{i}", email=f"l{i}@example.test")
        topic(conn, f"zz_q{i}", f"Topic {i}", lid)
        hist.run_for(lid, ago(1), at(ago(1), 9), cost=1.0)
        hist.episode_for(lid, ago(1), [(1, False)], status="published")
    few = count_statements(conn, tmp_path)
    for i in range(2, 5):
        lid = new_listener(conn, f"l{i}", email=f"l{i}@example.test")
        topic(conn, f"zz_q{i}", f"Topic {i}", lid)
        hist.run_for(lid, ago(1), at(ago(1), 9), cost=1.0)
        hist.episode_for(lid, ago(1), [(1, False)], status="published")
    assert count_statements(conn, tmp_path) == few


def test_names_and_titles_are_escaped(
    conn: Connection, hist: Hist, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lid = new_listener(conn, "ada")
    # The name check keeps real names plain; drop it inside the rolled-back transaction.
    for (constraint,) in conn.execute(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'listeners'::regclass AND contype = 'c'"
        )
    ).all():
        conn.execute(text(f'ALTER TABLE listeners DROP CONSTRAINT "{constraint}"'))
    conn.execute(text("UPDATE listeners SET name = '<script>x</script>' WHERE id = :l"), {"l": lid})
    hist.episode_for(lid, ago(1), [(1, False)], status="published")
    monkeypatch.setattr(listener_report, "episode_title", lambda d: "<script>t</script>")
    topic(conn, "zz_esc", "<script>topic</script>", lid)
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        page = client.get("/admin/listeners", params={"t": ADMIN}).text
    assert "<script>" not in page
    assert "&lt;script&gt;x&lt;/script&gt;" in page
    assert "&lt;script&gt;t&lt;/script&gt;" in page
    assert "&lt;script&gt;topic&lt;/script&gt;" in page


def test_the_page_headers_and_no_email_or_token(
    conn: Connection, world: dict[str, int], tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        response = client.get("/admin/listeners", params={"t": ADMIN})
    assert response.headers["cache-control"] == "no-store"
    assert "noindex" in response.headers["x-robots-tag"]
    assert "ada@example.test" not in response.text and "@example.test" not in response.text
    assert FEED not in response.text
    assert ADMIN not in response.text
    assert "—" in response.text  # the onboarding listener's empty cells
    assert response.text.count("<caption>") == 1


def test_admin_names_the_page_as_text_and_no_page_carries_the_token(
    conn: Connection, tmp_path: Path
) -> None:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        page = client.get("/admin", params={"t": ADMIN}).text
        listeners = client.get("/admin/listeners", params={"t": ADMIN}).text
    assert "<code>/admin/listeners</code>" in page
    assert 'href="/admin/listeners' not in page
    assert ADMIN not in page and ADMIN not in listeners
