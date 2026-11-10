"""Cold start: seeding the profile from the setup conversation (design section 9.0).

- **The math** — ``seed_weight = max(0, 1 - completed/60)``, the blend, the seed
  vector and the bandit priors table, no database.
- **The parser** — setup goes through the feedback parser (one code path), which
  then also returns interest statements.
- **The page** — ``/setup`` against the rolled-back connection: what it writes,
  what a second setup does to the first, and what a failure leaves alone.
- **The effect** — a seeded profile changes what the script stage picks.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import preferences
from earbrief import profile as profiles
from earbrief.cluster import cluster
from earbrief.llm import (
    EMBEDDING_DIMS,
    Embeddings,
    FakeLLMClient,
    LLMClient,
    LLMRequest,
    OfflineLLMClient,
    TokenBudget,
    fake_embedding,
)
from earbrief.profile import PRIORS, blend, seed_vector, seed_weight
from earbrief.script import prompt_payload, script
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_tx
from test_preferences import ADMIN, DAY, TOKEN, UNREACHABLE, BrokenLLM
from test_script import CONFIG as SCRIPT_CONFIG
from test_script import Items, answer

INTERESTS_MD = Path(__file__).resolve().parents[1] / "config" / "interests.md"


def close(a: Sequence[float], b: Sequence[float], tol: float = 1e-6) -> bool:
    return len(a) == len(b) and all(
        math.isclose(x, y, abs_tol=tol) for x, y in zip(a, b, strict=True)
    )


def unit(axis: int, dims: int = 4) -> list[float]:
    return [1.0 if i == axis else 0.0 for i in range(dims)]


# ── The math ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("completed", "weight"),
    [(0, 1.0), (15, 0.75), (30, 0.5), (59, 1 / 60), (60, 0.0), (61, 0.0), (500, 0.0)],
)
def test_seed_weight_is_one_minus_completed_over_sixty_floored_at_zero(
    completed: int, weight: float
) -> None:
    assert seed_weight(completed) == pytest.approx(weight)


@pytest.mark.parametrize("completed", [0, 12, 30, 45, 60, 90])
def test_the_blend_is_the_normalized_weighted_sum(completed: int) -> None:
    seed, learned = [0.6, 0.8, 0.0, 0.0], unit(2)
    w = max(0.0, 1 - completed / 60)
    raw = [w * s + (1 - w) * lv for s, lv in zip(seed, learned, strict=True)]
    norm = math.sqrt(sum(x * x for x in raw))

    blended = blend(seed, learned, completed)

    assert blended is not None
    assert close(blended, [x / norm for x in raw])
    assert math.isclose(math.sqrt(sum(x * x for x in blended)), 1.0)


def test_the_seed_rules_until_listening_data_arrives_and_is_gone_after_sixty() -> None:
    seed, learned = unit(0), unit(1)

    assert blend(seed, learned, 0) == seed
    assert blend(seed, learned, 60) == learned
    assert blend(seed, None, 500) == seed, "no learned vector yet: the seed, however old"
    assert blend(None, learned, 0) == learned, "setup skipped: the learned vector alone"
    assert blend(None, None, 0) is None, "neither: no profile, ranking redistributes"


def test_the_seed_is_the_normalized_mean_of_the_statement_embeddings() -> None:
    vectors = [unit(0), unit(1), [0.0, 1.0, 0.0, 0.0]]

    assert close(seed_vector(vectors), [1 / math.sqrt(5), 2 / math.sqrt(5), 0.0, 0.0])
    with pytest.raises(ValueError):
        seed_vector([])
    with pytest.raises(ValueError):
        seed_vector([[0.0, 0.0], [0.0, 0.0]])


def test_bandit_priors_follow_the_section_9_0_table() -> None:
    assigned = profiles.priors(
        ["tactics", "mlb", "football_general", "celebrity_gossip", "cooking", "Rumors!"],
        stated=["tactics", "mlb", "rumors"],
        excluded=["celebrity_gossip", "rumors"],
        similarity={"football_general": 0.72, "cooking": 0.1, "tactics": 0.0},
    )

    assert {t: (p.alpha, p.beta, p.disabled) for t, p in assigned.items()} == {
        "tactics": (3, 1, False),
        "mlb": (3, 1, False),
        "football_general": (1, 1, False),
        "celebrity_gossip": (1, 1, True),
        "cooking": (1, 3, False),
        # Stated and excluded both: excluded wins, and the label is normalized.
        "rumors": (1, 1, True),
    }
    assert PRIORS["stated"].kind == "stated"


def test_the_interests_file_answers_both_setup_questions() -> None:
    want, dont_want = profiles.default_answers(INTERESTS_MD)

    assert len(want.splitlines()) == 14
    assert want.splitlines()[0].startswith("- the biggest world news overnight")
    assert len(dont_want.splitlines()) == 4
    assert "celebrity and entertainment gossip" in dont_want
    # Lists under other headings (teams, topics, outlets) are not answers.
    assert "Baltimore Ravens" not in want + dont_want


def test_no_interests_file_is_a_blank_form(tmp_path: Path) -> None:
    assert profiles.default_answers(tmp_path / "missing.md") == ("", "")


# ── The parser ─────────────────────────────────────────────────────────────

SETUP_REPLY = {
    "rules": [{"scope": {"topic": "celebrity_gossip"}, "action": "exclude"}],
    "interests": [
        "tactical analysis of Premier League matches, not transfer rumors",
        "MLB roster moves and front-office decision-making",
        "  tactical analysis of Premier League matches, not transfer rumors ",
        42,
    ],
    "interest_topics": ["Premier League", "mlb", "mlb"],
}


def test_a_setup_reply_carries_interests_and_their_topics() -> None:
    parsed = preferences.parse_reply(json.dumps(SETUP_REPLY), setup=True)

    assert parsed.interests == [
        "tactical analysis of Premier League matches, not transfer rumors",
        "MLB roster moves and front-office decision-making",
    ]
    assert parsed.interest_topics == ["premier_league", "mlb"]
    assert [r.action for r in parsed.rules] == ["exclude"]


def test_a_feedback_reply_never_carries_interests() -> None:
    parsed = preferences.parse_reply(json.dumps(SETUP_REPLY))

    assert parsed.interests == [] and parsed.interest_topics == []
    assert len(parsed.rules) == 1


@pytest.mark.anyio
async def test_setup_is_sent_to_the_same_parser_marked_as_setup() -> None:
    client = FakeLLMClient([json.dumps(SETUP_REPLY)])
    text_raw = preferences.setup_text("- tactics", "- gossip")

    await preferences.parse(
        client,
        text_raw,
        known_topics=["mlb"],
        model="small",
        budget=TokenBudget(limit=10**6),
        setup=True,
    )

    (request,) = client.requests
    assert request.task == preferences.TASK and request.system == preferences.SYSTEM
    assert json.loads(request.prompt) == {"text": text_raw, "known_topics": ["mlb"], "setup": True}


def test_the_offline_parser_reads_a_setup_answer_line_by_line() -> None:
    want, dont_want = profiles.default_answers(INTERESTS_MD)
    prompt = preferences.build_prompt(
        preferences.setup_text(want, dont_want), ["soccer", "ai", "cooking"], setup=True
    )
    reply = preferences.offline_reply(LLMRequest(model="small", prompt=prompt))
    parsed = preferences.parse_reply(reply, setup=True)

    assert len(parsed.interests) == 14
    assert parsed.interests[0].startswith("the biggest world news overnight")
    assert parsed.interest_topics == ["soccer", "ai"]
    assert parsed.rules[0].scope == ("topic", "celebrity_and_entertainment_gossip")
    assert all(r.action == "exclude" for r in parsed.rules) and len(parsed.rules) == 4


# ── The page ───────────────────────────────────────────────────────────────


class SetupLLM(FakeLLMClient):
    """A scripted parse, and embeddings from a table with the fake as fallback.

    The table lets a test put a topic label right next to an interest statement,
    which the fake's near-orthogonal vectors never do.
    """

    def __init__(self, reply: dict[str, Any], vectors: Mapping[str, list[float]] = {}) -> None:
        super().__init__([json.dumps(reply)])
        self.vectors = dict(vectors)

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        self.embed_requests.append(list(texts))
        return Embeddings([self.vectors.get(t) or fake_embedding(t) for t in texts], len(texts))


STATEMENTS = SETUP_REPLY["interests"][:2]
REPLY = {
    "rules": [
        {"scope": {"topic": "celebrity_gossip"}, "action": "exclude"},
        {"scope": {"global": True}, "action": "style", "note": "explain the why"},
    ],
    "interests": STATEMENTS,
    "interest_topics": ["premier_league", "mlb"],
}


def make_config(tmp_path: Path, interests: Path = INTERESTS_MD) -> WebConfig:
    return WebConfig(
        feed_token=TOKEN,
        public_base_url="https://earbrief.example.test",
        audio_dir=tmp_path,
        admin_token=ADMIN,
        interests_path=interests,
    )


def client_for(conn: Connection, config: WebConfig, llm: LLMClient | None) -> TestClient:
    app = create_app(config, llm_client=llm)

    def _conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_tx] = _conn
    return TestClient(app)


def submit(client: TestClient, want: str = "- tactics\n- mlb", dont: str = "- gossip") -> str:
    response = client.post(
        "/setup",
        params={"t": ADMIN},
        data={"want": want, "dont_want": dont},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.headers["location"]


def known_topic(conn: Connection, new_source: NewSource, topic: str) -> None:
    """Make ``topic`` one a recent story had, so the parser is told about it."""
    items = Items(conn, new_source(f"Source {topic}", source_class="outlet"))
    item = items.add(axis=len(topic))
    conn.execute(
        text("UPDATE items SET topics = ARRAY[:t] WHERE id = :id"), {"t": topic, "id": item}
    )
    cluster(conn, episode_date=DAY)
    conn.execute(text("UPDATE stories SET last_seen_at = now()"))


def stored_setups(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("SELECT episode_id, kind, text_raw, parsed_rules FROM preferences ORDER BY id")
    ).mappings()
    return [dict(r) for r in rows]


def arm_table(conn: Connection) -> dict[str, tuple[float, float, int, str, bool]]:
    return {
        a["topic"]: (a["alpha"], a["beta"], a["trials"], a["prior"], a["disabled"])
        for a in profiles.arms(conn)
    }


@pytest.mark.parametrize(
    "params",
    [{}, {"t": ""}, {"t": "wrong"}, {"t": TOKEN}],
    ids=["missing", "empty", "wrong", "feed"],
)
def test_setup_needs_the_admin_token_and_refuses_before_any_connection(
    tmp_path: Path, params: dict[str, str]
) -> None:
    app = create_app(make_config(tmp_path), engine=UNREACHABLE, llm_client=FakeLLMClient())
    with TestClient(app) as client:
        assert client.get("/setup", params=params).status_code == 404
        assert client.post("/setup", params=params, data={"want": "x"}).status_code == 404


def test_the_form_is_prefilled_from_the_interests_file(conn: Connection, tmp_path: Path) -> None:
    with client_for(conn, make_config(tmp_path), FakeLLMClient()) as client:
        page = client.get("/setup", params={"t": ADMIN})

    assert page.status_code == 200
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "- the biggest world news overnight" in page.text
    assert "- celebrity and entertainment gossip" in page.text
    assert "Not set up yet" in page.text


@pytest.mark.anyio
async def test_completing_setup_writes_rules_interests_seed_and_priors(
    conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    for topic in ("football_tactics", "cooking"):
        known_topic(conn, new_source, topic)
    # "football tactics" sits right on the first statement; "cooking" is far from both.
    llm = SetupLLM(REPLY, {"football tactics": fake_embedding(STATEMENTS[0])})

    with client_for(conn, make_config(tmp_path), llm) as client:
        location = submit(client)
        page = client.get(location)

    assert "m=seeded" in location
    assert "profile is seeded" in page.text and STATEMENTS[1] in page.text

    # parsed_rules: the setup row, text verbatim, belonging to no episode.
    (row,) = stored_setups(conn)
    assert row["episode_id"] is None and row["kind"] == "setup"
    assert row["text_raw"] == preferences.setup_text("- tactics\n- mlb", "- gossip")
    assert [r["action"] for r in row["parsed_rules"]] == ["exclude", "style"]
    assert all(r["active"] for r in row["parsed_rules"])

    # The interest statements, and the seed made from them.
    profile = profiles.load(conn)
    assert profile is not None and profile.seeded_at is not None
    assert profile.interests == STATEMENTS
    expected = seed_vector([fake_embedding(s) for s in STATEMENTS])
    assert profile.seed_embedding is not None and close(profile.seed_embedding, expected, 1e-5)
    assert profile.embedding is not None and close(profile.embedding, expected, 1e-5)
    assert len(profile.embedding) == EMBEDDING_DIMS

    # One parse, one embeddings call: the statements, then every topic label.
    assert len(llm.requests) == 1
    (embedded,) = llm.embed_requests
    assert embedded[:2] == STATEMENTS
    assert set(embedded[2:]) == {"football tactics", "cooking", "premier league", "mlb"}

    assert arm_table(conn) == {
        "premier_league": (3, 1, 0, "stated", False),
        "mlb": (3, 1, 0, "stated", False),
        "football_tactics": (1, 1, 0, "adjacent", False),
        "cooking": (1, 3, 0, "other", False),
        "celebrity_gossip": (1, 1, 0, "excluded", True),
    }


@pytest.mark.anyio
async def test_a_second_setup_replaces_the_first_without_erasing_what_was_learned(
    conn: Connection, tmp_path: Path
) -> None:
    config = make_config(tmp_path)
    with client_for(conn, config, SetupLLM(REPLY)) as client:
        submit(client)
    # Listening has taught the mlb arm something since.
    conn.execute(text("UPDATE bandit_arms SET alpha = 7, beta = 2, trials = 6 WHERE topic = 'mlb'"))

    second = {
        "rules": [{"scope": {"topic": "mlb"}, "action": "exclude"}],
        "interests": ["AI infrastructure and developer tooling"],
        "interest_topics": ["ai"],
    }
    with client_for(conn, config, SetupLLM(second)) as client:
        submit(client, want="- AI tooling", dont="- baseball")

    first_row, second_row = stored_setups(conn)
    assert [r["active"] for r in first_row["parsed_rules"]] == [False, False]
    assert [r["active"] for r in second_row["parsed_rules"]] == [True]
    assert [r.scope for r in preferences.active_rules(conn)] == [("topic", "mlb")]

    profile = profiles.load(conn)
    assert profile is not None and profile.interests == ["AI infrastructure and developer tooling"]
    assert profile.embedding is not None
    assert close(profile.embedding, fake_embedding("AI infrastructure and developer tooling"), 1e-5)

    arms = arm_table(conn)
    assert arms["ai"] == (3, 1, 0, "stated", False)
    # Tried arms keep their posterior; only the label and the switch follow the answer.
    assert arms["mlb"] == (7, 2, 6, "excluded", True)
    # Untried arms from the first answer are re-seeded from the second.
    assert arms["premier_league"] == (1, 3, 0, "other", False)
    assert arms["celebrity_gossip"] == (1, 3, 0, "other", False)


@pytest.mark.anyio
async def test_a_feedback_exclusion_disables_its_arm_at_setup(
    conn: Connection, tmp_path: Path
) -> None:
    conn.execute(
        text("INSERT INTO preferences (text_raw, parsed_rules) VALUES ('no golf', :rules)"),
        {"rules": json.dumps([{"scope": {"topic": "golf"}, "action": "exclude", "active": True}])},
    )
    reply = {**REPLY, "interest_topics": ["golf", "mlb"]}
    with client_for(conn, make_config(tmp_path), SetupLLM(reply)) as client:
        submit(client)

    assert arm_table(conn)["golf"] == (1, 1, 0, "excluded", True)
    # Feedback whose episode is gone (episode_id SET NULL) is still feedback, not an
    # earlier setup: a new setup leaves its rules alone.
    assert ("topic", "golf") in [r.scope for r in preferences.active_rules(conn)]


@pytest.mark.anyio
async def test_a_failed_parse_keeps_the_text_and_changes_nothing_else(
    conn: Connection, tmp_path: Path
) -> None:
    config = make_config(tmp_path)
    with client_for(conn, config, SetupLLM(REPLY)) as client:
        submit(client)
    before = profiles.load(conn)

    with client_for(conn, config, BrokenLLM()) as client:
        location = submit(client, want="- something new")

    assert "m=unparsed" in location
    first, second = stored_setups(conn)
    assert all(r["active"] for r in first["parsed_rules"]), "an outage is not a change of mind"
    assert second["parsed_rules"] == [] and "something new" in second["text_raw"]
    assert profiles.load(conn) == before


@pytest.mark.anyio
async def test_an_answer_with_no_interests_keeps_its_rules_but_seeds_nothing(
    conn: Connection, tmp_path: Path
) -> None:
    reply = {"rules": REPLY["rules"], "interests": [], "interest_topics": []}
    with client_for(conn, make_config(tmp_path), SetupLLM(reply)) as client:
        location = submit(client)

    assert "m=no-interests" in location
    assert len(preferences.active_rules(conn)) == 2
    assert profiles.load(conn) is None
    assert profiles.arms(conn) == []


def test_an_empty_answer_saves_nothing(conn: Connection, tmp_path: Path) -> None:
    with client_for(conn, make_config(tmp_path), FakeLLMClient()) as client:
        location = submit(client, want="   ", dont="- gossip")

    assert "m=empty" in location
    assert stored_setups(conn) == []


@pytest.mark.anyio
async def test_setup_works_end_to_end_offline(conn: Connection, tmp_path: Path) -> None:
    want, dont_want = profiles.default_answers(INTERESTS_MD)
    with client_for(conn, make_config(tmp_path), OfflineLLMClient(preferences.RESPONDERS)) as c:
        location = submit(c, want=want, dont=dont_want)

    assert "m=seeded" in location
    profile = profiles.load(conn)
    assert profile is not None and len(profile.interests) == 14
    assert len(preferences.active_rules(conn)) == 4


# ── The effect ─────────────────────────────────────────────────────────────


async def picked_titles(conn: Connection, new_source: NewSource) -> list[str]:
    """Script eight stories on their own axes; the least important is ``Niche``."""
    items = Items(conn, new_source("Guardian", source_class="outlet", trust_score=0.9))
    items.add("Niche", importance=1, axis=1)
    for n in range(7):
        items.add(axis=n + 2)
    conn.execute(text("UPDATE items SET topics = ARRAY['topic_' || id]"))
    cluster(conn, episode_date=DAY)
    client = FakeLLMClient([answer()])
    await script(
        conn, client, episode_date=DAY, config=SCRIPT_CONFIG, budget=TokenBudget(limit=10**7)
    )
    return [s["title"] for s in prompt_payload(client.requests[0])["stories"]]


@pytest.mark.anyio
async def test_a_seeded_profile_changes_what_the_script_stage_picks(
    conn: Connection, new_source: NewSource
) -> None:
    assert "Niche" not in await picked_titles(conn, new_source)

    conn.execute(text("TRUNCATE sources, episodes CASCADE"))
    seed = profiles.Seed(["niche things"], [1.0] + [0.0] * (EMBEDDING_DIMS - 1), {})
    profiles.save_seed(conn, seed)

    assert "Niche" in await picked_titles(conn, new_source)
