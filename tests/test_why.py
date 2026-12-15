"""Sources and why (EAR-B30a, ``docs/specs/segment-why.md``).

- **Service** (:func:`earbrief.why.segment_why`, database): a story's outlets and their order,
  another listener's private item never listed (EI-4), a non-http URL as plain text, each reason
  rule (tie order, the 0.02 floor, corroboration below 2, exploration first, the rules sentence),
  ``recorded = False`` for an old episode, and ``{}`` for an episode that is not the listener's.
- **API**: ``why`` on story segments and null on the open and sign-off; another listener's
  episode is a 404; the committed schema has the field.
- **Web**: ``/listen/<id>`` with the right token and ``/account`` show the same block; no token,
  no session or another listener's token is a 404; feed text is escaped.
- **Logs**: no URL or reason is logged (EI-8).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import listeners, why
from earbrief.why import (
    EXPLORATION_SENTENCE,
    RULE_SENTENCE,
    TERM_SENTENCES,
    Outlet,
    segment_why,
)
from test_account_pages import Env
from test_account_pages_probes import env as env  # the fixture
from test_account_pages_probes import rated_episode
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_api_listener import World, story_episode
from test_api_listener import world as world  # the fixture
from test_multi_listener import add_listener, listener_id
from test_player import client as client  # the fixture
from test_player import config as config  # the fixture
from test_player import episode as episode  # the fixture
from test_player import segment_ids
from test_script import NOON, Items
from test_web import BASE, TOKEN

DAY = dt.date(2026, 11, 6)
EARLY = NOON - dt.timedelta(hours=5)


# ── Building a story by hand ───────────────────────────────────────────────


class Builder:
    """Stories, episodes and outcome rows with exactly the members a test gives."""

    def __init__(self, conn: Connection, new_source: NewSource) -> None:
        self.conn = conn
        self.new_source = new_source
        self.sources: dict[str, int] = {}
        self.numbered = 0
        self.days = 0
        self.owner = listeners.create(conn, "owner").id
        self.other = listeners.create(conn, "other").id

    def source(self, name: str, publisher: str | None = None) -> int:
        if name not in self.sources:
            self.sources[name] = self.new_source(name)
            self.conn.execute(
                text("UPDATE sources SET publisher = :p WHERE id = :id"),
                {"p": publisher, "id": self.sources[name]},
            )
        return self.sources[name]

    def story(
        self,
        members: list[dict[str, Any]],
        *,
        own: int = 0,
    ) -> tuple[int, list[int]]:
        """A story of ``members`` (source, url, at, private_to); ``own`` is canonical."""
        item_ids: list[int] = []
        for n, m in enumerate(members):
            items = Items(self.conn, self.source(m["source"], m.get("publisher")))
            self.numbered += 1
            items.n = self.numbered
            item_id = items.add(
                f"Headline {n}", published_at=m.get("at", NOON), cites_source=m.get("cites")
            )
            item_ids.append(item_id)
            self.conn.execute(
                text("""
                    UPDATE raw_items SET url = :url, listener_id = :l
                    WHERE id = (SELECT raw_item_id FROM items WHERE id = :i)
                """),
                {"url": m.get("url"), "l": m.get("private_to"), "i": item_id},
            )
        story_id = self.conn.execute(
            text("""
                INSERT INTO stories (canonical_item_id, first_seen_at, last_seen_at, max_trust,
                                     embedding)
                SELECT id, :t, :t, 0.9, embedding FROM items WHERE id = :i
                RETURNING id
            """),
            {"t": NOON, "i": item_ids[own]},
        ).scalar_one()
        for item_id in item_ids:
            self.conn.execute(
                text("INSERT INTO story_items (story_id, item_id) VALUES (:s, :i)"),
                {"s": story_id, "i": item_id},
            )
        return story_id, item_ids

    def episode(
        self,
        listener: int,
        stories: list[tuple[int, int | None, bool, dict[str, Any] | None]],
    ) -> tuple[int, list[int]]:
        """An episode with one story segment each: ``(story, own item, exploring, detail)``."""
        self.days += 1
        day = DAY + dt.timedelta(days=self.days)
        episode_id = self.conn.execute(
            text("""
                INSERT INTO episodes (listener_id, episode_date, status)
                VALUES (:l, :d, 'published') RETURNING id
            """),
            {"l": listener, "d": day},
        ).scalar_one()
        segment_ids_: list[int] = []
        for position, (story_id, item_id, exploring, detail) in enumerate(stories, start=1):
            segment_ids_.append(
                self.conn.execute(
                    text("""
                        INSERT INTO segments (episode_id, story_id, position, kind, script_text,
                                              was_exploration, item_id)
                        VALUES (:e, :s, :p, 'story', 'x', :x, :i) RETURNING id
                    """),
                    {"e": episode_id, "s": story_id, "p": position, "x": exploring, "i": item_id},
                ).scalar_one()
            )
            if detail is not None:
                self.conn.execute(
                    text("""
                        INSERT INTO candidate_outcomes (listener_id, episode_date, story_id,
                                                        outcome, score, position, detail)
                        VALUES (:l, :d, :s, :o, 1, :p, CAST(:detail AS jsonb))
                    """),
                    {
                        "l": listener,
                        "d": day,
                        "s": story_id,
                        "o": "exploration" if exploring else "picked",
                        "p": position,
                        "detail": json.dumps(detail),
                    },
                )
        return episode_id, segment_ids_


@pytest.fixture
def build(conn: Connection, new_source: NewSource) -> Builder:
    return Builder(conn, new_source)


def one(
    build: Builder,
    detail: dict[str, Any] | None,
    *,
    members: list[dict[str, Any]] | None = None,
    exploring: bool = False,
) -> why.Why:
    story_id, _ = build.story(members or [{"source": "Reuters", "url": "https://r.example/a"}])
    episode_id, (segment,) = build.episode(build.owner, [(story_id, None, exploring, detail)])
    return segment_why(build.conn, listener_id=build.owner, episode_id=episode_id)[segment]


def detail(sources: int = 2, rules: float = 0.0, **terms: float) -> dict[str, Any]:
    full = dict.fromkeys(TERM_SENTENCES, 0.0) | terms
    return {"terms": full, "rules": rules, "sources": sources}


# ── Outlets ────────────────────────────────────────────────────────────────


def test_outlets_are_one_per_publisher_with_the_segments_own_first_then_by_name(
    build: Builder,
) -> None:
    story_id, items = build.story(
        [
            {"source": "Zed News", "url": "https://zed.example/1"},
            {"source": "Alpha Wire", "url": "https://alpha.example/1"},
            {
                "source": "BBC World",
                "publisher": "BBC",
                "url": "https://bbc.example/old",
                "at": EARLY,
            },
            {"source": "BBC Sport", "publisher": "BBC", "url": "https://bbc.example/new"},
        ],
        own=0,
    )
    episode_id, (segment,) = build.episode(build.owner, [(story_id, items[0], False, detail())])

    found = segment_why(build.conn, listener_id=build.owner, episode_id=episode_id)

    assert found[segment].outlets == [
        Outlet("Zed News", "https://zed.example/1"),
        Outlet("Alpha Wire", "https://alpha.example/1"),
        Outlet("BBC", "https://bbc.example/new"),
    ]


def test_without_a_segment_item_the_canonical_item_comes_first(build: Builder) -> None:
    story_id, _ = build.story(
        [
            {"source": "Alpha Wire", "url": "https://alpha.example/1"},
            {"source": "Zed News", "url": "https://zed.example/1"},
        ],
        own=1,
    )
    episode_id, (segment,) = build.episode(build.owner, [(story_id, None, False, detail())])

    found = segment_why(build.conn, listener_id=build.owner, episode_id=episode_id)

    assert [o.name for o in found[segment].outlets] == ["Zed News", "Alpha Wire"]


def test_another_listeners_private_item_never_shows_and_the_owners_does(build: Builder) -> None:
    story_id, _ = build.story(
        [
            {"source": "Reuters", "url": "https://r.example/a"},
            {"source": "Secret Letter", "url": "https://secret.example/a",
             "private_to": build.other},
            {"source": "My Letter", "url": "https://mine.example/a", "private_to": build.owner},
        ]
    )  # fmt: skip
    mine, (m_seg,) = build.episode(build.owner, [(story_id, None, False, None)])
    theirs, (t_seg,) = build.episode(build.other, [(story_id, None, False, None)])

    mine_names = [
        o.name
        for o in segment_why(build.conn, listener_id=build.owner, episode_id=mine)[m_seg].outlets
    ]
    their_names = [
        o.name
        for o in segment_why(build.conn, listener_id=build.other, episode_id=theirs)[t_seg].outlets
    ]

    assert sorted(mine_names) == ["My Letter", "Reuters"]
    assert sorted(their_names) == ["Reuters", "Secret Letter"]
    assert "Secret Letter" not in json.dumps(mine_names)


@pytest.mark.parametrize(
    "url",
    ["javascript:alert(1)", "ftp://x.example/a", "data:text/html,hi", "//x.example/a", ""],
)
def test_a_url_that_is_not_http_or_https_becomes_plain_text(
    build: Builder, url: str | None
) -> None:
    found = one(build, detail(), members=[{"source": "Reuters", "url": url}])

    assert found.outlets == [Outlet("Reuters", None)]


def test_http_and_https_links_are_kept(build: Builder) -> None:
    found = one(
        build,
        detail(),
        members=[
            {"source": "A", "url": "http://a.example/x"},
            {"source": "B", "url": "https://b.example/x"},
        ],
    )

    assert {o.url for o in found.outlets} == {"http://a.example/x", "https://b.example/x"}


def test_another_listeners_episode_gives_nothing(build: Builder) -> None:
    story_id, _ = build.story([{"source": "Reuters", "url": "https://r.example/a"}])
    episode_id, _ = build.episode(build.owner, [(story_id, None, False, detail())])

    assert segment_why(build.conn, listener_id=build.other, episode_id=episode_id) == {}
    assert segment_why(build.conn, listener_id=build.owner, episode_id=episode_id + 10**6) == {}


# ── Independent sources ────────────────────────────────────────────────────


def test_independent_sources_are_the_recorded_count_else_the_visible_outlets(
    build: Builder,
) -> None:
    members = [
        {"source": "Reuters", "url": "https://r.example/a"},
        {"source": "AP", "url": "https://ap.example/a"},
        {"source": "Letter", "url": "https://l.example/a", "private_to": build.other},
    ]
    assert one(build, detail(sources=7), members=members).independent_sources == 7
    assert one(build, None, members=members).independent_sources == 2


# ── Reasons ────────────────────────────────────────────────────────────────


def test_the_two_largest_terms_above_the_floor_become_sentences_largest_first(
    build: Builder,
) -> None:
    found = one(build, detail(recency=0.30, similarity=0.10, trust=0.20, importance=0.05))

    assert found.recorded is True
    assert found.reasons == [TERM_SENTENCES["recency"], TERM_SENTENCES["trust"]]


def test_ties_break_in_the_order_of_the_sentences(build: Builder) -> None:
    found = one(build, detail(trust=0.1, corroboration=0.1, recency=0.1, importance=0.1))

    assert found.reasons == [TERM_SENTENCES["importance"], TERM_SENTENCES["recency"]]


def test_a_term_at_or_below_the_floor_gets_no_sentence(build: Builder) -> None:
    assert one(build, detail(similarity=0.02, importance=0.0201)).reasons == [
        TERM_SENTENCES["importance"]
    ]
    assert one(build, detail(similarity=0.02, trust=0.0)).reasons == []


def test_corroboration_counts_only_from_two_sources_and_names_the_count(build: Builder) -> None:
    one_source = one(build, detail(sources=1, corroboration=0.5, trust=0.1))
    three = one(build, detail(sources=3, corroboration=0.5, trust=0.1))

    assert one_source.reasons == [TERM_SENTENCES["trust"]]
    assert three.reasons == ["3 independent outlets reported it.", TERM_SENTENCES["trust"]]


def test_an_exploration_pick_says_so_first_and_a_positive_rule_adds_its_sentence(
    build: Builder,
) -> None:
    found = one(build, detail(rules=0.04, importance=0.3, recency=0.2, trust=0.1), exploring=True)

    assert found.exploration is True
    assert found.reasons == [
        EXPLORATION_SENTENCE,
        TERM_SENTENCES["importance"],
        TERM_SENTENCES["recency"],
        RULE_SENTENCE,
    ]


def test_a_rule_that_lowered_the_score_adds_no_sentence(build: Builder) -> None:
    assert RULE_SENTENCE not in one(build, detail(rules=-0.1, importance=0.3)).reasons
    assert RULE_SENTENCE not in one(build, detail(rules=0.0, importance=0.3)).reasons


def test_an_old_episode_with_no_terms_is_not_recorded(build: Builder) -> None:
    plain = one(build, None)
    exploring = one(build, None, exploring=True)
    empty = one(build, {})

    assert (plain.recorded, plain.reasons) == (False, [])
    assert (exploring.recorded, exploring.reasons) == (False, [EXPLORATION_SENTENCE])
    assert empty.recorded is False
    assert plain.outlets  # the outlets show anyway


def test_a_non_story_outcome_row_is_not_read_for_reasons(build: Builder) -> None:
    story_id, _ = build.story([{"source": "Reuters", "url": "https://r.example/a"}])
    episode_id, (segment,) = build.episode(build.owner, [(story_id, None, False, None)])
    build.conn.execute(
        text("""
            INSERT INTO candidate_outcomes (listener_id, episode_date, story_id, outcome, detail)
            VALUES (:l, :d, :s, 'not_selected', '{"terms": {"trust": 0.9}}')
        """),
        {"l": build.owner, "d": DAY + dt.timedelta(days=build.days), "s": story_id},
    )

    found = segment_why(build.conn, listener_id=build.owner, episode_id=episode_id)

    assert found[segment].recorded is False


def test_one_query_for_the_outcomes_and_one_for_the_outlets(build: Builder) -> None:
    from sqlalchemy import event

    stories = [
        build.story([{"source": f"S{n}", "url": f"https://s{n}.example/a"}])[0] for n in range(4)
    ]
    episode_id, _ = build.episode(build.owner, [(s, None, False, detail()) for s in stories])
    seen: list[str] = []

    def count(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        seen.append(statement)

    event.listen(build.conn, "before_cursor_execute", count)
    try:
        found = segment_why(build.conn, listener_id=build.owner, episode_id=episode_id)
    finally:
        event.remove(build.conn, "before_cursor_execute", count)

    assert len(found) == 4
    from_story_items = [s for s in seen if "story_items" in s]
    from_segments = [s for s in seen if "FROM episodes" in s]
    assert len(from_story_items) == 1 and len(from_segments) == 1


# ── The API ────────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_the_api_has_why_on_story_segments_and_null_on_the_open_and_sign_off(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    world.conn.execute(text("UPDATE candidate_outcomes SET listener_id = :l"), {"l": world.ada})

    body = world.get(f"/episodes/{eid}").json()

    opening, first, second, signoff = body["segments"]
    assert opening["why"] is None and signoff["why"] is None
    for story in (first, second):
        w = story["why"]
        assert set(w) == {"outlets", "independent_sources", "exploration", "reasons", "recorded"}
        assert w["recorded"] is True and w["reasons"]
        assert w["independent_sources"] >= 1
        assert w["outlets"] and set(w["outlets"][0]) == {"name", "url"}
        assert w["outlets"][0]["url"].startswith("http")
    assert first["source"]["title"] == first["title"]  # the existing field stays


@pytest.mark.anyio
async def test_the_api_says_not_recorded_for_an_episode_without_terms(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)
    world.conn.execute(text("DELETE FROM candidate_outcomes"))

    story = world.get(f"/episodes/{eid}").json()["segments"][1]

    assert story["why"]["recorded"] is False and story["why"]["outlets"]


@pytest.mark.anyio
async def test_another_listeners_episode_is_a_404_in_the_api(
    world: World, new_source: NewSource
) -> None:
    eid = await story_episode(world, new_source)

    r = world.get(f"/episodes/{eid}", "bea")

    assert r.status_code == 404 and r.json() == {"error": "not_found"}


def test_the_committed_schema_describes_why() -> None:
    from earbrief.web import api

    schema = json.loads(api.schema_text())["components"]["schemas"]
    assert set(schema["WhyOut"]["properties"]) == {
        "outlets",
        "independent_sources",
        "exploration",
        "reasons",
        "recorded",
    }
    assert set(schema["OutletOut"]["properties"]) == {"name", "url"}
    assert "why" in schema["SegmentOut"]["properties"]


# ── The web player ─────────────────────────────────────────────────────────


def outlets_of(conn: Connection, episode_id: int) -> list[tuple[str, str]]:
    rows = conn.execute(
        text("""
            SELECT DISTINCT s.name, r.url
            FROM segments g
            JOIN story_items si ON si.story_id = g.story_id
            JOIN items i ON i.id = si.item_id
            JOIN raw_items r ON r.id = i.raw_item_id
            JOIN sources s ON s.id = r.source_id
            WHERE g.episode_id = :e AND g.kind = 'story'
        """),
        {"e": episode_id},
    )
    return [(r.name, r.url) for r in rows]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("count", "line"),
    [(1, "Backed by 1 source<"), (3, "Backed by 3 independent sources<"), (0, None)],
)
async def test_the_players_sources_line_follows_the_spec_wording(
    conn: Connection, client: Any, episode: int, count: int, line: str | None
) -> None:
    conn.execute(
        text(
            "UPDATE candidate_outcomes "
            "SET detail = jsonb_set(detail, '{sources}', CAST(:n AS jsonb))"
        ),
        {"n": str(count)},
    )

    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert page.count("<summary>Sources and why</summary>") == 2
    if line is None:
        assert "Backed by" not in page and "<p></p>" not in page
    else:
        assert page.count(line) == 2
        assert "independent source<" not in page


@pytest.mark.anyio
async def test_the_player_shows_each_stories_outlets_and_reasons(
    conn: Connection, client: Any, episode: int
) -> None:
    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert page.count("<summary>Sources and why</summary>") == 2
    for name, url in outlets_of(conn, episode):
        assert f'<a href="{url}" rel="noopener noreferrer">{name}</a>' in page
    for found in segment_why(conn, listener_id=listeners.PRIMARY, episode_id=episode).values():
        n = found.independent_sources
        expected = "Backed by 1 source<" if n == 1 else f"Backed by {n} independent sources<"
        assert n >= 1 and expected in page
    assert any(sentence in page for sentence in TERM_SENTENCES.values() if "{n}" not in sentence)
    assert "weren't recorded" not in page


@pytest.mark.anyio
async def test_an_episode_without_terms_says_the_reasons_were_not_recorded(
    conn: Connection, client: Any, episode: int
) -> None:
    conn.execute(text("DELETE FROM candidate_outcomes"))

    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert (
        page.count("The reasons weren&#39;t recorded for this episode.")
        + page.count("The reasons weren't recorded for this episode.")
        == 2
    )
    assert page.count("<summary>Sources and why</summary>") == 2


@pytest.mark.anyio
async def test_the_open_and_sign_off_have_no_sources_block(
    conn: Connection, client: Any, episode: int
) -> None:
    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert page.count("<details") == 2


@pytest.mark.anyio
@pytest.mark.parametrize("token", [None, "", "wrong-token"])
async def test_without_the_right_token_the_block_is_not_served(
    client: Any, episode: int, token: str | None
) -> None:
    params = {} if token is None else {"t": token}

    assert client.get(f"/listen/{episode}", params=params).status_code == 404


@pytest.mark.anyio
async def test_another_listeners_token_gets_404_for_this_episode(
    conn: Connection,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    client: Any,
    episode: int,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    guest_token = add_listener(conn, capsys, "guest")

    assert client.get(f"/listen/{episode}", params={"t": guest_token}).status_code == 404
    assert listener_id(conn, "guest") != listeners.PRIMARY


@pytest.mark.anyio
async def test_a_script_tag_in_a_feed_title_is_escaped(
    conn: Connection, client: Any, episode: int
) -> None:
    conn.execute(text("UPDATE sources SET name = '<script>x</script>' || id"))

    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert "<script>x</script>" not in page
    assert "&lt;script&gt;x&lt;/script&gt;" in page


@pytest.mark.anyio
async def test_a_javascript_url_is_plain_text_on_the_page(
    conn: Connection, client: Any, episode: int
) -> None:
    conn.execute(text("UPDATE raw_items SET url = 'javascript:alert(1)'"))

    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    assert "javascript:" not in page


@pytest.mark.anyio
async def test_account_shows_the_same_block(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, _ = await rated_episode(env, conn, new_source, env.me)
    conn.execute(text("UPDATE candidate_outcomes SET listener_id = :l"), {"l": env.me})

    html = env.client.get("/account").text

    assert html.count("<summary>Sources and why</summary>") == 2
    for name, url in outlets_of(conn, eid):
        assert f'<a href="{url}" rel="noopener noreferrer">{name}</a>' in html
    assert any(s in html for s in TERM_SENTENCES.values() if "{n}" not in s)
    # The session page for another listener's episode is not reachable.
    env.login("them")
    assert env.client.get(f"/listen/{eid}").status_code == 404


# ── Logs (EI-8) ────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_no_url_or_reason_is_logged(
    conn: Connection, client: Any, episode: int, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        client.get(f"/listen/{episode}", params={"t": TOKEN})
        segment_why(conn, listener_id=listeners.PRIMARY, episode_id=episode)

    # The test client's own request log is not ours.
    logged = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("earbrief"))
    assert "http" not in logged
    for sentence in (*TERM_SENTENCES.values(), EXPLORATION_SENTENCE, RULE_SENTENCE):
        assert sentence not in logged
    assert segment_ids(conn, episode)  # the episode was real


def test_ingesting_listen_events_computes_no_why(build: Builder) -> None:
    import uuid

    from sqlalchemy import event

    from earbrief import listen_events

    story = build.story([{"source": "S0", "url": "https://s0.example/a"}])[0]
    episode_id, _ = build.episode(build.owner, [(story, None, False, detail())])
    now = dt.datetime.now(dt.UTC)
    seen: list[str] = []

    def count(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        seen.append(statement)

    event.listen(build.conn, "before_cursor_execute", count)
    try:
        result = listen_events.ingest(
            build.conn,
            build.owner,
            [listen_events.EventIn(uuid.uuid4(), episode_id, 0, "start", 0, now)],
            now=now,
        )
    finally:
        event.remove(build.conn, "before_cursor_execute", count)

    assert result.accepted + result.rejected == 1
    assert not [s for s in seen if "story_items" in s or "candidate_outcomes" in s]
