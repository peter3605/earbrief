"""EAR-66 tester probes for the admin listeners view (docs/specs/admin-listeners.md).

Covers: the page itself shows each row's status, sign-up date, topics, last episode, costs, rating
rate and failed runs; isolation both ways between two listeners with data (EI-4); the rating rate
counts only published episodes' story segments inside the 30-day window; a newer unpublished
episode is not the last episode on the page; the admin token never appears on either admin page
with a sort set.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from sqlalchemy import Connection

from earbrief import listener_report
from test_admin_auth import ADMIN, client_for, make_config
from test_listener_report import TODAY, Hist, ago, by_name, hist, new_listener, topic, world
from test_metrics import at

__all__ = ["hist", "world"]  # fixtures re-used from test_listener_report


def page(conn: Connection, tmp_path: Path, **params: str) -> str:
    with client_for(conn, make_config(tmp_path), today=TODAY) as client:
        response = client.get("/admin/listeners", params={"t": ADMIN, **params})
    assert response.status_code == 200
    return response.text


def row_html(text: str, listener_id: int, name: str) -> str:
    start = text.index(f"<td>{listener_id} {name}</td>")
    return text[start : text.index("</tr>", start)]


def test_the_page_shows_every_column_of_every_row(
    conn: Connection, world: dict[str, int], tmp_path: Path
) -> None:
    text = page(conn, tmp_path)
    ada = row_html(text, world["ada"], "ada")
    assert "<td>active</td>" in ada
    assert "<td>2026-10-01</td>" in ada
    assert "<td>Apple art, Zebra sports</td>" in ada
    assert "2026-11-17 Tuesday, 17 November 2026" in ada
    assert "2026-11-19" not in ada  # the newer failed episode
    assert "<td>$0.12</td>" in ada and "<td>$0.19</td>" in ada
    assert "<td>67%</td>" in ada
    assert "<td>0</td>" in ada and "<td>1</td>" in ada

    primary = row_html(text, 1, "primary")
    assert "<td>primary</td>" in primary
    assert "<td>$0.50</td>" in primary and "<td>$1.50</td>" in primary
    assert "<td>50%</td>" in primary

    cleo = row_html(text, world["cleo"], "cleo")
    assert "<td>active (onboarding)</td>" in cleo
    assert "<td>Cleo only</td>" in cleo
    assert cleo.count("<td>—</td>") == 2  # last episode and rating rate
    assert cleo.count("<td>$0.00</td>") == 2


def test_two_listeners_with_data_each_see_only_their_own(conn: Connection, hist: Hist) -> None:
    a = new_listener(conn, "ada")
    b = new_listener(conn, "bea")
    hist.run_for(a, ago(1), at(ago(1), 9), cost=40.0, outcome="script")
    hist.run_for(a, ago(2), at(ago(2), 9), cost=4.0)
    hist.run_for(b, ago(20), at(ago(20), 9), cost=9.0, outcome="tts")
    hist.episode_for(a, ago(2), [(1, False), (1, False)], status="published")
    hist.episode_for(b, ago(20), [(-1, False), (None, False), (None, False), (None, False)])
    topic(conn, "zz_a", "Alpha", a)
    topic(conn, "zz_b", "Beta", b)
    rows = by_name(listener_report.listener_rows(conn, TODAY))
    ra, rb = rows["ada"], rows["bea"]
    assert (ra.cost_7d_cents, ra.cost_30d_cents, ra.failed_7d, ra.failed_30d) == (44.0, 44.0, 1, 1)
    assert (rb.cost_7d_cents, rb.cost_30d_cents, rb.failed_7d, rb.failed_30d) == (0.0, 9.0, 0, 1)
    assert ra.rating_rate == 1.0 and rb.rating_rate == 0.25
    assert ra.topics == ("Alpha",) and rb.topics == ("Beta",)
    assert ra.last_episode_date == ago(2) and rb.last_episode_date == ago(20)
    primary = rows["primary"]
    assert primary.cost_30d_cents == 0 and primary.rating_rate is None
    assert primary.last_episode_date is None and primary.failed_30d == 0


def test_the_rating_rate_counts_only_published_episodes_in_the_window(
    conn: Connection, hist: Hist
) -> None:
    a = new_listener(conn, "ada")
    hist.episode_for(a, ago(29), [(1, False), (None, False)])  # in: 1 of 2
    hist.episode_for(a, ago(30), [(1, False), (1, False), (1, False)])  # outside the 30 days
    hist.episode_for(a, ago(1), [(1, False), (1, False)], status="failed")  # not published
    row = by_name(listener_report.listener_rows(conn, TODAY))["ada"]
    assert row.rating_rate == 0.5
    assert row.last_episode_date == ago(29)


def test_runs_with_today_and_the_future_edge(conn: Connection, hist: Hist) -> None:
    a = new_listener(conn, "ada")
    hist.run_for(a, TODAY, at(TODAY, 9), cost=5.0, outcome="script")
    hist.run_for(a, TODAY + dt.timedelta(days=1), at(TODAY, 10), cost=70.0)
    row = by_name(listener_report.listener_rows(conn, TODAY))["ada"]
    assert (row.cost_7d_cents, row.cost_30d_cents) == (5.0, 5.0)
    assert (row.failed_7d, row.failed_30d) == (1, 1)


def test_the_token_is_on_neither_admin_page_with_a_sort(
    conn: Connection, world: dict[str, int], tmp_path: Path
) -> None:
    config = make_config(tmp_path)
    with client_for(conn, config, today=TODAY) as client:
        admin = client.get("/admin", params={"t": ADMIN})
        listeners = client.get("/admin/listeners", params={"t": ADMIN, "sort": "cost_7d"})
    assert admin.status_code == listeners.status_code == 200
    assert "<code>/admin/listeners</code>" in admin.text
    assert ADMIN not in admin.text and ADMIN not in listeners.text
    assert ADMIN not in listeners.headers.get("location", "")
