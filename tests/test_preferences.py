"""Typed preferences: parsing into rules, the feedback page, and the rules taking effect.

Three layers, each against the real thing it touches:

- **Rules** — validation and the offline parser, no database.
- **Effect** — an active rule changes what :func:`earbrief.rank.select` picks and
  a deactivated one does not; style notes reach the script prompt through the
  real script stage.
- **The page** — the routes against the rolled-back connection, with the
  offline parser or a scripted fake standing in for the model.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text

from conftest import NewSource
from earbrief import preferences
from earbrief.cluster import cluster
from earbrief.llm import (
    Completion,
    FakeLLMClient,
    LLMClient,
    LLMRequest,
    OfflineLLMClient,
    TokenBudget,
)
from earbrief.preferences import Rule, rule_from_json
from earbrief.rank import Candidate, load_config, select
from earbrief.script import prompt_payload, script
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_tx
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import Items, answer
from test_tts import scripted_episode
from test_web import published

DAY = dt.date(2026, 11, 8)
NOON = dt.datetime(2026, 11, 8, 12, tzinfo=dt.UTC)
RANK_CONFIG = load_config()
TOKEN = secrets.token_urlsafe(32)
ADMIN = secrets.token_urlsafe(32)
UNREACHABLE = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")

LESS_RUMORS = {"scope": {"topic": "transfer_rumors"}, "action": "multiply_score", "factor": 0.3}
STYLE = {"scope": {"global": True}, "action": "style", "note": "explain the why, skip the score"}


# ── Rules ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw",
    [
        LESS_RUMORS,
        {"scope": {"claim_type": "opinion"}, "action": "exclude"},
        {"scope": {"entity": "Arsenal"}, "action": "add_score", "value": 0.15},
        STYLE,
    ],
    ids=["multiply", "exclude", "add", "style"],
)
def test_the_design_examples_are_valid_and_round_trip(raw: dict[str, Any]) -> None:
    rule = rule_from_json(raw)

    assert rule is not None
    assert rule.to_json() == {**raw, "active": True}


@pytest.mark.parametrize(
    "raw",
    [
        {"scope": {"topic": "x"}, "action": "boost", "factor": 2},
        {"scope": {"topic": "x", "entity": "y"}, "action": "exclude"},
        {"scope": {"topic": "x"}, "action": "multiply_score", "factor": 0},
        {"scope": {"topic": "x"}, "action": "multiply_score", "factor": 1e9},
        {"scope": {"topic": "x"}, "action": "multiply_score", "factor": True},
        {"scope": {"topic": "x"}, "action": "add_score", "value": 0},
        {"scope": {"topic": "x"}, "action": "add_score", "value": 5},
        {"scope": {"global": True}, "action": "exclude"},
        {"scope": {"topic": "x"}, "action": "style", "note": "be brief"},
        {"scope": {"global": True}, "action": "style", "note": "  "},
        {"scope": {"claim_type": "gossip"}, "action": "exclude"},
        {"scope": {"topic": "  "}, "action": "exclude"},
        {"scope": {"topic": "x"}, "action": "exclude", "active": "yes"},
        ["not", "a", "rule"],
    ],
    ids=[
        "unknown-action", "two-scopes", "zero-factor", "huge-factor", "bool-factor",
        "zero-add", "huge-add", "global-exclude", "scoped-style", "blank-note",
        "unknown-claim-type", "blank-topic", "non-bool-active", "not-a-dict",
    ],
)  # fmt: skip
def test_a_rule_this_system_cannot_apply_is_refused(raw: Any) -> None:
    assert rule_from_json(raw) is None


def test_a_topic_is_matched_in_normalize_form() -> None:
    rule = rule_from_json({"scope": {"topic": "Transfer Rumors"}, "action": "exclude"})

    assert rule is not None and rule.scope == ("topic", "transfer_rumors")


def test_an_unusable_reply_is_no_rules_and_invalid_rules_are_counted() -> None:
    assert preferences.parse_reply("not json").rules == []
    assert preferences.parse_reply('{"rules": "none"}').rules == []

    parsed = preferences.parse_reply(
        "```json\n"
        + json.dumps({"rules": [{**LESS_RUMORS, "active": False}, {"action": "boost"}]})
        + "\n```"
    )

    # A proposed rule starts active whatever the model said.
    assert [r.to_json() for r in parsed.rules] == [{**LESS_RUMORS, "active": True}]
    assert parsed.dropped == 1


def test_the_offline_parser_reads_the_simple_phrasings() -> None:
    request = LLMRequest(
        model="small",
        prompt=preferences.build_prompt(
            "Less transfer rumors, no celebrity gossip and more tactics. Explain the why",
            [],
        ),
        task=preferences.TASK,
    )

    parsed = preferences.parse_reply(preferences.offline_reply(request))

    assert [r.to_json() for r in parsed.rules] == [
        {**LESS_RUMORS, "active": True},
        {"scope": {"topic": "celebrity_gossip"}, "action": "exclude", "active": True},
        {"scope": {"topic": "tactics"}, "action": "add_score", "value": 0.15, "active": True},
        {"scope": {"global": True}, "action": "style", "note": "explain the why", "active": True},
    ]


@pytest.mark.anyio
async def test_parse_sends_the_text_and_the_known_topics() -> None:
    client = FakeLLMClient([json.dumps({"rules": [LESS_RUMORS]})])

    parsed = await preferences.parse(
        client,
        "less transfer rumors",
        known_topics=["transfer_rumors", "premier_league"],
        model="small",
        budget=TokenBudget(limit=10_000),
    )

    assert parsed.rules == [rule_from_json(LESS_RUMORS)]
    (request,) = client.requests
    assert request.task == preferences.TASK
    assert json.loads(request.prompt) == {
        "text": "less transfer rumors",
        "known_topics": ["transfer_rumors", "premier_league"],
    }


# ── Effect on selection ────────────────────────────────────────────────────


def candidate(
    story_id: int,
    topic: str,
    *,
    importance: int = 3,
    claim_type: str = "reported_fact",
    entities: list[dict[str, str]] | None = None,
) -> Candidate:
    return Candidate(
        story_id=story_id,
        claim_type=claim_type,
        independent_source_count=2,
        max_trust=Decimal("0.90"),
        parent_story_id=None,
        last_seen_at=NOON,
        last_aired_on=None,
        importance=importance,
        embedding=[1.0 if i == story_id else 0.0 for i in range(16)],
        topics=[topic],
        entities=entities or [],
        source=f"source_{story_id}",
    )


#: Three story slots.
THREE = RANK_CONFIG.open_signoff_seconds + 3 * RANK_CONFIG.seconds_per_story

#: The rumor story is the day's most important, so it is picked unless a rule says otherwise.
POOL = [
    candidate(1, "transfer_rumors", importance=5),
    candidate(2, "tactics"),
    candidate(3, "mlb"),
    candidate(4, "ai_infrastructure"),
]


def picked(rules: list[Rule], pool: list[Candidate] = POOL) -> list[int]:
    chosen = select(pool, DAY, target_seconds=THREE, limit=7, config=RANK_CONFIG, rules=rules)
    return [c.story.story_id for c in chosen]


def rule(raw: dict[str, Any], *, active: bool = True) -> Rule:
    parsed = rule_from_json({**raw, "active": active})
    assert parsed is not None
    return parsed


def test_an_active_multiply_rule_changes_the_selection() -> None:
    assert 1 in picked([])

    assert 1 not in picked([rule(LESS_RUMORS)])


def test_a_deactivated_rule_changes_nothing() -> None:
    assert picked([rule(LESS_RUMORS, active=False)]) == picked([])


def test_the_recorded_score_is_the_adjusted_one() -> None:
    def score_of_1(rules: list[Rule]) -> float:
        pool = [candidate(1, "transfer_rumors"), candidate(2, "tactics"), candidate(3, "mlb")]
        chosen = select(pool, DAY, target_seconds=THREE, limit=7, config=RANK_CONFIG, rules=rules)
        return next(c.score for c in chosen if c.story.story_id == 1)

    assert score_of_1([rule(LESS_RUMORS)]) == pytest.approx(0.3 * score_of_1([]))


def test_an_exclude_rule_takes_the_story_out_however_it_scores() -> None:
    pool = [*POOL[:3], candidate(4, "opinion_pieces", importance=5, claim_type="opinion")]
    assert 4 in picked([], pool)

    exclude_opinion = rule({"scope": {"claim_type": "opinion"}, "action": "exclude"})

    assert 4 not in picked([exclude_opinion], pool)


def test_an_entity_rule_lifts_a_story_about_that_entity() -> None:
    arsenal = [{"name": "Arsenal", "type": "org"}]
    pool = [*POOL, candidate(5, "premier_league", importance=1, entities=arsenal)]
    assert 5 not in picked([], pool)

    more_arsenal = rule({"scope": {"entity": "arsenal"}, "action": "add_score", "value": 0.5})

    assert 5 in picked([more_arsenal], pool)


# ── Effect through the script stage ────────────────────────────────────────


def add_preference(conn: Connection, rules: list[dict[str, Any]]) -> int:
    return conn.execute(
        text("""
            INSERT INTO preferences (text_raw, parsed_rules)
            VALUES ('typed', CAST(:rules AS jsonb)) RETURNING id
        """),
        {"rules": json.dumps(rules)},
    ).scalar_one()


async def scripted_payload(conn: Connection, new_source: NewSource) -> dict[str, Any]:
    """Run the script stage on eight stories, each on its own topic, one about rumors.

    The rumor story is the most important, so only a rule keeps it out of the
    seven slots.
    """
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    rumor = items.add("Club weighs bid for striker", importance=5)
    for _ in range(7):
        items.add()
    conn.execute(text("UPDATE items SET topics = ARRAY['topic_' || id]"))
    conn.execute(
        text("UPDATE items SET topics = '{transfer_rumors}' WHERE id = :id"), {"id": rumor}
    )
    cluster(conn, episode_date=DAY)
    client = FakeLLMClient([answer()])
    await script(
        conn, client, episode_date=DAY, config=SCRIPT_CONFIG, budget=TokenBudget(limit=10**7)
    )
    return prompt_payload(client.requests[0])


@pytest.mark.anyio
async def test_style_rules_reach_the_script_prompt(conn: Connection, new_source: NewSource) -> None:
    add_preference(conn, [{**STYLE, "active": True}, {**LESS_RUMORS, "active": False}])

    payload = await scripted_payload(conn, new_source)

    assert payload["style"] == ["explain the why, skip the score"]


@pytest.mark.anyio
async def test_no_active_style_rule_means_no_style_in_the_prompt(
    conn: Connection, new_source: NewSource
) -> None:
    add_preference(conn, [{**STYLE, "active": False}])

    payload = await scripted_payload(conn, new_source)

    assert "style" not in payload


@pytest.mark.anyio
async def test_a_stored_active_rule_changes_what_the_script_stage_picks(
    conn: Connection, new_source: NewSource
) -> None:
    without = await scripted_payload(conn, new_source)
    assert "Club weighs bid for striker" in [s["title"] for s in without["stories"]]

    conn.execute(text("TRUNCATE sources, episodes CASCADE"))
    add_preference(conn, [{**LESS_RUMORS, "active": True}])
    with_rule = await scripted_payload(conn, new_source)

    assert "Club weighs bid for striker" not in [s["title"] for s in with_rule["stories"]]


def test_active_rules_skips_switched_off_and_invalid_ones(conn: Connection) -> None:
    add_preference(conn, [{**LESS_RUMORS, "active": False}, {"action": "boost"}])
    add_preference(conn, [{**STYLE, "active": True}])

    assert preferences.active_rules(conn) == [rule(STYLE)]


# ── The page ───────────────────────────────────────────────────────────────


class BrokenLLM:
    async def complete(self, request: LLMRequest) -> Completion:
        raise ConnectionError("provider down")

    async def embed(self, texts: Any, *, model: str) -> Any:
        raise ConnectionError("provider down")


def make_config(tmp_path: Path) -> WebConfig:
    return WebConfig(
        feed_token=TOKEN,
        public_base_url="https://earbrief.example.test",
        audio_dir=tmp_path,
        admin_token=ADMIN,
    )


def client_for(conn: Connection, config: WebConfig, llm: LLMClient | None) -> TestClient:
    """``llm=None`` leaves the choice to ``LLM_PROVIDER``, as in production."""
    app = create_app(config, llm_client=llm)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    return TestClient(app)


@pytest.fixture
def config(tmp_path: Path) -> WebConfig:
    return make_config(tmp_path)


@pytest.fixture
async def episode(conn: Connection, new_source: NewSource, config: WebConfig) -> int:
    episode_id = await scripted_episode(conn, new_source, stories=3)
    return published(conn, config, episode_id=episode_id)


def stored(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("SELECT episode_id, text_raw, parsed_rules FROM preferences ORDER BY id")
    ).mappings()
    return [dict(r) for r in rows]


@pytest.mark.parametrize("params", [{"e": "1"}, {"e": "1", "t": ""}], ids=["missing", "empty"])
def test_feedback_without_a_token_is_404_before_any_connection(
    tmp_path: Path, params: dict[str, str]
) -> None:
    app = create_app(make_config(tmp_path), engine=UNREACHABLE, llm_client=FakeLLMClient())
    with TestClient(app) as client:
        assert client.get("/feedback", params=params).status_code == 404
        assert client.post("/feedback", params=params, data={"text": "x"}).status_code == 404
        assert client.post("/feedback/rate", params=params).status_code == 404
        assert client.post("/feedback/rules", params=params).status_code == 404


# A token that is present has to be checked against the rotated tokens in the
# database (earbrief.feed_tokens), so these need a connection.
@pytest.mark.parametrize(
    "params",
    [{"e": "1", "t": "wrong"}, {"e": "1", "t": ADMIN}, {"e": "1", "t": TOKEN[:-1]}],
    ids=["wrong", "admin-token", "prefix"],
)
def test_feedback_without_the_feed_token_is_404(
    conn: Connection, config: WebConfig, params: dict[str, str]
) -> None:
    with client_for(conn, config, FakeLLMClient()) as client:
        assert client.get("/feedback", params=params).status_code == 404
        assert client.post("/feedback", params=params, data={"text": "x"}).status_code == 404
        assert client.post("/feedback/rate", params=params).status_code == 404
        assert client.post("/feedback/rules", params=params).status_code == 404


@pytest.mark.anyio
async def test_typed_feedback_is_stored_verbatim_with_its_rule_and_shown_back(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    llm = OfflineLLMClient(preferences.RESPONDERS)
    with client_for(conn, config, llm) as client:
        response = client.post(
            "/feedback",
            params={"e": episode, "t": TOKEN},
            data={"text": "less transfer rumors"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["referrer-policy"] == "no-referrer"
        page = client.get(response.headers["location"])

    assert stored(conn) == [
        {
            "episode_id": episode,
            "text_raw": "less transfer rumors",
            "parsed_rules": [{**LESS_RUMORS, "active": True}],
        }
    ]
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "“less transfer rumors”" in page.text
    assert "Score topic “transfer_rumors” times 0.3" in page.text
    assert 'role="switch" aria-checked="true"' in page.text
    assert "Saved. The rules below apply" in page.text


@pytest.mark.anyio
async def test_the_toggle_switches_a_rule_off_and_back_on(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    preference_id = add_preference(
        conn, [{**STYLE, "active": True}, {**LESS_RUMORS, "active": True}]
    )
    params = {"e": episode, "t": TOKEN}

    with client_for(conn, config, FakeLLMClient()) as client:
        off = client.post(
            "/feedback/rules", params=params,
            data={"preference_id": preference_id, "index": 1, "active": "false"},
        )  # fmt: skip
        assert off.status_code == 200
        assert 'class="rule off"' in off.text
        assert preferences.active_rules(conn) == [rule(STYLE)]

        client.post(
            "/feedback/rules", params=params,
            data={"preference_id": preference_id, "index": 1, "active": "true"},
        )  # fmt: skip
        assert preferences.active_rules(conn) == [rule(STYLE), rule(LESS_RUMORS)]

        missing = client.post(
            "/feedback/rules", params=params,
            data={"preference_id": preference_id, "index": 7, "active": "false"},
        )  # fmt: skip
        assert missing.status_code == 404


@pytest.mark.anyio
@pytest.mark.parametrize("llm", [None, BrokenLLM()], ids=["no-provider", "provider-down"])
async def test_text_that_cannot_be_parsed_is_still_saved(
    conn: Connection,
    config: WebConfig,
    episode: int,
    llm: LLMClient | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    with client_for(conn, config, llm) as client:
        page = client.post(
            "/feedback", params={"e": episode, "t": TOKEN}, data={"text": "less transfer rumors"}
        )

    assert [(r["text_raw"], r["parsed_rules"]) for r in stored(conn)] == [
        ("less transfer rumors", [])
    ]
    assert "could not be turned into rules" in page.text


@pytest.mark.anyio
async def test_an_empty_box_saves_nothing(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    with client_for(conn, config, FakeLLMClient()) as client:
        page = client.post("/feedback", params={"e": episode, "t": TOKEN}, data={"text": "  "})

    assert stored(conn) == []
    assert "the box was empty" in page.text


@pytest.mark.anyio
async def test_thumbs_record_one_rating_per_segment_the_latest_winning(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    segment_id = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'story' LIMIT 1"),
        {"e": episode},
    ).scalar_one()
    params = {"e": episode, "t": TOKEN}

    with client_for(conn, config, FakeLLMClient()) as client:
        client.post("/feedback/rate", params=params, data={"segment_id": segment_id, "rating": 1})
        page = client.post(
            "/feedback/rate", params=params, data={"segment_id": segment_id, "rating": -1}
        )
        bad = client.post(
            "/feedback/rate", params=params, data={"segment_id": segment_id, "rating": 2}
        )

    ratings = conn.execute(text("SELECT segment_id, rating FROM segment_ratings")).all()
    assert [tuple(r) for r in ratings] == [(segment_id, -1)]
    assert 'aria-label="thumbs down"\n                        aria-pressed="true"' in page.text
    assert bad.status_code == 422


@pytest.mark.anyio
async def test_a_segment_from_another_episode_or_not_a_story_cannot_be_rated(
    conn: Connection, config: WebConfig, episode: int
) -> None:
    open_segment = conn.execute(
        text("SELECT id FROM segments WHERE episode_id = :e AND kind = 'open'"), {"e": episode}
    ).scalar_one()
    params = {"e": episode, "t": TOKEN}

    with client_for(conn, config, FakeLLMClient()) as client:
        not_a_story = client.post(
            "/feedback/rate", params=params, data={"segment_id": open_segment, "rating": 1}
        )
        nowhere = client.post(
            "/feedback/rate", params=params, data={"segment_id": 10**12, "rating": 1}
        )

    assert not_a_story.status_code == 404
    assert nowhere.status_code == 404


@pytest.mark.anyio
async def test_an_unpublished_episode_has_no_feedback_page(
    conn: Connection, config: WebConfig, new_source: NewSource
) -> None:
    episode_id = await scripted_episode(conn, new_source, stories=2)

    with client_for(conn, config, FakeLLMClient()) as client:
        assert client.get("/feedback", params={"e": episode_id, "t": TOKEN}).status_code == 404


def test_the_page_lists_the_episodes_story_segments(conn: Connection, config: WebConfig) -> None:
    episode_id = published(conn, config)
    with client_for(conn, config, FakeLLMClient()) as client:
        page = client.get("/feedback", params={"e": episode_id, "t": TOKEN})

    assert page.status_code == 200
    assert "No story segments in this episode." in page.text
    assert "Nothing typed yet." in page.text
