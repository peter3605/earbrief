"""EAR-B45a: a browser posts our own forms with ``Origin: null`` (decision 0032).

Pages are sent with ``Referrer-Policy: no-referrer``, so the check has to accept ``null`` when the
browser also says ``Sec-Fetch-Site: same-origin``, and nothing else.
"""

from __future__ import annotations

import pytest
from sqlalchemy import Connection, text

from conftest import NewSource
from earbrief import listeners, preferences
from test_account_pages import GOOD, Env, build
from test_account_pages_probes import active, gossip_rule, rated_episode, ratings
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_onboarding import topics_of
from test_web import TOKEN

FOREIGN = "https://evil.example.test"
OURS = {"Origin": "null", "Sec-Fetch-Site": "same-origin"}
#: Every POST the session cookie authenticates and the same-origin check guards.
GUARDED = {
    "/account/time-zone",
    "/account/topics",
    "/account/rules",
    "/account/rules/toggle",
    "/account/mix/shows",
    "/account/feed-link",
    "/account/delete",
    "/feedback",
    "/feedback/rules",
    "/feedback/rate",
    "/listen/{name}/rate",
}
REFUSED = [
    {"Origin": "null"},
    {"Origin": "null", "Sec-Fetch-Site": ""},
    {"Origin": "null", "Sec-Fetch-Site": "none"},
    {"Origin": "null", "Sec-Fetch-Site": "same-site"},
    {"Origin": "null", "Sec-Fetch-Site": "cross-site"},
    {"Origin": "null", "Sec-Fetch-Site": "Same-Origin"},
    {"Origin": FOREIGN, "Sec-Fetch-Site": "same-origin"},
]


@pytest.fixture
def env(conn, tmp_path, mail, clock) -> Env:
    return build(conn, tmp_path, mail, clock)


def posts(eid: int, seg: list[int], pid: int) -> dict[str, tuple[str, dict]]:
    """``route -> (url, form)``, a valid post for each guarded route. Deletion is last."""
    rule = {"preference_id": pid, "index": 0, "active": "0"}
    rating = {"segment_id": seg[0], "rating": 1}
    return {
        "/account/time-zone": ("/account/time-zone", {"time_zone": "Europe/Paris"}),
        "/account/topics": ("/account/topics", {"topics": ["world"]}),
        "/account/rules/toggle": ("/account/rules/toggle", rule),
        "/account/rules": ("/account/rules", {"text": "less sport"}),
        "/account/feed-link": ("/account/feed-link", {}),
        "/account/mix/shows": ("/account/mix/shows", {}),
        "/feedback": (f"/feedback?e={eid}", {"text": "less celebrity news"}),
        "/feedback/rules": (f"/feedback/rules?e={eid}", rule),
        "/feedback/rate": (f"/feedback/rate?e={eid}", rating),
        "/listen/{name}/rate": (f"/listen/{eid}/rate", rating),
        "/account/delete": ("/account/delete", {"confirm": "delete"}),
    }


def files_for(route: str) -> dict | None:
    """The upload a route needs besides its form."""
    if route != "/account/mix/shows":
        return None
    opml = b'<opml><body><outline type="rss" text="Demo Show"/></body></opml>'
    return {"subscriptions": ("shows.opml", opml, "text/xml")}


def state(conn: Connection, listener: int) -> list[object]:
    """Everything the guarded routes can change for ``listener``."""
    queries = [
        "SELECT time_zone, started_at FROM listeners WHERE id = :l",
        "SELECT interests, seeded_at FROM profile WHERE listener_id = :l",
        "SELECT topic_key FROM listener_topics WHERE listener_id = :l ORDER BY 1",
        "SELECT id, parsed_rules::text FROM preferences WHERE listener_id = :l ORDER BY id",
        "SELECT count(*) FROM feed_tokens WHERE listener_id = :l",
        "SELECT r.segment_id, r.rating FROM segment_ratings r JOIN segments s "
        "ON s.id = r.segment_id JOIN episodes e ON e.id = s.episode_id "
        "WHERE e.listener_id = :l ORDER BY 1",
    ]
    return [conn.execute(text(q), {"l": listener}).all() for q in queries]


