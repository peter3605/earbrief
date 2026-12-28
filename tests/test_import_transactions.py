"""EAR-B57: a podcast import holds no transaction during the model call (decision 0037).

Covers, with real committed connections through the real route: two files imported at once keep
both files' shows, typed interests first, and the merged vector follows the spec's formula; the
same file twice adds each show once; no transaction or lock is held while the model runs and the
rate-limit event is already committed; an account deleted during the call stores nothing and gets
the 404 notice. The rows these commit are deleted afterwards.

On the shared rolled-back connection, with the other import written in from inside the model call:
the 300 cap after the merge, a profile with no stored vector, a merge that leaves nothing to add,
everything an import must not touch, a failed call, and a log that holds counts only.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import math
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, nullcontext
from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from earbrief import account, accounts, listeners, listens, onboarding
from earbrief import profile as profiles
from earbrief.llm import Embeddings, FakeLLMClient, fake_embedding
from earbrief.mailer import FakeMailer
from earbrief.web.app import SESSION_COOKIE, create_app
from test_account_pages import Env
from test_accounts import SALT, make_config
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_your_mix import env as env
from test_your_mix import give_history, snapshot, stored

TYPED = ["rockets", "deep sea"]
SHOWS_A = ["Alpha Hour", "Amber Weekly"]
SHOWS_B = ["Bravo Hour", "Birch Weekly"]


def export(*names: str) -> bytes:
    body = "".join(f'<outline type="rss" text="{html.escape(n)}"/>' for n in names)
    return f'<opml version="2.0"><body>{body}</body></opml>'.encode()


class Hooked(FakeLLMClient):
    """A fake embedder that runs ``during`` while the call is in flight."""

    def __init__(self, during: Callable[[], None]) -> None:
        super().__init__()
        self.during = during

    async def embed(self, texts: Sequence[str], *, model: str) -> Embeddings:
        result = await super().embed(texts, model=model)
        await anyio.to_thread.run_sync(self.during)
        return result


class Listener:
    """A committed, started listener with a signed-in user and typed interests."""

    def __init__(self, engine: Engine, name: str) -> None:
        self.engine = engine
        now = dt.datetime.now(dt.UTC)
        with engine.begin() as conn:
            self.id = listeners.create(conn, name).id
            conn.execute(
                text("UPDATE listeners SET started_at = now() WHERE id = :l"), {"l": self.id}
            )
            self.user = accounts.add_user(
                conn, f"{name}@example.test", status="active", listener_id=self.id, now=now
            )
            self.session = accounts.create_session(conn, self.user, now=now)
            seed = profiles.Seed(list(TYPED), mean(TYPED), {})
            profiles.save_seed(conn, seed, listener_id=self.id)
        self.key = listens.keyed_hash(SALT, str(self.user)) or ""

    def profile(self) -> profiles.Profile | None:
        with self.engine.connect() as conn:
            return profiles.load(conn, listener_id=self.id)

    def remove(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM rate_events WHERE key_hash = :k"), {"k": self.key})
            conn.execute(text("DELETE FROM sessions WHERE user_id = :u"), {"u": self.user})
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": self.user})
            conn.execute(text("DELETE FROM profile WHERE listener_id = :l"), {"l": self.id})
            conn.execute(text("DELETE FROM listeners WHERE id = :l"), {"l": self.id})


def mean(statements: Sequence[str]) -> list[float]:
    return profiles.seed_vector([fake_embedding(s) for s in statements])


def merged(stored: Sequence[str], embedded: Sequence[str], added: Sequence[str]) -> list[float]:
    """The spec's estimate: ``normalize(n * r * s + sum(v))``; ``stored`` had the exact mean."""
    vectors = [fake_embedding(x) for x in embedded]
    plain = [sum(column) / len(vectors) for column in zip(*vectors, strict=True)]
    r = math.sqrt(sum(x * x for x in plain))
    v = [fake_embedding(x) for x in added]
    return profiles.normalize(
        [
            len(stored) * r * s + sum(column)
            for s, column in zip(mean(stored), zip(*v, strict=True), strict=True)
        ]
    )


def close(a: Sequence[float], b: Sequence[float]) -> bool:
    return all(abs(x - y) < 1e-5 for x, y in zip(a, b, strict=True))


@pytest.fixture
def listener(engine: Engine) -> Iterator[Listener]:
    made = Listener(engine, "import-gaps")
    try:
        yield made
    finally:
        made.remove()


