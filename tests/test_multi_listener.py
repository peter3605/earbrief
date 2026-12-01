"""A second listener with their own token and profile (EAR-B11).

- **The command** — ``python -m earbrief.admin add-listener`` creates a listener
  with a feed token, an unseeded profile and, from an interests file, a seeded
  profile and setup rules of their own.
- **Different episodes** — two listeners scripted from the same day's stories
  get different stories, each by their own profile; what aired for one is not
  "already aired" for the other.
- **Their own feed** — a token opens only its listener's feed and feedback
  page, and a thumb, a rule or a rotation stays with whoever made it.
- **One run, every listener** — the pipeline builds the day's stories once and
  publishes an episode per listener.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import admin, feed_tokens, preferences
from earbrief import profile as profiles
from earbrief.cluster import cluster
from earbrief.listeners import PRIMARY, ListenerError, all_listeners, create
from earbrief.llm import EMBEDDING_DIMS, FakeLLMClient, OfflineLLMClient, TokenBudget
from earbrief.preferences import Parsed, Rule
from earbrief.run import RESPONDERS
from earbrief.script import prompt_payload, script
from earbrief.tts import CharacterBudget, FakeTTSClient
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_now, get_today, get_tx
from earbrief.worker import PipelineConfig, run_pipeline
from test_run import SOURCE, Checkpoints, Feed, rss
from test_run import config as config
from test_run import ffmpeg as ffmpeg
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import DAY, Items, answer
from test_web import published

ENV_TOKEN = "primary-feed-token"
BASE = "https://earbrief.example.test"
NOW = dt.datetime(2026, 11, 8, 9, tzinfo=dt.UTC)

INTERESTS = """# Interests

## What I want to hear most mornings

- Chess tournaments
- Bird migration

## What I don't want

- Celebrity gossip
"""


@pytest.fixture(autouse=True)
def service_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEED_TOKEN", ENV_TOKEN)
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)


@pytest.fixture
def web_config(tmp_path: Path) -> WebConfig:
    return WebConfig(feed_token=ENV_TOKEN, public_base_url=BASE, audio_dir=tmp_path)


def in_tx(conn: Connection):
    @contextmanager
    def begin() -> Iterator[Connection]:
        with conn.begin_nested():
            yield conn

    return begin


def add_listener(
    conn: Connection,
    capsys: pytest.CaptureFixture[str],
    name: str,
    *args: str,
    interpret: admin.Interpret | None = None,
) -> str:
    """Run ``add-listener`` in the test's transaction and return the token it printed."""
    capsys.readouterr()
    kwargs = {"interpret": interpret} if interpret is not None else {}
    code = admin.main(["add-listener", name, *args], begin=in_tx(conn), now=NOW, **kwargs)
    out = capsys.readouterr()
    assert code == 0, out.err
    token = out.out.strip()
    assert token and "\n" not in token
    assert f"{BASE}/feed.xml?t={token}" in out.err
    return token


def listener_id(conn: Connection, name: str) -> int:
    return conn.execute(text("SELECT id FROM listeners WHERE name = :n"), {"n": name}).scalar_one()


def client(conn: Connection, config: WebConfig) -> TestClient:
    app = create_app(config)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_today] = lambda: DAY
    return TestClient(app)


def owned_by(conn: Connection, episode_id: int, listener: int) -> int:
    conn.execute(
        text("UPDATE episodes SET listener_id = :l WHERE id = :id"),
        {"l": listener, "id": episode_id},
    )
    return episode_id


def axis(n: int) -> list[float]:
    """A unit vector on the items' axis ``n`` (``Items.add(axis=n)``; 1-based)."""
    return [1.0 if i == n - 1 else 0.0 for i in range(EMBEDDING_DIMS)]


# ── The command ────────────────────────────────────────────────────────────


