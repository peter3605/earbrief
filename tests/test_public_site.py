"""EAR-61: the public site, `/` and `/how-it-works` (docs/specs/public-site.md).

Covers: both pages render with every database dependency refusing and carry no secret (EI-5);
the hero with sign-in on and off (EI-11); the header nav; the product page no longer holds the
write-up, which lives on /how-it-works and links back; Open Graph tags with and without
PUBLIC_BASE_URL; the Open Graph PNG's size; and the weight, `preload` and no-external-request
budget that Lighthouse's score rests on. The inline form posting to /waitlist is tested beside the
waitlist's own tests (test_waitlist.py). The moved /how-it-works content checks are in test_web.py.
"""

from __future__ import annotations

import dataclasses
import re
import struct
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection

from earbrief.mailer import FakeMailer
from earbrief.web import create_app
from earbrief.web.app import WebConfig, get_conn, get_tx

BASE = "https://earbrief.example.test"
FEED, ADMIN, SALT = "feed-" + "f" * 30, "admin-" + "a" * 30, "salt-" + "s" * 30
PAGES = ["/", "/how-it-works"]
STATIC = Path(__file__).resolve().parent.parent / "src/earbrief/web/static"


def config(tmp_path: Path, *, signin: bool = True, base: str | None = BASE) -> WebConfig:
    return WebConfig(
        feed_token=FEED,
        public_base_url=base,
        audio_dir=tmp_path,
        admin_token=ADMIN,
        listen_salt=SALT if signin else None,
        mailer=FakeMailer() if signin else None,
    )


def refusing_client(conn: Connection, cfg: WebConfig) -> Iterator[TestClient]:
    app = create_app(cfg)

    def refuse() -> Iterator[Connection]:
        raise AssertionError("a public page opened a database connection")
        yield conn  # pragma: no cover

    app.dependency_overrides[get_conn] = refuse
    app.dependency_overrides[get_tx] = refuse
    with TestClient(app) as client:
        yield client


@pytest.fixture
def on(conn: Connection, tmp_path: Path) -> Iterator[TestClient]:
    yield from refusing_client(conn, config(tmp_path))


@pytest.fixture
def off(conn: Connection, tmp_path: Path) -> Iterator[TestClient]:
    yield from refusing_client(conn, config(tmp_path, signin=False))


@pytest.fixture
def no_base(conn: Connection, tmp_path: Path) -> Iterator[TestClient]:
    yield from refusing_client(conn, config(tmp_path, signin=False, base=None))


@pytest.mark.parametrize("route", PAGES)
def test_public_pages_read_no_database_and_hold_no_secret(on: TestClient, route: str) -> None:
    response = on.get(route)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=3600"
    assert "noindex" not in response.text
    for secret in (FEED, ADMIN, SALT):
        assert secret not in response.text


@pytest.mark.parametrize("route", PAGES)
def test_public_pages_render_with_sign_in_and_the_base_url_unset(
    no_base: TestClient, route: str
) -> None:
    assert no_base.get(route).status_code == 200


def test_home_with_sign_in_on_has_the_inline_form_and_the_sign_in_link(on: TestClient) -> None:
    page = on.get("/").text
    form = re.search(r'<form[^>]*action="/waitlist"[^>]*>.*?</form>', page, re.S)
    assert form and 'method="post"' in form.group(0)
    assert re.search(r'<label for="email">[^<]+</label>', form.group(0))
    assert 'id="email" name="email" type="email"' in form.group(0)
    assert "Join the waitlist" in form.group(0)
    assert "topics" not in form.group(0)
    assert re.search(r'Already invited\? <a href="/signin">Sign in</a>', page)
    assert "not open to new listeners yet" not in page


def test_home_with_sign_in_off_has_neither_and_says_it_is_not_open(off: TestClient) -> None:
    page = off.get("/").text
    assert "<form" not in page
    assert "/waitlist" not in page and "/signin" not in page
    assert "not open to new listeners yet" in page


def test_the_header_nav_shows_sign_in_only_when_sign_in_is_on(
    on: TestClient, off: TestClient
) -> None:
    for route in [*PAGES, "/privacy", "/terms"]:
        nav = re.search(r'<nav aria-label="Main">.*?</nav>', on.get(route).text, re.S).group(0)
        assert 'href="/how-it-works"' in nav and 'href="/signin"' in nav, route
        nav = re.search(r'<nav aria-label="Main">.*?</nav>', off.get(route).text, re.S).group(0)
        assert 'href="/how-it-works"' in nav and "/signin" not in nav, route


def test_the_footer_links_how_it_works_on_every_public_page(on: TestClient) -> None:
    for route in [*PAGES, "/privacy", "/terms"]:
        footer = on.get(route).text.split('<footer class="site-footer">')[1]
        assert 'href="/how-it-works"' in footer, route


def test_home_pitches_and_links_to_the_write_up_without_holding_it(on: TestClient) -> None:
    page = on.get("/").text
    assert "<h1>A few minutes of news, made for you each morning</h1>" in page
    assert 'id="sample-heading"' in page and 'id="trust-heading"' in page
    assert 'href="/how-it-works"' in page
    assert "one-listener project" not in page
    assert '<svg class="diagram"' not in page
    assert 'id="architecture-heading"' not in page and 'id="how-heading"' not in page


