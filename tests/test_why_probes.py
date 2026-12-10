"""Tester probes for sources and why (EAR-B30a, ``docs/specs/segment-why.md``).

- **EI-4 through a real run**: a story backed by a feed and the primary's private newsletter.
  The guest's recorded ``detail.sources`` is the count they could see (1, the primary's is 2),
  and neither ``segment_why`` nor the guest's ``/listen`` page lists the newsletter or its link.
- **Escaping in the ``<details>`` block**: a URL with quotes and angle brackets cannot break out
  of ``href``, and an outlet name with markup and quotes is escaped.
- **EI-11**: a failure inside the terms code path (``score_terms`` callers) during the candidate
  log does not stop the episode; a rerun with working code writes the detail.
- **Fix round 1**: the statement watcher ``test_ingesting_listen_events_computes_no_why`` relies
  on does see ``segment_why``'s queries on the same connection, so that test can fail; and
  ``SegmentView`` carries no ``why``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import candidates as candidate_log
from earbrief.listeners import PRIMARY
from earbrief.llm import FakeLLMClient, TokenBudget
from earbrief.script import script
from earbrief.web.app import WebConfig
from earbrief.why import segment_why
from test_multi_listener import add_listener, client, listener_id, service_env, web_config
from test_player import config as config  # the fixture
from test_player import episode as episode  # the fixture
from test_private_items import LETTER_TITLE, story_with_newsletter
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY, answer
from test_web import TOKEN, published

__all__ = ["service_env", "web_config"]

LETTER_SOURCE = "Capital Briefing"


async def run_for(conn: Connection, listener: int) -> int:
    await script(
        conn,
        FakeLLMClient([answer()]),
        episode_date=DAY,
        config=SCRIPT_CONFIG,
        budget=TokenBudget(limit=10**7),
        listener_id=listener,
    )
    return conn.execute(
        text("SELECT id FROM episodes WHERE listener_id = :l AND episode_date = :d"),
        {"l": listener, "d": DAY},
    ).scalar_one()


def picked_detail(conn: Connection, listener: int) -> list[dict[str, Any]]:
    return [
        r[0]
        for r in conn.execute(
            text("""
                SELECT detail FROM candidate_outcomes
                WHERE listener_id = :l AND outcome IN ('picked', 'exploration')
            """),
            {"l": listener},
        )
    ]


@pytest.mark.anyio
async def test_the_recorded_sources_and_outlets_are_what_each_listener_can_see(
    conn: Connection,
    new_source: NewSource,
    capsys: pytest.CaptureFixture[str],
    web_config: WebConfig,
) -> None:
    story_with_newsletter(conn, new_source)
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    letter_url = conn.execute(
        text("SELECT r.url FROM raw_items r JOIN items i ON i.raw_item_id = r.id "
             "WHERE i.title = :t"),
        {"t": LETTER_TITLE},
    ).scalar_one()  # fmt: skip

    mine = await run_for(conn, PRIMARY)
    theirs = await run_for(conn, guest)

    (my_detail,) = picked_detail(conn, PRIMARY)
    (their_detail,) = picked_detail(conn, guest)
    assert my_detail["sources"] == 2
    assert their_detail["sources"] == 1

    (my_why,) = segment_why(conn, listener_id=PRIMARY, episode_id=mine).values()
    (their_why,) = segment_why(conn, listener_id=guest, episode_id=theirs).values()
    assert LETTER_SOURCE in [o.name for o in my_why.outlets]
    assert LETTER_SOURCE not in [o.name for o in their_why.outlets]
    assert letter_url not in json.dumps([o.url for o in their_why.outlets])
    assert their_why.independent_sources == 1 and their_why.recorded is True
    # The guest cannot read the primary's episode through the service either.
    assert segment_why(conn, listener_id=guest, episode_id=mine) == {}

    conn.execute(
        text("UPDATE segments SET start_ms = position * 1000, end_ms = position * 1000 + 900 "
             "WHERE episode_id = :e"),
        {"e": theirs},
    )  # fmt: skip
    published(conn, web_config, DAY, episode_id=theirs)
    with client(conn, web_config) as http:
        page = http.get(f"/listen/{theirs}", params={"t": token}).text
        primary_page = http.get(f"/listen/{mine}", params={"t": token})

    assert "<summary>Sources and why</summary>" in page
    assert LETTER_SOURCE not in page and letter_url not in page
    assert "Backed by 1 independent source<" in page
    assert primary_page.status_code == 404


@pytest.mark.anyio
async def test_a_url_with_quotes_and_brackets_cannot_break_out_of_the_link(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    conn.execute(
        text("""UPDATE raw_items SET url = 'https://x.example/a"onmouseover="alert(1)"<b>'""")
    )
    conn.execute(text("""UPDATE sources SET name = 'Q "Daily" <i>It''s</i> ' || id"""))

    with client(conn, config) as http:
        page = http.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert page.count("<summary>Sources and why</summary>") == 2
    assert 'onmouseover="alert(1)"' not in page
    assert "<b>" not in page and "<i>It" not in page
    assert 'href="https://x.example/a&#34;onmouseover=&#34;alert(1)&#34;&lt;b&gt;"' in page
    assert "Q &#34;Daily&#34; &lt;i&gt;It&#39;s&lt;/i&gt;" in page


@pytest.mark.anyio
async def test_a_failure_in_the_terms_still_publishes_and_a_rerun_records_them(
    conn: Connection, new_source: NewSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    story_with_newsletter(conn, new_source)
    real = candidate_log.entries

    def broken(*args: Any, **kwargs: Any) -> list[Any]:
        kwargs["sources"] = {sid: object() for sid in kwargs["scores"]}
        return real(*args, **kwargs)

    monkeypatch.setattr(candidate_log, "entries", broken)
    first = await run_for(conn, PRIMARY)
    segments = conn.execute(
        text("SELECT count(*) FROM segments WHERE episode_id = :e AND kind = 'story'"),
        {"e": first},
    ).scalar_one()
    assert segments == 1
    assert picked_detail(conn, PRIMARY) == []
    (unrecorded,) = segment_why(conn, listener_id=PRIMARY, episode_id=first).values()
    assert unrecorded.recorded is False and unrecorded.outlets

    monkeypatch.setattr(candidate_log, "entries", real)
    again = await run_for(conn, PRIMARY)
    (recorded,) = segment_why(conn, listener_id=PRIMARY, episode_id=again).values()
    assert recorded.recorded is True and recorded.independent_sources == 2


# --- Fix round 1 -------------------------------------------------------------------------------


def test_the_ingest_query_watcher_does_see_segment_why(
    conn: Connection, new_source: NewSource
) -> None:
    """Control for test_why.test_ingesting_listen_events_computes_no_why: the same watcher on the
    same connection sees story_items and candidate_outcomes when segment_why does run."""
    from sqlalchemy import event

    from test_why import Builder
    from test_why import detail as why_detail

    build = Builder(conn, new_source)
    story = build.story([{"source": "S0", "url": "https://s0.example/a"}])[0]
    episode_id, _ = build.episode(build.owner, [(story, None, False, why_detail())])
    seen: list[str] = []

    def watch(c: Any, cursor: Any, statement: str, *rest: Any) -> None:
        seen.append(statement)

    event.listen(build.conn, "before_cursor_execute", watch)
    try:
        whys = segment_why(build.conn, listener_id=build.owner, episode_id=episode_id)
    finally:
        event.remove(build.conn, "before_cursor_execute", watch)
    assert whys, "segment_why found the story"
    assert [s for s in seen if "story_items" in s]
    assert [s for s in seen if "candidate_outcomes" in s]


def test_segment_view_has_no_why() -> None:
    from dataclasses import fields

    from earbrief.episodes import SegmentView

    assert "why" not in {f.name for f in fields(SegmentView)}
