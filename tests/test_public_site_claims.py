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

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection

from earbrief import opening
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
    # Production's web defaults: sign-in on, FIRST_EPISODE_JOBS unset (first_episode_jobs=False).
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


def test_box_leaves_first_episode_jobs_off() -> None:
    # The premise of the next test: production ships with the jobs off (EAR-59 checklist).
    assert not _box_sets("FIRST_EPISODE_JOBS")


@pytest.mark.parametrize("route", PAGES)
def test_no_page_promises_a_first_episode_within_minutes_while_the_jobs_are_off(
    client: TestClient, route: str
) -> None:
    # FIRST_EPISODE_JOBS unset: onboarding queues nothing and the subscribe page says the first
    # episode arrives tomorrow morning. The public pages must not say otherwise.
    page = _text(client.get(route).text)
    assert "within minutes" not in page
    assert "queues their first episode" not in page


@pytest.mark.parametrize("route", PAGES)
def test_no_page_claims_a_global_spend_cap_while_the_box_sets_none(
    client: TestClient, route: str
) -> None:
    if _box_sets("GLOBAL_DAILY_SPEND_CENTS"):
        pytest.fail("GLOBAL_DAILY_SPEND_CENTS is now set on the box: drop this test's premise")
    page = _text(client.get(route).text)
    assert "global cap" not in page and "global one" not in page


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