def test_how_it_works_is_one_h1_and_links_back_to_the_sample(on: TestClient) -> None:
    page = on.get("/how-it-works").text
    assert page.count("<h1") == 1 and "How earbrief is built" in page
    assert '<a href="/">Hear a sample</a>' in page
    # Brought up to date for many listeners.
    assert "Many listeners" in page and "waitlist" in page.lower() and "S3" in page


def og(page: str) -> dict[str, str]:
    tags = re.findall(
        r'<meta (?:property|name)="((?:og|twitter):[a-z_:]+)" content="([^"]*)"', page
    )
    return dict(tags)


@pytest.mark.parametrize("route", PAGES)
def test_open_graph_tags_carry_absolute_urls_when_the_base_url_is_set(
    on: TestClient, route: str
) -> None:
    page = on.get(route).text
    tags = og(page)
    description = re.search(r'<meta name="description" content="([^"]+)"', page).group(1)
    assert tags["og:description"] == description
    assert tags["og:title"] and tags["og:site_name"] == "Earbrief" and tags["og:type"] == "website"
    assert tags["twitter:card"] == "summary_large_image"
    assert tags["og:url"] == BASE + route
    assert tags["og:image"] == BASE + "/static/og/earbrief-og.png"
    assert (tags["og:image:width"], tags["og:image:height"]) == ("1200", "630")
    assert tags["og:image:alt"]
    assert on.get("/static/og/earbrief-og.png").status_code == 200


@pytest.mark.parametrize("route", PAGES)
def test_the_four_url_tags_are_absent_without_the_base_url(no_base: TestClient, route: str) -> None:
    tags = og(no_base.get(route).text)
    for gone in ("og:url", "og:image", "og:image:width", "og:image:height", "og:image:alt"):
        assert gone not in tags, gone
    assert tags["og:title"] and tags["og:description"] and tags["twitter:card"]


def test_the_open_graph_image_is_a_1200_by_630_png_under_200_kb() -> None:
    data = (STATIC / "og/earbrief-og.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    assert struct.unpack(">II", data[16:24]) == (1200, 630)
    assert len(data) < 200 * 1024
    assert (STATIC / "og/earbrief-og.svg").read_text().lstrip().startswith("<?xml")


def test_the_stylesheet_and_fonts_stay_small_and_on_this_site() -> None:
    sheets = {path.name: path.read_text(encoding="utf-8") for path in STATIC.rglob("*.css")}
    assert "earbrief.css" in sheets
    for name, css in sheets.items():
        assert len(css.encode()) < 32 * 1024, name
        assert "@import" not in css, name
    urls = re.findall(r"url\(\s*[\"']?([^\"')]*)", sheets["earbrief.css"])
    assert urls and all(url.startswith("/static/") for url in urls), urls
    for name, css in sheets.items():
        assert name == "earbrief.css" or "url(" not in css, name
    fonts = sorted((STATIC / "fonts").glob("*.woff2"))
    assert 1 <= len(fonts) <= 2
    for font in fonts:
        assert font.stat().st_size < 64 * 1024, font.name
    assert {f"/static/fonts/{font.name}" for font in fonts} == set(urls)


@pytest.mark.parametrize("route", PAGES)
def test_the_page_budget_for_speed_and_accessibility(on: TestClient, route: str) -> None:
    response = on.get(route)
    page = response.text
    assert len(response.content) < 40 * 1024
    for audio in re.findall(r"<audio[^>]*>", page):
        assert 'preload="none"' in audio
    for img in re.findall(r"<img[^>]*>", page):
        assert all(attr in img for attr in ("width=", "height=", "alt="))
    # No third-party request of any kind: every src and href is on this site.
    for url in re.findall(r'\b(?:src|href|action)="([^"]*)"', page):
        assert not re.match(r"(?:[a-z]+:)?//", url) or url.startswith("data:"), url
    assert "@import" not in page
    # The shared stylesheet, and on the home page its own file (decision 0033).
    sheets = re.findall(r'<link rel="stylesheet" href="([^"]*)">', page)
    assert sheets == ["/static/earbrief.css"] + (["/static/home.css"] if route == "/" else [])
    assert page.count('rel="stylesheet"') == len(sheets)
    assert not re.search(r"<script[^>]+src=", page)
    assert "<style" not in page and ' style="' not in page


def test_the_first_episode_sentence_follows_the_first_episode_jobs_setting(
    conn: Connection, tmp_path: Path
) -> None:
    # Off (the default): the next daily run, no promise of minutes. On: the jobs build it within
    # minutes. Read from the web app's own config; no database (EI-5).
    for jobs, minutes in ((False, False), (True, True)):
        cfg = dataclasses.replace(config(tmp_path), first_episode_jobs=jobs)
        gen = refusing_client(conn, cfg)
        try:
            client = next(gen)
            page = " ".join(re.sub(r"<[^>]+>", " ", client.get("/how-it-works").text).split())
        finally:
            gen.close()
        assert ("within minutes" in page) is minutes
        assert ("is made in the next daily run" in page) is (not minutes)