def test_add_listener_creates_a_listener_with_a_token_and_a_profile(
    conn: Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    token = add_listener(conn, capsys, "guest")

    guest = listener_id(conn, "guest")
    assert guest != PRIMARY
    assert [li.name for li in all_listeners(conn)] == ["primary", "guest"]
    # Their token opens their feed; the primary listener's still opens the primary's.
    assert feed_tokens.resolve(conn, token, ENV_TOKEN, NOW) == guest
    assert feed_tokens.resolve(conn, ENV_TOKEN, ENV_TOKEN, NOW) == PRIMARY
    # A profile row from the start, unseeded: the general brief until setup.
    profile = profiles.load(conn, listener_id=guest)
    assert profile is not None and profile.seeded_at is None and profile.embedding is None
    assert profiles.load(conn) is None


def test_a_listener_name_is_taken_once(
    conn: Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    add_listener(conn, capsys, "guest")

    assert admin.main(["add-listener", "guest"], begin=in_tx(conn), now=NOW) == 2
    assert "already a listener named 'guest'" in capsys.readouterr().err
    assert admin.main(["add-listener", "Not Valid"], begin=in_tx(conn), now=NOW) == 2
    with pytest.raises(ListenerError):
        create(conn, "primary")


def test_add_listener_seeds_their_own_profile_and_rules_from_an_interests_file(
    conn: Connection, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "guest.md"
    path.write_text(INTERESTS)
    asked: list[str] = []

    def interpret(text_raw: str, known, arm_topics) -> tuple[Parsed, profiles.Seed]:
        asked.append(text_raw)
        rule = Rule(scope=("topic", "celebrity_gossip"), action="exclude")
        return (
            Parsed(rules=[rule], interests=["chess tournaments", "bird migration"],
                   interest_topics=["chess"]),
            profiles.Seed(["chess tournaments", "bird migration"], axis(1), {"chess": 0.9}),
        )  # fmt: skip

    add_listener(conn, capsys, "guest", "--interests", str(path), interpret=interpret)

    guest = listener_id(conn, "guest")
    assert "- Chess tournaments" in asked[0] and "- Celebrity gossip" in asked[0]
    profile = profiles.load(conn, listener_id=guest)
    assert profile is not None and profile.seeded_at is not None
    assert profile.embedding is not None and profile.embedding[0] == pytest.approx(1.0)
    assert [r.scope for r in preferences.active_rules(conn, listener_id=guest)] == [
        ("topic", "celebrity_gossip")
    ]
    assert {a["topic"] for a in profiles.arms(conn, listener_id=guest)} >= {
        "chess",
        "celebrity_gossip",
    }
    # Nothing of it reaches the primary listener.
    assert profiles.load(conn) is None
    assert preferences.active_rules(conn) == []
    assert profiles.arms(conn) == []


def test_a_setup_answer_that_cannot_be_parsed_adds_no_listener(
    conn: Connection, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "guest.md"
    path.write_text(INTERESTS)

    def broken(*_: object) -> tuple[Parsed, None]:
        raise RuntimeError("provider down")

    code = admin.main(
        ["add-listener", "guest", "--interests", str(path)],
        begin=in_tx(conn),
        now=NOW,
        interpret=broken,
    )

    assert code == 1
    assert "no listener added" in capsys.readouterr().err
    assert [li.name for li in all_listeners(conn)] == ["primary"]


# ── Different episodes ─────────────────────────────────────────────────────


async def scripted_titles(conn: Connection, listener: int) -> list[str]:
    client = FakeLLMClient([answer()])
    await script(
        conn,
        client,
        episode_date=DAY,
        config=SCRIPT_CONFIG,
        budget=TokenBudget(limit=10**7),
        listener_id=listener,
    )
    return [s["title"] for s in prompt_payload(client.requests[0])["stories"]]


@pytest.mark.anyio
async def test_two_listeners_get_different_episodes_from_the_same_stories(
    conn: Connection, new_source: NewSource
) -> None:
    # Two niche stories nobody would get unasked, and seven ordinary ones.
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    items.add("Chess final", importance=1, axis=1)
    items.add("Bird migration", importance=1, axis=2)
    for n in range(7):
        items.add(axis=n + 3)
    conn.execute(text("UPDATE items SET topics = ARRAY['topic_' || id]"))
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    profiles.save_seed(conn, profiles.Seed(["chess"], axis(1), {}))
    profiles.save_seed(conn, profiles.Seed(["birds"], axis(2), {}), listener_id=guest)

    primary_titles = await scripted_titles(conn, PRIMARY)
    guest_titles = await scripted_titles(conn, guest)

    assert "Chess final" in primary_titles and "Bird migration" not in primary_titles
    assert "Bird migration" in guest_titles and "Chess final" not in guest_titles
    episodes = conn.execute(
        text("SELECT listener_id, status FROM episodes WHERE episode_date = :d ORDER BY 1"),
        {"d": DAY},
    ).all()
    assert episodes == [(PRIMARY, "scripted"), (guest, "scripted")]
    # Each episode's segments are its own listener's picks.
    aired = dict(
        conn.execute(
            text("""
                SELECT e.listener_id, array_agg(i.title ORDER BY s.position)
                FROM segments s
                JOIN episodes e ON e.id = s.episode_id
                JOIN stories st ON st.id = s.story_id
                JOIN items i ON i.id = st.canonical_item_id
                WHERE s.kind = 'story'
                GROUP BY e.listener_id
            """)
        ).all()
    )
    assert "Chess final" in aired[PRIMARY] and "Bird migration" in aired[guest]


@pytest.mark.anyio
async def test_a_story_one_listener_heard_is_still_new_to_the_other(
    conn: Connection, new_source: NewSource
) -> None:
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    for n in range(3):
        items.add(axis=n + 1)
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    yesterday = DAY - dt.timedelta(days=1)
    # The primary listener heard every one of today's stories yesterday.
    episode = conn.execute(
        text("INSERT INTO episodes (episode_date, status) VALUES (:d, 'published') RETURNING id"),
        {"d": yesterday},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text)
            SELECT :e, id, 'story', row_number() OVER (ORDER BY id), 'heard' FROM stories
        """),
        {"e": episode},
    )

    from earbrief.script import load_candidates

    primary = load_candidates(conn, DAY)
    guests = load_candidates(conn, DAY, listener_id=guest)

    assert {p.last_aired_on for p in primary} == {yesterday}
    assert {p.last_aired_on for p in guests} == {None}


# ── Their own feed ─────────────────────────────────────────────────────────


def test_each_token_opens_only_its_own_listeners_feed(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    mine = published(conn, web_config, DAY)
    theirs = owned_by(conn, published(conn, web_config, DAY - dt.timedelta(days=1)), guest)

    with client(conn, web_config) as http:
        primary_feed = http.get("/feed.xml", params={"t": ENV_TOKEN})
        guest_feed = http.get("/feed.xml", params={"t": token})
        wrong = http.get("/feed.xml", params={"t": "nope"})

    assert primary_feed.status_code == guest_feed.status_code == 200
    assert f"earbrief-episode-{mine}" in primary_feed.text
    assert f"earbrief-episode-{theirs}" not in primary_feed.text
    assert f"earbrief-episode-{theirs}" in guest_feed.text
    assert f"earbrief-episode-{mine}" not in guest_feed.text
    assert wrong.status_code == 404


def test_a_token_opens_only_its_own_listeners_feedback_and_keeps_their_rules(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    mine = published(conn, web_config, DAY)
    theirs = owned_by(conn, published(conn, web_config, DAY - dt.timedelta(days=1)), guest)
    preferences.store(conn, "less sport", [], episode_id=mine)
    preferences.store(conn, "more chess", [], episode_id=theirs, listener_id=guest)

    with client(conn, web_config) as http:
        own = http.get("/feedback", params={"e": theirs, "t": token})
        other = http.get("/feedback", params={"e": mine, "t": token})
        rate_other = http.post(
            "/feedback/rate",
            params={"e": mine, "t": token},
            data={"segment_id": 1, "rating": 1},
            follow_redirects=False,
        )

    assert own.status_code == 200
    assert "more chess" in own.text and "less sport" not in own.text
    assert other.status_code == 404
    assert rate_other.status_code == 404


def test_a_rule_can_only_be_switched_by_its_own_listener(conn: Connection) -> None:
    guest = create(conn, "guest").id
    rule = Rule(scope=("topic", "sport"), action="exclude")
    pref = preferences.store(conn, "no sport", [rule], episode_id=None)

    assert not preferences.set_active(conn, pref, 0, False, listener_id=guest)
    assert preferences.active_rules(conn) == [rule]
    assert preferences.set_active(conn, pref, 0, False)
    assert preferences.active_rules(conn) == []


def test_rotating_one_listeners_token_leaves_the_others_alone(
    conn: Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    old = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")

    assert admin.main(["rotate-feed-token", "--listener", "guest"], begin=in_tx(conn), now=NOW) == 0
    new = capsys.readouterr().out.strip()

    # Their old token is in its grace period; the primary's env token was never touched.
    assert feed_tokens.resolve(conn, new, ENV_TOKEN, NOW) == guest
    assert feed_tokens.resolve(conn, old, ENV_TOKEN, NOW) == guest
    assert feed_tokens.resolve(conn, old, ENV_TOKEN, NOW + feed_tokens.GRACE) is None
    assert feed_tokens.resolve(conn, ENV_TOKEN, ENV_TOKEN, NOW + feed_tokens.GRACE) == PRIMARY
    assert admin.main(["rotate-feed-token", "--listener", "nobody"], begin=in_tx(conn)) == 2


def test_an_unset_feed_token_serves_no_listener(conn: Connection) -> None:
    guest = create(conn, "guest").id
    token = feed_tokens.rotate(conn, None, NOW, listener_id=guest).token

    assert feed_tokens.resolve(conn, token, ENV_TOKEN, NOW) == guest
    assert feed_tokens.resolve(conn, token, None, NOW) is None


def test_thumbs_teach_only_the_listener_who_gave_them(
    conn: Connection, new_source: NewSource
) -> None:
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    items.add(axis=1)
    cluster(conn, episode_date=DAY)
    guest = create(conn, "guest").id
    seed = profiles.Seed(["x"], axis(3), {})
    profiles.save_seed(conn, seed)
    profiles.save_seed(conn, seed, listener_id=guest)
    episode = conn.execute(
        text("""
            INSERT INTO episodes (listener_id, episode_date, status)
            VALUES (:l, :d, 'published') RETURNING id
        """),
        {"l": guest, "d": DAY},
    ).scalar_one()
    segment = conn.execute(
        text("""
            INSERT INTO segments (episode_id, story_id, kind, position, script_text)
            SELECT :e, id, 'story', 1, 'a story' FROM stories RETURNING id
        """),
        {"e": episode},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO segment_ratings (segment_id, rating) VALUES (:s, 1)"), {"s": segment}
    )

    assert profiles.update(conn, listener_id=guest).rated == 1
    assert profiles.update(conn).rated == 0

    guest_profile = profiles.load(conn, listener_id=guest)
    primary_profile = profiles.load(conn)
    assert guest_profile is not None and guest_profile.learned_embedding is not None
    assert primary_profile is not None and primary_profile.learned_embedding is None
    assert profiles.rated_segments(conn, listener_id=guest) == 1
    assert profiles.rated_segments(conn) == 0


# ── One run, every listener ────────────────────────────────────────────────


@pytest.mark.anyio
async def test_the_pipeline_builds_the_stories_once_and_publishes_one_episode_each(
    conn: Connection, config: PipelineConfig
) -> None:
    guest = create(conn, "guest").id
    checkpoints = Checkpoints(conn)
    feed = Feed(rss(6))
    llm = OfflineLLMClient(RESPONDERS)

    async def run(listener: int, *, shared: bool):
        return await run_pipeline(
            conn,
            episode_date=DAY,
            llm=llm,
            tts_client=FakeTTSClient(),
            http=http,
            sources=[SOURCE],
            config=config,
            tokens=TokenBudget(limit=10_000_000),
            characters=CharacterBudget(limit=10_000_000),
            checkpoint=checkpoints,
            listener_id=listener,
            shared=shared,
        )

    async with feed.client() as http:
        first = await run(PRIMARY, shared=True)
        second = await run(guest, shared=False)

    assert first.stages_run == ["ingest", "normalize", "cluster", "script", "tts", "publish"]
    assert second.stages_run == ["script", "tts", "publish"]
    assert len(feed.requests) == 1
    rows = conn.execute(
        text("""
            SELECT listener_id, status, audio_url FROM episodes
            WHERE episode_date = :d ORDER BY listener_id
        """),
        {"d": DAY},
    ).all()
    assert [(r.listener_id, r.status) for r in rows] == [
        (PRIMARY, "published"),
        (guest, "published"),
    ]
    # Two episodes, two files.
    assert rows[0].audio_url != rows[1].audio_url
    spend = dict(
        conn.execute(
            text("SELECT listener_id, tokens FROM daily_spend WHERE episode_date = :d"), {"d": DAY}
        ).all()
    )
    assert spend.keys() == {PRIMARY, guest}


# ── Show-notes links carry the requesting token (EAR-37) ───────────────────


def _link_tokens(http: TestClient, token: str) -> tuple[list[str], str]:
    import re
    from urllib.parse import parse_qs, urlsplit
    from xml.etree import ElementTree as ET

    body = http.get("/feed.xml", params={"t": token}).text
    notes = ET.fromstring(body).findall("channel/item/description")
    hrefs = [h for n in notes for h in re.findall(r'<a href="([^"]*)"', n.text or "")]
    import html

    return [parse_qs(urlsplit(html.unescape(h)).query)["t"][0] for h in hrefs], body


def test_each_listeners_feed_links_only_with_its_own_token(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    mine = published(conn, web_config, DAY)
    theirs = owned_by(conn, published(conn, web_config, DAY - dt.timedelta(days=1)), guest)

    with client(conn, web_config) as http:
        guest_tokens, guest_body = _link_tokens(http, token)
        primary_tokens, primary_body = _link_tokens(http, ENV_TOKEN)

    assert guest_tokens == [token, token] and primary_tokens == [ENV_TOKEN, ENV_TOKEN]
    assert ENV_TOKEN not in guest_body and f"e={mine}" not in guest_body
    assert f"e={theirs}" in guest_body
    assert token not in primary_body and f"e={theirs}" not in primary_body


def test_a_rotated_token_in_its_grace_period_links_with_itself(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    old = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    owned_by(conn, published(conn, web_config, DAY), guest)
    assert admin.main(["rotate-feed-token", "--listener", "guest"], begin=in_tx(conn), now=NOW) == 0
    new = capsys.readouterr().out.strip()

    with client(conn, web_config) as http:
        old_tokens, old_body = _link_tokens(http, old)
        new_tokens, new_body = _link_tokens(http, new)

    assert old_tokens == [old, old] and new not in old_body
    assert new_tokens == [new, new] and old not in new_body


# ── EAR-37, added by the tester ────────────────────────────────────────────


def test_a_rotated_primary_token_in_its_grace_period_links_with_itself_not_feed_token(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    # After the primary listener's first rotation, FEED_TOKEN is the grace token and
    # the new one lives only in the table: each feed must link with its own.
    published(conn, web_config, DAY)
    capsys.readouterr()
    assert admin.main(["rotate-feed-token"], begin=in_tx(conn), now=NOW) == 0
    new = capsys.readouterr().out.strip()
    assert new and new != ENV_TOKEN

    with client(conn, web_config) as http:
        new_tokens, new_body = _link_tokens(http, new)
        old_tokens, old_body = _link_tokens(http, ENV_TOKEN)

    assert new_tokens == [new, new] and ENV_TOKEN not in new_body
    assert old_tokens == [ENV_TOKEN, ENV_TOKEN] and new not in old_body


def test_a_second_listeners_links_resolve_for_them_and_not_for_the_primarys_episode(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    import html
    import re
    from xml.etree import ElementTree as ET

    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    mine = published(conn, web_config, DAY)
    theirs = owned_by(conn, published(conn, web_config, DAY - dt.timedelta(days=1)), guest)

    with client(conn, web_config) as http:
        body = http.get("/feed.xml", params={"t": token}).text
        notes = ET.fromstring(body).findall("channel/item/description")
        hrefs = [html.unescape(h) for n in notes for h in re.findall(r'<a href="([^"]*)"', n.text)]
        own = [h for h in hrefs if "source" not in h]
        assert own == [
            f"{BASE}/feedback?e={theirs}&t={token}",
            f"{BASE}/listen/{theirs}?t={token}",
        ]
        for href in own:
            assert http.get(href.removeprefix(BASE)).status_code == 200
        # The same links pointed at the primary listener's episode are refused (EI-4).
        assert http.get("/feedback", params={"e": mine, "t": token}).status_code == 404
        assert http.get(f"/listen/{mine}", params={"t": token}).status_code == 404


def test_a_repeated_t_parameter_links_with_the_token_that_opened_the_feed(
    conn: Connection, capsys: pytest.CaptureFixture[str], web_config: WebConfig
) -> None:
    # ?t=A&t=B: the guard and the links must read the same value, or one listener's
    # feed could carry another string as its token.
    token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    published(conn, web_config, DAY)
    theirs = owned_by(conn, published(conn, web_config, DAY - dt.timedelta(days=1)), guest)

    with client(conn, web_config) as http:
        for first, last in [(ENV_TOKEN, token), (token, ENV_TOKEN), ("wrong", token)]:
            response = http.get(f"/feed.xml?t={first}&t={last}")
            assert response.status_code == 200
            opened_guest = f"e={theirs}" in response.text
            assert opened_guest == (last == token)
            assert first not in response.text.replace(f"e={theirs}", "")
            assert f"t={last}" in response.text