def test_the_list_names_every_post_route_that_has_the_check(env: Env) -> None:
    """A new POST route must be put on one side or the other."""
    unguarded = {
        "/signin",
        "/signin/confirm",
        "/signout",
        "/waitlist",
        "/onboarding/about",
        "/onboarding/topics",
        "/onboarding/feed-link",
        "/setup",
        "/admin/invite",
        "/email-in",
    }
    found = {
        route.path
        for route in env.client.app.routes
        if "POST" in getattr(route, "methods", ()) and not route.path.startswith("/api/")
    }
    assert found - unguarded == GUARDED


@pytest.mark.anyio
async def test_every_session_post_accepts_our_own_forms_null_origin(
    env: Env, conn: Connection, new_source: NewSource
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    pid = gossip_rule(env, env.me)
    forms = posts(eid, seg, pid)
    assert set(forms) == GUARDED

    for route, (url, data) in forms.items():
        response = env.client.post(
            url, data=data, files=files_for(route), headers=OURS, follow_redirects=False
        )
        assert response.status_code in (200, 303), route
        if route == "/account/mix/shows":
            assert response.headers["location"] == "/account/mix?done=shows"
        if route == "/account/topics":
            assert topics_of(conn, env.me) == ["world"]
        if route == "/account/rules/toggle":
            assert active(env, env.me) is False
        if route == "/listen/{name}/rate":
            assert ratings(conn, seg[0]) == [1]
    assert (
        conn.execute(
            text("SELECT count(*) FROM listeners WHERE id = :l"), {"l": env.me}
        ).scalar_one()
        == 0
    )


@pytest.mark.anyio
@pytest.mark.parametrize("headers", REFUSED, ids=lambda h: " ".join(h.values()) or "empty")
async def test_every_other_null_or_foreign_post_is_403_and_changes_nothing(
    env: Env, conn: Connection, new_source: NewSource, headers: dict[str, str]
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    pid = gossip_rule(env, env.me)
    before = state(conn, env.me)

    for route, (url, data) in posts(eid, seg, pid).items():
        response = env.client.post(
            url, data=data, files=files_for(route), headers=headers, follow_redirects=False
        )
        assert response.status_code == 403, route

    assert state(conn, env.me) == before
    assert env.llm.requests == []


@pytest.mark.parametrize(
    "headers",
    [{}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": GOOD}],
    ids=["none", "bare", "ours"],
)
def test_no_origin_or_our_own_is_accepted_as_before(env: Env, headers: dict[str, str]) -> None:
    response = env.client.post(
        "/account/topics", data={"topics": ["world"]}, headers=headers, follow_redirects=False
    )

    assert response.status_code == 303
    assert topics_of(env.conn, env.me) == ["world"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "headers", [{"Origin": "null"}, {"Origin": FOREIGN}], ids=["null", "other"]
)
async def test_a_token_post_is_still_not_held_to_the_check(
    env: Env, conn: Connection, new_source: NewSource, headers: dict[str, str]
) -> None:
    eid, seg = await rated_episode(env, conn, new_source, listeners.PRIMARY)
    env.client.cookies.clear()

    response = env.client.post(
        f"/listen/{eid}/rate",
        params={"t": TOKEN},
        data={"segment_id": seg[0], "rating": -1},
        headers=headers,
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert ratings(conn, seg[0]) == [-1]
    assert preferences.submissions(conn, listener_id=env.me) == []


@pytest.mark.anyio
@pytest.mark.parametrize("route", ["/feedback/rate", "/listen/{name}/rate"])
@pytest.mark.parametrize("value", [1, -1])
async def test_each_rating_route_saves_by_itself_with_a_null_origin(
    env: Env, conn: Connection, new_source: NewSource, route: str, value: int
) -> None:
    """The walk over every route rates one story twice, so it cannot tell which route saved."""
    eid, seg = await rated_episode(env, conn, new_source, env.me)
    url = f"/feedback/rate?e={eid}" if route == "/feedback/rate" else f"/listen/{eid}/rate"

    response = env.client.post(
        url,
        data={"segment_id": seg[1], "rating": value},
        headers=OURS,
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert ratings(conn, seg[1]) == [value] and ratings(conn, seg[0]) == []
