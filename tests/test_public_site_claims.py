"""EAR-61 tester: the public pages' claims hold for production as deployed with its defaults.

docs/specs/public-site.md: "Every claim about how Earbrief works must be true of the code and
docs/DESIGN.md today ... a claim that is not true is left out." A feature that is off until Peter
turns it on (a setting left unset in box/docker-compose.box.yml) is not true today, so a public page
may not describe it as running.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import opening
from earbrief.listeners import PRIMARY
from earbrief.mailer import FakeMailer
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_tx

ROOT = Path(__file__).resolve().parent.parent
BOX_COMPOSE = ROOT / "box/docker-compose.box.yml"
PAGES = ["/", "/how-it-works"]


def _box_sets(name: str) -> bool:
    """Whether the production compose file sets ``name`` (comments ignored)."""
    for line in BOX_COMPOSE.read_text().splitlines():
        code = line.split("#", 1)[0]
        if re.match(rf"\s*{name}\s*:", code):
            return True
    return False


def _text(page: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", page).lower().split())


@pytest.fixture
def client(conn: Connection, tmp_path: Path) -> Iterator[TestClient]:
    # Sign-in on, and the code's default for first-episode jobs (first_episode_jobs=False).
    cfg = WebConfig(
        feed_token="feed-" + "f" * 30,
        public_base_url="https://earbrief.example.test",
        audio_dir=tmp_path,
        admin_token="admin-" + "a" * 30,
        listen_salt="salt-" + "s" * 30,
        mailer=FakeMailer(),
    )
    assert cfg.first_episode_jobs is False
    app = create_app(cfg)

    def refuse() -> Iterator[Connection]:
        raise AssertionError("a public page opened a database connection")
        yield conn  # pragma: no cover

    app.dependency_overrides[get_conn] = refuse
    app.dependency_overrides[get_tx] = refuse
    with TestClient(app) as c:
        yield c


def test_the_box_sets_the_launch_settings_for_web_only() -> None:
    # EAR-67. These open sign-in and the waitlist and turn on first-episode jobs, whose timer is
    # installed (apps-infra PR 25). test_public_site.py checks /how-it-works says "within minutes"
    # exactly when the jobs are on, so the page follows this setting.
    import yaml

    launch = {
        "SMTP_HOST": "email-smtp.us-east-1.amazonaws.com",
        "SMTP_PORT": "587",
        "MAIL_FROM": "signin@earbrief.peterho.dev",
        "MAX_ACTIVE_LISTENERS": "6",
        "FIRST_EPISODE_JOBS": "1",
    }
    services = yaml.safe_load(BOX_COMPOSE.read_text())["services"]
    for name, service in services.items():
        env = service.get("environment", {})
        found = {key: env[key] for key in launch if key in env}
        assert found == (launch if name == "web" else {}), name


@pytest.mark.parametrize("route", PAGES)
def test_no_page_promises_a_first_episode_within_minutes_while_the_jobs_are_off(
    client: TestClient, route: str
) -> None:
    # FIRST_EPISODE_JOBS unset: onboarding queues nothing and the subscribe page says the first
    # episode comes from the next daily run. The public pages must not say otherwise.
    page = _text(client.get(route).text)
    assert "within minutes" not in page
    assert "queues their first episode" not in page


@pytest.mark.parametrize("service", ["worker", "tick", "jobs"])
def test_the_box_sets_a_positive_global_daily_spend_cap(service: str) -> None:
    # Peter, 2026-12-10: 300 cents. Pages may mention the cap; removing it from any service that
    # builds an episode (or setting something run.py would ignore) fails here. EAR-47d: set once
    # in the shared settings; yaml.safe_load resolves the merge keys.
    import yaml

    compose = yaml.safe_load(BOX_COMPOSE.read_text())
    value = compose["services"][service]["environment"]["GLOBAL_DAILY_SPEND_CENTS"]
    assert str(value).isdecimal() and int(value) > 0


@pytest.mark.parametrize("route", PAGES)
def test_no_page_claims_a_second_model_provider_while_the_box_sets_none(
    client: TestClient, route: str
) -> None:
    if _box_sets("LLM_FALLBACK_PROVIDER"):
        pytest.fail("LLM_FALLBACK_PROVIDER is now set on the box: drop this test's premise")
    page = _text(client.get(route).text)
    assert "falls back to a second" not in page


def test_the_home_pages_ai_claim_matches_the_disclosure_every_open_carries(
    client: TestClient,
) -> None:
    # The claim stands on opening.disclosed, applied to every stored open (tested in
    # test_legal_pages.py); here: the disclosure exists, is idempotent, and the page says AI.
    assert opening.disclosed("Hi.") == f"{opening.AI_DISCLOSURE} Hi."
    assert opening.disclosed(opening.disclosed("Hi.")) == f"{opening.AI_DISCLOSURE} Hi."
    assert "written and read by ai" in _text(client.get("/").text)


@pytest.mark.parametrize("route", PAGES)
def test_no_page_says_every_name_and_number_is_checked_while_the_local_segment_is_on(
    client: TestClient, route: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Round 3: grounding (script._ground) checks story segments only. With production's defaults
    # (LOCAL_SEGMENT unset means on, and the box does not turn it off) every episode also carries
    # the traffic and weather segment: temperatures, a precipitation percentage and street names
    # from live NWS and DC GIS data, "not ranked, grounded or judged" (script.py). The model's
    # open and sign-off are not grounded either. So "every name and number in the script is
    # checked against the source articles" is not true on the default path.
    from earbrief.local import LocalConfig

    monkeypatch.delenv("LOCAL_SEGMENT", raising=False)
    assert LocalConfig.from_env() is not None
    assert not _box_sets("LOCAL_SEGMENT")
    page = _text(client.get(route).text)
    raw = client.get(route).text.lower()
    assert "every name and number in the script" not in page
    assert "whose every name and number" not in page
    assert "every name and number checked" not in raw


# ── EAR-61b: trust and sources wording ───────────────────────────────────────────────────────────


def _stage(page: str, title: str) -> str:
    """The text of the how-it-works stage whose bold title is ``title``."""
    match = re.search(rf"<strong>{re.escape(title)}\.</strong>(.*?)</li>", page, re.S)
    assert match, f"no stage called {title!r}"
    return _text(match.group(1))


@pytest.mark.parametrize("route", PAGES)
def test_each_page_scopes_its_checking_claim_to_news_stories(
    client: TestClient, route: str
) -> None:
    page = _text(client.get(route).text)
    if route == "/":
        # EAR-B43's wording: the claim names what is checked (names and numbers), in what (each
        # news story), against what (that story's headlines and summaries), and what a failure does.
        assert "every news story is checked before you hear it" in page
        assert "names and numbers must match the source" in page
        assert (
            "code compares each news story with the headlines and summaries it came from."
            " a story that fails is dropped." in page
        )
        return
    assert re.search(
        r"names? and numbers? in each news story|each name and number must appear in that story",
        page,
    )
    assert "story's source articles" in page or "that story's sources" in page
    assert "dropped" in page


def test_the_home_page_does_not_mention_the_local_segment(client: TestClient) -> None:
    page = _text(client.get("/").text)
    assert "traffic" not in page and "weather" not in page


@pytest.fixture
def story_items(conn: Connection, new_source: NewSource) -> object:
    import test_script as ts

    return ts.Items(
        conn,
        *(
            new_source(n, source_class="outlet", trust_score=0.9)
            for n in ("Guardian", "BBC", "NPR", "PBS")
        ),
    )


@pytest.mark.anyio
async def test_premise_script_drops_a_segment_that_fails_grounding(
    conn: Connection, story_items: object
) -> None:
    # The claim "a story that fails the check is dropped" rests on this: the story whose segment
    # fails grounding in the draft and its retry does not air, and no backfill brings it back.
    import test_script as ts

    story_items.many(ts.STORIES_AT_420)  # type: ignore[attr-defined]
    client = ts.FakeLLMClient([ts.answer(ts.spoil(0)), ts.answer(ts.spoil(0)), ts.reframed])
    report = await ts.run(conn, client)
    sent = [s["story_id"] for s in ts.payloads(client)[0]["stories"]]
    assert report.grounding_dropped == 1
    assert sent[0] not in ts.aired_ids(conn)
    assert ts.aired_ids(conn) == sent[1:]


def test_how_it_works_describes_the_local_segment_as_written_by_code(client: TestClient) -> None:
    stage = _stage(client.get("/how-it-works").text, "Traffic and weather")
    assert "written by code, not by a model" in stage
    assert "national weather service" in stage
    assert "road-closure" in stage
    assert "without it" in stage


def test_premise_local_py_makes_no_model_call_and_fetches_the_named_urls() -> None:
    from earbrief import local

    source = (ROOT / "src/earbrief/local.py").read_text()
    imports = [ln for ln in source.splitlines() if re.match(r"\s*(import|from)\s", ln)]
    assert not [ln for ln in imports if re.search(r"llm|anthropic|openai", ln, re.I)]
    assert "FakeLLMClient" not in source and "complete(" not in source
    assert local.NWS_FORECAST_URL.startswith("https://api.weather.gov/")
    assert all("maps2.dcgis.dc.gov" in url for url in local.DDOT_LAYER_URLS)
    assert "RoadClosures" in local.DDOT_LAYER_URLS[0]


def test_how_it_works_names_the_live_data_fetches_beside_the_feeds(client: TestClient) -> None:
    page = client.get("/how-it-works").text
    stage = _stage(page, "Only allowlisted sources")
    assert "national weather service" in stage and "road-closure" in stage
    assert "fixed in code" in stage
    desc = re.search(r'<desc id="diagram-desc">(.*?)</desc>', page, re.S)
    assert desc
    text = _text(desc.group(1))
    assert "national weather service" in text and "road-closure" in text


def test_the_script_stage_names_a_writing_model_and_checking_code(client: TestClient) -> None:
    stage = _stage(client.get("/how-it-works").text, "Script, then check it")
    assert "larger model writes" in stage
    assert "code checks every news story before it is voiced" in stage
    assert "never voiced unchecked" in stage
    assert "added by code" in stage
    assert "smaller model scores" in stage
    # True on the retry, backfill, reframe and judge-rewrite paths, and with a spent budget: the
    # words promise a check before voicing, not a number of calls or a judge score.
    assert "one call" not in stage and "always" not in stage


@pytest.mark.parametrize("route", PAGES)
def test_no_page_overclaims_the_script(client: TestClient, route: str) -> None:
    page = _text(client.get(route).text).replace("chapter markers mark every segment", "")
    for banned in ("grounded", "one model call", "one call", "every episode", "every segment"):
        assert banned not in page, banned
    for unchecked in ("open", "sign-off", "traffic and weather"):
        assert not re.search(rf"{unchecked}[^.]*(is|are) checked against", page), unchecked


# ── EAR-61b tester: the script stage and the checking claim on every path ───────────────────────


@pytest.mark.anyio
async def test_the_script_stage_is_true_of_the_sign_off_when_the_budget_skips_the_reframe(
    client: TestClient, conn: Connection, story_items: object
) -> None:
    # Brief, done-when 4: the stage's words hold with a spent budget (reframe skipped). On that
    # path a story is dropped, the spend cap refuses the reframe and code's fixed open and fixed
    # sign-off air: no model wrote either. A stage that says a model writes the sign-off must say
    # so.
    import test_script as ts
    from earbrief.script import FALLBACK_SIGNOFF

    story_items.many(ts.STORIES_AT_420 + 2)  # type: ignore[attr-defined]
    client_llm = ts.FakeLLMClient([ts.answer(ts.spoil(0)), ts.answer(ts.spoil(0))])
    report = await ts.run(conn, client_llm, can_spend=lambda _tokens: False)
    rows = ts.segments(conn)
    assert report.reframed and report.open_template
    assert rows[-1]["kind"] == "signoff" and rows[-1]["script_text"] == FALLBACK_SIGNOFF

    stage = _stage(client.get("/how-it-works").text, "Script, then check it")
    if re.search(r"model writes[^.]*sign-off", stage):
        assert re.search(r"fixed (open[^.]*and )?sign-off|fixed closing", stage), stage


@pytest.mark.parametrize("route", PAGES)
def test_no_page_says_the_check_reads_the_articles(client: TestClient, route: str) -> None:
    # Premise: grounding compares a segment with one item's normalized headline, two-sentence
    # summary, entity names and outlet names (grounding.violations over StoryFacts), and EI-7
    # means no article text is ever fetched. So no page may say the check is against the
    # articles themselves.
    from earbrief.grounding import StoryFacts

    fields = {n for n in vars(StoryFacts) if not n.startswith("_")}
    assert fields == {
        "title", "summary", "entities", "source", "cites_source", "needs_attribution",
        "claim_type",
    }  # fmt: skip
    page = _text(client.get(route).text)
    assert not re.search(r"checked against [^.]*articles", page), route


@pytest.mark.anyio
async def test_the_script_stage_is_true_of_the_sign_off_when_only_the_open_fails_its_check(
    client: TestClient, conn: Connection, story_items: object
) -> None:
    # Brief, done-when 4, round 2: the stage's words hold when every story airs and only the open
    # fails its check. On that path code replaces the open with its template, but the model's own
    # sign-off airs: nothing fixed replaces it. So the stage may not say a fixed sign-off is used
    # when the open fails its check.
    import test_script as ts

    story_items.many(ts.STORIES_AT_420)  # type: ignore[attr-defined]
    bad_open = "Good morning. Here is the news. We start in the news."
    model_signoff = "That is all for today."
    report = await ts.run(conn, ts.FakeLLMClient([ts.answer(open=bad_open, signoff=model_signoff)]))
    assert report.open_template and not report.reframed
    assert ts.segments_by_kind(conn, "signoff") == [model_signoff]

    stage = _stage(client.get("/how-it-works").text, "Script, then check it")
    assert not re.search(r"fixed open\w* and sign-off[^.,;]*when the open fails", stage), stage


# ── EAR-61b tester, round 3: the open-only fallback on the reframe and judge-rewrite paths ───────


@pytest.mark.anyio
@pytest.mark.parametrize("path", ["reframe", "judge rewrite"])
async def test_the_script_stage_is_true_of_the_sign_off_when_a_later_open_fails_its_check(
    client: TestClient, path: str
) -> None:
    # Brief, done-when 4: the stage's words hold on the reframe and judge-rewrite paths. When a
    # usable reframe or a kept judge rewrite has an open that fails opening.check, code replaces
    # the open only; the model's sign-off airs, not FALLBACK_SIGNOFF. So the stage may say a fixed
    # sign-off is used only when the model cannot reword the open and sign-off.
    import dataclasses
    import json

    import test_episode_structure as es
    from earbrief.judge import CRITERIA, JudgeConfig
    from earbrief.llm import FakeLLMClient
    from earbrief.script import FALLBACK_SIGNOFF

    sections = ["business", "tech", "sports"]
    if path == "reframe":
        # The business lead fails grounding twice; the reframe hands off to business anyway.
        llm = FakeLLMClient([es.draft(True), es.draft(True), es.reframe_reply("business")])
        result, report = await es.compose_with(llm)
        assert report.reframed
        sections = ["tech", "sports"]
    else:
        low = json.dumps(dict.fromkeys(CRITERIA, 1) | {"notes": "Flat."})
        high = json.dumps(dict.fromkeys(CRITERIA, 5) | {"notes": "Good."})
        llm = FakeLLMClient([es.draft(), low, es.draft(open_text="Hello again."), high])
        judged = dataclasses.replace(es.CONFIG, judge=JudgeConfig(model="small"))
        result, report = await es.compose_with(llm, judged)
        assert report.judge_rewrite_kept
    assert report.open_template
    assert result.open == opening.template(es.EPISODE, sections)
    assert result.signoff == "Until tomorrow." != FALLBACK_SIGNOFF

    stage = _stage(client.get("/how-it-works").text, "Script, then check it")
    assert not re.search(r"fixed open\w* and sign-off[^.,;]*when the open fails", stage), stage
    assert re.search(r"fixed open\w* of its own when the open fails", stage), stage


@pytest.mark.parametrize("service", ["worker", "tick", "jobs"])
def test_the_box_spend_cap_is_300_cents_as_run_reads_it(
    service: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # EAR-47c: the value on the box, read by the morning run's own parser, is a 300-cent cap.
    import yaml

    from earbrief.run import RunLimits

    compose = yaml.safe_load(BOX_COMPOSE.read_text())
    env = compose["services"][service]["environment"]
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", str(env["GLOBAL_DAILY_SPEND_CENTS"]))
    assert RunLimits.from_env().global_cap_cents == 300
    monkeypatch.delenv("GLOBAL_DAILY_SPEND_CENTS")
    assert RunLimits.from_env().global_cap_cents is None  # EI-11: unset in code is still no cap


# ── EAR-B43: each claim on the new home page, tied to the code or a shipped file ────────────────


def _home(client: TestClient) -> str:
    return _text(client.get("/").text)


def test_premise_only_outlets_chosen_by_hand_are_read(
    client: TestClient, conn: Connection, new_source: NewSource
) -> None:
    import yaml

    import test_eligibility
    import test_private_items
    from earbrief import email_in

    assert "only outlets we chose by hand" in _home(client)
    assert "no aggregators and no social media" in _home(client)
    assert "nothing gets added while the show is being made" in _home(client)
    # Ingest reads the enabled rows of the sources table and nothing else.
    test_eligibility.test_only_allowlisted_sources_are_read(conn, new_source)
    # The shipped allowlist holds no aggregator and no social platform.
    shipped = yaml.safe_load((ROOT / "config/sources.yaml").read_text())["sources"]
    hosts = [urlsplit(s["url"]).hostname for s in shipped if s["url"]]
    assert len(hosts) > 20
    # The one source with no URL to judge is the email one: its senders are not our outlets.
    unfetched = [(s["name"], s["kind"]) for s in shipped if not s["url"]]
    assert unfetched == [(email_in.DEFAULT_SOURCE, "email")]
    for host in hosts:
        assert not re.search(
            r"(^|\.)(x\.com|twitter\.com|reddit\.com|facebook\.com|instagram\.com|tiktok\.com|"
            r"youtube\.com|bsky\.app|mastodon\.social|news\.google\.com|news\.yahoo\.com|"
            r"flipboard\.com|ycombinator\.com|rsshub\.app|feedburner\.com)$",
            host,
        ), host
    # Nothing but the allowlist sync adds a source, so building a show cannot.
    adds = [
        path.name
        for path in (ROOT / "src/earbrief").rglob("*.py")
        if re.search(r"insert\s+into\s+sources\b", path.read_text(), re.I)
    ]
    assert adds == ["sources.py"]
    # What is forwarded reaches its forwarder alone: nobody else's episode can carry it, and the
    # webhook stores every message as the primary's (only their address may forward).
    test_private_items.test_a_story_only_a_newsletter_backs_is_not_another_listeners_candidate(
        conn, new_source
    )
    new_source(email_in.DEFAULT_SOURCE, kind="email", source_class="newsletter", url=None)
    message = (ROOT / "tests/fixtures/email/autoforward.eml").read_bytes()
    stored = email_in.store(conn, email_in.parse_message(message))
    owner = text("SELECT listener_id FROM raw_items WHERE id = :id")
    assert conn.execute(owner, {"id": stored.raw_item_id}).scalar_one() == PRIMARY


def test_premise_a_story_is_compared_with_its_headline_and_summary(client: TestClient) -> None:
    from types import SimpleNamespace

    from earbrief import grounding

    assert "with the headlines and summaries it came from" in _home(client)
    facts = SimpleNamespace(
        title="Council approves tram line",
        summary="The council passed the plan by 7 votes.",
        entities=(),
        source="WTOP",
        cites_source=None,
        needs_attribution=False,
        claim_type="reported_fact",
    )

    def reasons(said: str) -> set[str]:
        return {
            reason.split(":")[0]
            for reason in grounding.violations(said, 30, facts)
            if reason.split(":")[0] in ("number", "entity")
        }

    assert reasons("The plan passed by 7 votes.") == set()
    assert reasons("The plan passed by 9 votes.") == {"number"}
    assert "entity" in reasons("The plan was praised by Mayor Goldberg.")


def test_premise_two_copies_of_one_report_count_once(
    client: TestClient, conn: Connection, new_source: NewSource
) -> None:
    import test_cluster

    assert "if one outlet repeats another, that is one source" in _home(client)
    test_cluster.test_an_outlet_and_one_citing_it_count_as_one(conn, new_source)


@pytest.mark.anyio
async def test_premise_an_episode_links_its_original_articles(
    client: TestClient, conn: Connection, new_source: NewSource, tmp_path: Path
) -> None:
    import test_web

    assert "you can open the original articles from any episode" in _home(client)
    config = test_web.WebConfig(
        feed_token=test_web.TOKEN, public_base_url=test_web.BASE, audio_dir=tmp_path
    )
    with test_web.client_for(conn, config) as web:
        await test_web.test_the_description_lists_the_stories_with_source_links(
            conn, new_source, web, config
        )


def test_premise_a_typed_wish_becomes_a_setting_that_can_be_switched_off(
    client: TestClient, conn: Connection
) -> None:
    from earbrief import preferences

    assert "say it once and it becomes a setting you can see and switch off" in _home(client)
    rule = preferences.Rule(scope=("topic", "transfers"), action="exclude")
    preferences.store(conn, "no transfer gossip", [rule], episode_id=None)
    (stored,) = preferences.active_rules(conn)
    listed = conn.execute(text("SELECT id FROM preferences")).scalar_one()
    assert preferences.set_active(conn, listed, 0, False)
    assert stored not in preferences.active_rules(conn)
    assert preferences.active_rules(conn) == []


def test_premise_a_rating_changes_the_next_episode(
    client: TestClient, conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    import contextlib

    import test_profile
    import test_rank
    from earbrief import profile, run
    from earbrief.listeners import Listener

    assert "rate a story and tomorrow\u2019s episode learns from it" in _home(client)

    class Engine:
        def connect(self) -> contextlib.nullcontext[None]:
            return contextlib.nullcontext()

        def begin(self) -> contextlib.nullcontext[object]:
            tx = type("Tx", (), {"execute": lambda self, statement: None})
            return contextlib.nullcontext(tx())

    # The morning step learns every listener's thumbs (test_profile.py covers what is learned)...
    updated: list[int] = []
    with monkeypatch.context() as patch:
        patch.setattr(
            run, "all_listeners", lambda conn: [Listener(1, "primary"), Listener(2, "guest")]
        )
        patch.setattr(profile, "update", lambda conn, *, listener_id: updated.append(listener_id))
        run.profile_update_best_effort(Engine())  # type: ignore[arg-type]
    assert updated == [1, 2]
    # ...the run takes that step before it ranks, and the profile changes what is picked.
    with monkeypatch.context() as patch:
        test_profile.test_the_daily_run_updates_the_profile_before_the_pipeline(conn, patch)
    test_rank.test_the_profile_changes_what_is_picked_first()


def test_premise_the_apps_named_are_the_ones_onboarding_links(client: TestClient) -> None:
    from earbrief.onboarding import app_links

    names = [name.lower() for name, _ in app_links("https://example.test/feed.xml")]
    assert f"plays in {names[0]}, {names[1]} and {names[2]}" in _home(client)


def test_premise_it_is_free_with_limited_places(client: TestClient) -> None:
    import tomllib

    import yaml

    assert "free, with limited places" in _home(client)
    assert "earbrief is free and invite-only" in _text(client.get("/terms").text)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    paid = ("stripe", "paddle", "braintree", "paypal", "lemonsqueezy")
    assert not [d for d in project["dependencies"] if d.lower().startswith(paid)]
    web = yaml.safe_load(BOX_COMPOSE.read_text())["services"]["web"]["environment"]
    assert int(web["MAX_ACTIVE_LISTENERS"]) > 0