@contextmanager
def site(
    engine: Engine, listener: Listener, tmp_path: Path, during: Callable[[], None]
) -> Iterator[tuple[Callable[[bytes], object], Hooked]]:
    """The app over the real engine; ``upload(data)`` posts a file as the listener."""
    llm = Hooked(during)
    app = create_app(make_config(tmp_path, FakeMailer()), llm_client=llm, engine=engine)
    client = TestClient(app, base_url="https://testserver")
    client.cookies.set(SESSION_COOKIE, listener.session)

    def upload(data: bytes) -> object:
        files = {"subscriptions": ("shows.opml", data, "text/xml")}
        return client.post("/account/mix/shows", files=files, follow_redirects=False)

    yield upload, llm


def together(upload: Callable[[bytes], object], files: Sequence[bytes]) -> list:
    results: list = [None] * len(files)

    def one(n: int) -> None:
        results[n] = upload(files[n])

    threads = [threading.Thread(target=one, args=(n,)) for n in range(len(files))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    return results


def test_two_files_at_once_both_keep_their_shows(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    barrier = threading.Barrier(2, timeout=10)  # both model calls are in flight at once
    with site(engine, listener, tmp_path, lambda: barrier.wait() and None) as (upload, llm):
        replies = together(upload, [export(*SHOWS_A), export(*SHOWS_B)])
    assert [r.headers["location"] for r in replies] == ["/account/mix?done=shows"] * 2
    assert sorted(llm.embed_requests) == [TYPED + SHOWS_A, TYPED + SHOWS_B]
    profile = listener.profile()
    assert profile is not None
    assert profile.interests[: len(TYPED)] == TYPED
    rest = profile.interests[len(TYPED) :]
    assert rest in (SHOWS_A + SHOWS_B, SHOWS_B + SHOWS_A)
    first, second = rest[:2], rest[2:]
    expected = merged(TYPED + first, TYPED + second, second)
    assert profile.seed_embedding is not None and close(profile.seed_embedding, expected)
    assert profile.embedding is not None and close(profile.embedding, expected)


def test_the_same_file_twice_at_once_adds_each_show_once(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    barrier = threading.Barrier(2, timeout=10)
    with site(engine, listener, tmp_path, lambda: barrier.wait() and None) as (upload, llm):
        replies = together(upload, [export(*SHOWS_A)] * 2)
    assert sorted(r.headers["location"] for r in replies) == [
        "/account/mix?done=shows",
        "/account/mix?done=shows-known",
    ]
    assert len(llm.embed_requests) == 2
    profile = listener.profile()
    assert profile is not None and profile.interests == TYPED + SHOWS_A
    assert profile.seed_embedding is not None
    assert close(profile.seed_embedding, mean(TYPED + SHOWS_A))


def test_no_transaction_or_lock_is_held_during_the_model_call(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}

    def look() -> None:
        with engine.begin() as other:
            seen["open"] = other.execute(
                text("""
                    SELECT count(*) FROM pg_stat_activity
                    WHERE datname = current_database() AND pid <> pg_backend_pid()
                      AND xact_start IS NOT NULL
                      AND backend_type = 'client backend'
                """)
            ).scalar_one()
            seen["events"] = other.execute(
                text("SELECT count(*) FROM rate_events WHERE key_hash = :k"), {"k": listener.key}
            ).scalar_one()
            other.execute(text("SET LOCAL lock_timeout = '2s'"))
            other.execute(
                text("SELECT 1 FROM listeners WHERE id = :l FOR UPDATE"), {"l": listener.id}
            )

    with site(engine, listener, tmp_path, look) as (upload, _llm):
        reply = upload(export(*SHOWS_A))
    assert reply.headers["location"] == "/account/mix?done=shows"
    assert seen == {"open": 0, "events": 1}


def test_an_account_deleted_during_the_call_stores_nothing(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    def delete() -> None:
        with engine.begin() as other:
            other.execute(text("SET LOCAL lock_timeout = '2s'"))
            account.delete_account(other, listener.user, now=dt.datetime.now(dt.UTC))

    with site(engine, listener, tmp_path, delete) as (upload, llm):
        reply = upload(export(*SHOWS_A))
    assert len(llm.embed_requests) == 1
    assert reply.status_code == 404 and "Not found." in reply.text
    assert listener.profile() is None
    with engine.connect() as conn:
        gone = text("SELECT count(*) FROM listeners WHERE id = :l")
        assert conn.execute(gone, {"l": listener.id}).scalar_one() == 0


# ── Another import got in first (shared connection) ────────────────────────


def other_import(conn: Connection, listener: int, *added: str) -> list[str]:
    """What another file's import commits: the stored list plus ``added``, and its exact mean."""
    current = profiles.load(conn, listener_id=listener)
    assert current is not None
    interests = [*current.interests, *added]
    seed = profiles.Seed(interests, mean(interests), {})
    profiles.save_seed(conn, seed, listener_id=listener, keep_seeded_at=True)
    return interests


def import_during(env: Env, during: Callable[[], object], *names: str) -> tuple[int, Hooked]:
    llm = Hooked(lambda: None)

    async def embed(texts: Sequence[str], *, model: str) -> Embeddings:
        result = await FakeLLMClient.embed(llm, texts, model=model)
        during()
        return result

    llm.embed = embed  # type: ignore[method-assign]
    added = onboarding.import_shows(
        lambda: nullcontext(env.conn), env.me, export(*names), llm=llm, embed_model="test-embed"
    )
    return added, llm


def profile_of(env: Env) -> profiles.Profile:
    current = profiles.load(env.conn, listener_id=env.me)
    assert current is not None
    return current


def test_the_cap_holds_after_the_merge(env: Env) -> None:
    old = [f"interest {n}" for n in range(onboarding.MAX_INTERESTS - 3)]
    profiles.save_seed(env.conn, profiles.Seed(old, mean(old), {}), listener_id=env.me)
    added, llm = import_during(
        env, lambda: other_import(env.conn, env.me, "Theirs"), "One", "Two", "Three", "Four"
    )
    assert added == 2 and len(llm.embed_requests) == 1
    after = profile_of(env)
    assert after.interests == [*old, "Theirs", "One", "Two"]
    expected = merged([*old, "Theirs"], [*old, "One", "Two", "Three"], ["One", "Two"])
    assert after.seed_embedding is not None and close(after.seed_embedding, expected)


def test_with_no_stored_vector_the_merge_is_the_mean_of_what_this_call_embedded(env: Env) -> None:
    def clear() -> None:
        env.conn.execute(
            text("UPDATE profile SET interests = :i, seed_embedding = NULL WHERE listener_id = :l"),
            {"i": ["unembedded", "alpha hour"], "l": env.me},
        )

    added, _ = import_during(env, clear, "Alpha Hour", "Amber Weekly")
    assert added == 1
    after = profile_of(env)
    assert after.interests == ["unembedded", "alpha hour", "Amber Weekly"]
    assert after.seed_embedding is not None
    assert close(after.seed_embedding, mean(["Alpha Hour", "Amber Weekly"]))


def test_a_merge_with_nothing_left_to_add_writes_nothing(env: Env) -> None:
    written: list[object] = []

    def first() -> None:
        other_import(env.conn, env.me, "alpha hour")
        env.conn.execute(
            text("UPDATE profile SET updated_at = '2000-01-01' WHERE listener_id = :l"),
            {"l": env.me},
        )
        written.extend(stored(env.conn, env.me))

    added, _ = import_during(env, first, "Alpha Hour")
    assert added == 0 and stored(env.conn, env.me) == written
    at = text("SELECT updated_at < '2001-01-01' FROM profile WHERE listener_id = :l")
    assert env.conn.execute(at, {"l": env.me}).scalar_one()


def test_a_merge_leaves_everything_else_and_logs_counts_only(env: Env, caplog) -> None:
    give_history(env, env.me)
    before, theirs = snapshot(env.conn, env.me), stored(env.conn, env.them)
    with caplog.at_level(logging.DEBUG):
        added, llm = import_during(
            env, lambda: other_import(env.conn, env.me, "Theirs"), "Zanzibar Hour"
        )
    assert added == 1 and len(llm.embed_requests) == 1 and llm.requests == []
    assert profile_of(env).interests == ["rockets", "Theirs", "Zanzibar Hour"]
    assert snapshot(env.conn, env.me) == before
    assert stored(env.conn, env.them) == theirs
    assert "import: added 1 of 1 shows" in caplog.text and "Zanzibar" not in caplog.text


def test_a_call_that_fails_after_another_import_keeps_only_that_one(env: Env) -> None:
    def fail() -> None:
        other_import(env.conn, env.me, "Theirs")
        raise RuntimeError("down")

    with pytest.raises(onboarding.OnboardingError) as error:
        import_during(env, fail, "Mine")
    assert error.value.args[0] == "unavailable"
    assert profile_of(env).interests == ["Theirs"]


def test_a_show_the_list_lost_during_the_call_is_added_back(env: Env) -> None:
    old = ["rockets", "Alpha Hour"]
    profiles.save_seed(env.conn, profiles.Seed(old, mean(old), {}), listener_id=env.me)

    def replace() -> None:
        seed = profiles.Seed(["other"], mean(["other"]), {})
        profiles.save_seed(env.conn, seed, listener_id=env.me)

    added, _ = import_during(env, replace, "Alpha Hour", "Amber Weekly")
    assert added == 2
    after = profile_of(env)
    assert after.interests == ["other", "Alpha Hour", "Amber Weekly"]
    expected = merged(["other"], [*old, "Amber Weekly"], ["Alpha Hour", "Amber Weekly"])
    assert after.seed_embedding is not None and close(after.seed_embedding, expected)
