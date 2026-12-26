"""The web player (EAR-B12): ``GET /listen/<id>`` and ``POST /listen/<id>/rate``.

The routes run against the rolled-back test connection, like tests/test_web.py.
The thumbs must write ``segment_ratings`` exactly as ``POST /feedback/rate``
does, so the parity tests run the same presses through both and compare.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief.web.app import WebConfig
from test_multi_listener import add_listener, listener_id, owned_by
from test_tts import scripted_episode
from test_web import BASE, TOKEN, client_for, published, timed

ADMIN = "admin-token-for-tests"
#: Open, two stories, sign-off: the timings TTS would leave.
SPANS = [(0, 4_000), (4_600, 31_250), (31_850, 60_000), (60_600, 64_100)]


@pytest.fixture
def config(tmp_path) -> WebConfig:
    return WebConfig(feed_token=TOKEN, public_base_url=BASE, audio_dir=tmp_path, admin_token=ADMIN)


@pytest.fixture
def client(conn: Connection, config: WebConfig) -> Iterator[TestClient]:
    with client_for(conn, config) as client:
        yield client


@pytest.fixture
async def episode(conn: Connection, new_source: NewSource, config: WebConfig) -> int:
    episode_id = await scripted_episode(conn, new_source, stories=2)
    published(conn, config, episode_id=episode_id)
    timed(conn, episode_id, SPANS)
    return episode_id


def segment_ids(conn: Connection, episode_id: int, kind: str = "story") -> list[int]:
    return list(
        conn.execute(
            text("SELECT id FROM segments WHERE episode_id = :e AND kind = :k ORDER BY position"),
            {"e": episode_id, "k": kind},
        ).scalars()
    )


def ratings(conn: Connection) -> list[tuple[int, int]]:
    rows = conn.execute(text("SELECT segment_id, rating FROM segment_ratings ORDER BY segment_id"))
    return [tuple(r) for r in rows]


def headlines(conn: Connection, episode_id: int) -> list[str]:
    return list(
        conn.execute(
            text("""
                SELECT i.title FROM segments s
                JOIN stories st ON st.id = s.story_id
                JOIN items i ON i.id = st.canonical_item_id
                WHERE s.episode_id = :id AND s.kind = 'story' ORDER BY s.position
            """),
            {"id": episode_id},
        ).scalars()
    )


# ── The page ───────────────────────────────────────────────────────────────


@pytest.mark.anyio
async def test_the_player_plays_the_episode_with_its_chapters(
    conn: Connection, client: TestClient, episode: int
) -> None:
    page = client.get(f"/listen/{episode}", params={"t": TOKEN})

    assert page.status_code == 200
    assert f'src="/audio/{episode}.mp3"' in page.text
    # One row and scrubber part per story, at the chapter's start, as the feed's chapters have
    # them. The open and the sign-off are not listed.
    for start_ms, _ in SPANS[1:-1]:
        assert f'data-start="{start_ms / 1000}"' in page.text
    for start_ms, _ in (SPANS[0], SPANS[-1]):
        assert f'data-start="{start_ms / 1000}"' not in page.text
    for title in headlines(conn, episode):
        assert f'<span class="queue__title">{title}</span>' in page.text
        assert f'aria-label="Skip to: {title}"' in page.text
    for title in ["Open", "Sign-off"]:
        assert f'data-title="{title}"' not in page.text
    assert '<time class="queue__length">0:27</time>' in page.text
    # The audio served under that src is the episode, range support and all.
    audio = client.get(f"/audio/{episode}.mp3", headers={"Range": "bytes=0-2"})
    assert audio.status_code == 206 and audio.content == b"ID3"


@pytest.mark.anyio
async def test_only_story_chapters_have_thumbs(
    conn: Connection, client: TestClient, episode: int
) -> None:
    page = client.get(f"/listen/{episode}", params={"t": TOKEN}).text

    for segment_id in segment_ids(conn, episode):
        assert page.count(f'name="segment_id" value="{segment_id}"') == 2
    for kind in ("open", "signoff"):
        for segment_id in segment_ids(conn, episode, kind):
            assert f'name="segment_id" value="{segment_id}"' not in page
    assert page.count('data-rating="1"') == page.count('data-rating="-1"') == 2


@pytest.mark.anyio
async def test_the_page_is_private_and_links_to_and_from_the_feedback_page(
    client: TestClient, episode: int
) -> None:
    page = client.get(f"/listen/{episode}", params={"t": TOKEN})
    feedback = client.get("/feedback", params={"e": episode, "t": TOKEN})

    assert page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert f'href="/feedback?e={episode}&amp;t={TOKEN}"' in page.text
    assert f'href="/listen/{episode}?t={TOKEN}"' in feedback.text


# ── Thumbs ─────────────────────────────────────────────────────────────────


def press(client: TestClient, route: str, episode: int, segment_id: int, rating: int, **kw):
    """One thumb press through ``route``: ``feedback`` or ``listen``."""
    data = {"segment_id": segment_id, "rating": rating}
    if route == "feedback":
        return client.post(
            "/feedback/rate", params={"e": episode, "t": TOKEN}, data=data, follow_redirects=False
        )
    return client.post(
        f"/listen/{episode}/rate", params={"t": TOKEN}, data=data, follow_redirects=False, **kw
    )


JSON = {"headers": {"Accept": "application/json"}}


@pytest.mark.anyio
async def test_a_thumb_from_the_player_writes_segment_ratings_as_the_feedback_page_does(
    conn: Connection, client: TestClient, episode: int
) -> None:
    first, second = segment_ids(conn, episode)
    presses = [(first, 1), (second, -1), (first, -1)]  # the latest press wins
    after: dict[str, list] = {}

    for route in ("feedback", "listen"):
        with conn.begin_nested() as savepoint:
            for segment_id, rating in presses:
                assert press(client, route, episode, segment_id, rating, **JSON).status_code < 400
            after[route] = conn.execute(
                text("""
                    SELECT segment_id, rating, updated_at IS NOT NULL AS stamped
                    FROM segment_ratings ORDER BY segment_id
                """)
            ).all()
            savepoint.rollback()

    assert after["listen"] == after["feedback"]
    assert [tuple(r) for r in after["listen"]] == [(first, -1, True), (second, -1, True)]


@pytest.mark.anyio
async def test_the_player_gets_json_back_so_playback_goes_on(
    conn: Connection, client: TestClient, episode: int
) -> None:
    first, _ = segment_ids(conn, episode)

    response = press(client, "listen", episode, first, 1, **JSON)

    assert response.status_code == 200
    assert response.json() == {"segment_id": first, "rating": 1}
    assert response.headers["cache-control"] == "no-store"
    assert ratings(conn) == [(first, 1)]


@pytest.mark.anyio
async def test_without_script_a_thumb_redirects_back_to_the_player_showing_it(
    conn: Connection, client: TestClient, episode: int
) -> None:
    first, _ = segment_ids(conn, episode)

    response = press(client, "listen", episode, first, -1)
    page = client.get(response.headers["location"])

    assert response.status_code == 303
    assert response.headers["location"] == f"/listen/{episode}?t={TOKEN}#chapter-{first}"
    assert f'id="chapter-{first}"' in page.text
    assert 'aria-label="Less like this: ' in page.text
    pressed = page.text.split(f'value="{first}"')[2]  # the thumbs-down form
    assert 'aria-pressed="true"' in pressed.split("</form>")[0]


@pytest.mark.anyio
@pytest.mark.parametrize("route", ["feedback", "listen"])
@pytest.mark.parametrize(
    ("what", "status"), [("bad-rating", 422), ("not-a-story", 404), ("nowhere", 404)]
)
async def test_the_player_refuses_what_the_feedback_page_refuses(
    conn: Connection, client: TestClient, episode: int, route: str, what: str, status: int
) -> None:
    first, _ = segment_ids(conn, episode)
    (opening,) = segment_ids(conn, episode, "open")
    segment_id, rating = {
        "bad-rating": (first, 2),
        "not-a-story": (opening, 1),
        "nowhere": (10**12, 1),
    }[what]

    assert press(client, route, episode, segment_id, rating, **JSON).status_code == status
    assert ratings(conn) == []


# ── Who can open it ────────────────────────────────────────────────────────


@pytest.mark.anyio
@pytest.mark.parametrize("token", [None, "", "wrong", ADMIN, TOKEN[:-1]])
async def test_without_the_feed_token_the_player_is_a_404(
    conn: Connection, client: TestClient, episode: int, token: str | None
) -> None:
    params = {} if token is None else {"t": token}
    (first, _) = segment_ids(conn, episode)

    assert client.get(f"/listen/{episode}", params=params).status_code == 404
    rate = client.post(
        f"/listen/{episode}/rate", params=params, data={"segment_id": first, "rating": 1}
    )
    assert rate.status_code == 404
    assert ratings(conn) == []


@pytest.mark.anyio
async def test_an_unpublished_episode_or_a_bad_id_has_no_player(
    conn: Connection, new_source: NewSource, client: TestClient, config: WebConfig
) -> None:
    unpublished = await scripted_episode(conn, new_source, stories=2)

    for name in [unpublished, 10**12, "abc", "1.mp3", 10**19]:
        assert client.get(f"/listen/{name}", params={"t": TOKEN}).status_code == 404


@pytest.mark.anyio
async def test_a_token_opens_and_rates_only_its_own_listeners_episodes(
    conn: Connection,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    episode: int,
    config: WebConfig,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    guest_token = add_listener(conn, capsys, "guest")
    guest = listener_id(conn, "guest")
    theirs = owned_by(conn, published(conn, config, dt.date(2026, 11, 5)), guest)
    first, _ = segment_ids(conn, episode)

    own = client.get(f"/listen/{theirs}", params={"t": guest_token})
    other = client.get(f"/listen/{episode}", params={"t": guest_token})
    rate_other = client.post(
        f"/listen/{episode}/rate",
        params={"t": guest_token},
        data={"segment_id": first, "rating": 1},
        headers={"Accept": "application/json"},
    )

    assert own.status_code == 200
    assert other.status_code == 404
    assert rate_other.status_code == 404
    assert ratings(conn) == []
