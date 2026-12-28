"""EAR-B57, the tester's probes of the podcast import (docs/specs/your-mix.md, decision 0037).

Covers, with real committed connections through the real route: three files at once and the exact
mean the next import restores; the exact mean with no conflict; a learned vector another
connection saves during the model call; a renewed session's cookie and row; a failed call; an
account deleted during a call that fails; a listener un-started during the call; two listeners
importing at once (EI-4); and a merge that waits for another import's open transaction.

On the shared rolled-back connection: ratings and bandit arms, which the import tests' snapshot
does not hold, with a conflict and without; and a UTF-16 DOCTYPE through Your mix and /setup.

Without a database: every way expat can read a DOCTYPE is one the byte search finds, over every
codec Python knows, and exports without one import in each encoding the parser reads.
"""

from __future__ import annotations

import codecs
import datetime as dt
import encodings.aliases
import threading
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, text

from earbrief import account, onboarding, opml
from earbrief import profile as profiles
from earbrief.mailer import FakeMailer
from earbrief.web.app import SESSION_COOKIE, create_app
from test_account_pages import Env
from test_accounts import clock as clock
from test_accounts import mail as mail
from test_accounts import make_config
from test_cold_start import REPLY, SetupLLM, client_for
from test_cold_start import make_config as make_setup_config
from test_import_transactions import (
    SHOWS_A,
    SHOWS_B,
    TYPED,
    Hooked,
    Listener,
    close,
    export,
    import_during,
    mean,
    other_import,
    site,
    together,
)
from test_opml import FIXTURE, SHOWS, doctype_doc
from test_opml import upload as setup_upload
from test_topic_mix import rate
from test_topic_mix import stories as stories
from test_your_mix import alert, give_history, snapshot, stored, upload
from test_your_mix import env as env

LEARNED = [0.0, 1.0] + [0.0] * (profiles.EMBEDDING_DIMS - 2)
UTF16_DOCTYPE = codecs.BOM_UTF16_LE + doctype_doc("UTF-16", True).encode("utf-16-le")


@pytest.fixture
def listener(engine: Engine) -> Iterator[Listener]:
    made = Listener(engine, "import-probe")
    try:
        yield made
    finally:
        made.remove()


def scalar(engine: Engine, query: str, **params: object) -> object:
    with engine.connect() as conn:
        return conn.execute(text(query), params).scalar_one()


def events(listener: Listener) -> object:
    query = "SELECT count(*) FROM rate_events WHERE key_hash = :k"
    return scalar(listener.engine, query, k=listener.key)


# ── Real connections ───────────────────────────────────────────────────────


def test_three_files_at_once_are_all_kept_and_the_next_import_is_exact(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    barrier = threading.Barrier(3, timeout=10)
    third = ["Cedar Hour"]
    with site(engine, listener, tmp_path, lambda: barrier.wait() and None) as (send, llm):
        replies = together(send, [export(*SHOWS_A), export(*SHOWS_B), export(*third)])
    assert [r.headers["location"] for r in replies] == ["/account/mix?done=shows"] * 3
    assert len(llm.embed_requests) == 3
    profile = listener.profile()
    assert profile is not None and profile.interests[: len(TYPED)] == TYPED
    assert sorted(profile.interests[len(TYPED) :]) == sorted(SHOWS_A + SHOWS_B + third)
    before = profile.interests
    with site(engine, listener, tmp_path, lambda: None) as (send, _llm):
        assert send(export("Delta Hour")).headers["location"].endswith("done=shows")
    after = listener.profile()
    assert after is not None and after.interests == [*before, "Delta Hour"]
    assert after.seed_embedding is not None and close(after.seed_embedding, mean(after.interests))


def test_a_learned_vector_saved_during_the_call_survives(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    """No interests changed, so step 2's seed is saved, but the learned vector is the new one."""

    def learn() -> None:
        with engine.begin() as other:
            other.execute(text("SET LOCAL lock_timeout = '2s'"))
            assert onboarding.lock_listener(other, listener.id)
            other.execute(
                text("UPDATE profile SET learned_embedding = CAST(:v AS vector)"
                     " WHERE listener_id = :l"),
                {"v": str(LEARNED), "l": listener.id},
            )  # fmt: skip

    seeded = scalar(engine, "SELECT seeded_at FROM profile WHERE listener_id = :l", l=listener.id)
    with site(engine, listener, tmp_path, learn) as (send, _llm):
        assert send(export(*SHOWS_A)).headers["location"].endswith("done=shows")
    profile = listener.profile()
    assert profile is not None and profile.interests == TYPED + SHOWS_A
    assert profile.learned_embedding == LEARNED and profile.seeded_at == seeded
    exact = mean(TYPED + SHOWS_A)
    assert profile.seed_embedding is not None and close(profile.seed_embedding, exact)
    blended = profiles.blend(profile.seed_embedding, LEARNED, 0)
    assert blended is not None and profile.embedding is not None
    assert close(profile.embedding, blended)


@pytest.mark.parametrize("data", [export(*SHOWS_A), b"nope"], ids=["saved", "refused"])
def test_a_renewed_session_is_committed_and_its_cookie_sent(
    engine: Engine, listener: Listener, tmp_path: Path, data: bytes
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE sessions SET last_seen_at = now() - interval '2 hours' WHERE user_id = :u"
            ),
            {"u": listener.user},
        )
    with site(engine, listener, tmp_path, lambda: None) as (send, _llm):
        reply = send(data)
    assert reply.status_code == (400 if data == b"nope" else 303)
    assert f"{SESSION_COOKIE}={listener.session}" in reply.headers["set-cookie"]
    fresh = "SELECT last_seen_at > now() - interval '5 minutes' FROM sessions WHERE user_id = :u"
    assert scalar(engine, fresh, u=listener.user) is True


def test_a_failed_call_keeps_the_try_and_stores_nothing(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    before = listener.profile()

    def fail() -> None:
        raise RuntimeError("down")

    with site(engine, listener, tmp_path, fail) as (send, llm):
        reply = send(export(*SHOWS_A))
    assert reply.status_code == 503 and "Nothing was saved." in alert(reply.text)
    assert len(llm.embed_requests) == 1 and events(listener) == 1
    assert listener.profile() == before


def test_an_account_deleted_during_a_call_that_fails_is_a_404(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    def delete_then_fail() -> None:
        with engine.begin() as other:
            other.execute(text("SET LOCAL lock_timeout = '2s'"))
            account.delete_account(other, listener.user, now=dt.datetime.now(dt.UTC))
        raise RuntimeError("down")

    with site(engine, listener, tmp_path, delete_then_fail) as (send, _llm):
        reply = send(export(*SHOWS_A))
    assert reply.status_code == 404 and "Not found." in reply.text
    assert listener.profile() is None


def test_a_listener_no_longer_started_is_gone(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    before = listener.profile()

    def stop() -> None:
        with engine.begin() as other:
            other.execute(
                text("UPDATE listeners SET started_at = NULL WHERE id = :l"), {"l": listener.id}
            )

    with site(engine, listener, tmp_path, stop) as (send, _llm):
        assert send(export(*SHOWS_A)).status_code == 404
    assert listener.profile() == before


def test_the_merge_waits_for_another_import_that_is_still_saving(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    """Deterministic: without the lock the merge reads the old list and overwrites the other's."""
    other = engine.connect()
    timers: list[threading.Timer] = []

    def saving() -> None:
        assert onboarding.lock_listener(other, listener.id)
        other_import(other, listener.id, "Theirs")
        timers.append(threading.Timer(0.5, other.commit))
        timers[0].start()

    try:
        with site(engine, listener, tmp_path, saving) as (send, _llm):
            assert send(export("Mine")).headers["location"].endswith("done=shows")
        timers[0].join()
    finally:
        other.close()
    profile = listener.profile()
    assert profile is not None and profile.interests == [*TYPED, "Theirs", "Mine"]


def test_two_listeners_at_once_each_change_only_their_own(
    engine: Engine, listener: Listener, tmp_path: Path
) -> None:
    other = Listener(engine, "import-probe-two")
    try:
        barrier = threading.Barrier(2, timeout=10)
        llm = Hooked(lambda: barrier.wait() and None)
        app = create_app(make_config(tmp_path, FakeMailer()), llm_client=llm, engine=engine)
        replies: dict[int, object] = {}

        def send(who: Listener, data: bytes) -> None:
            client = TestClient(app, base_url="https://testserver")
            client.cookies.set(SESSION_COOKIE, who.session)
            files = {"subscriptions": ("s.opml", data, "text/xml")}
            replies[who.id] = client.post(
                "/account/mix/shows", files=files, follow_redirects=False
            ).status_code

        threads = [
            threading.Thread(target=send, args=(listener, export(*SHOWS_A))),
            threading.Thread(target=send, args=(other, export(*SHOWS_B))),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
            assert not thread.is_alive()
        assert replies == {listener.id: 303, other.id: 303}
        mine, theirs = listener.profile(), other.profile()
        assert mine is not None and mine.interests == TYPED + SHOWS_A
        assert theirs is not None and theirs.interests == TYPED + SHOWS_B
    finally:
        other.remove()


# ── Shared connection ──────────────────────────────────────────────────────


def ratings_and_arms(conn: Connection, listener: int) -> list[object]:
    ratings = text("""
        SELECT g.segment_id, g.rating, g.updated_at FROM segment_ratings g
        JOIN segments s ON s.id = g.segment_id JOIN episodes e ON e.id = s.episode_id
        WHERE e.listener_id = :l ORDER BY 1
    """)
    arms = text("SELECT * FROM bandit_arms WHERE listener_id = :l ORDER BY topic")
    return [conn.execute(q, {"l": listener}).all() for q in (ratings, arms)]


@pytest.mark.parametrize("conflict", [False, True])
def test_ratings_and_arms_are_untouched(env: Env, stories: dict[str, int], conflict: bool) -> None:
    give_history(env, env.me)
    rate(env.conn, env.me, 3)
    prior = profiles.Prior("stated", 3.0, 1.0)
    profiles.save_priors(env.conn, {"rockets": prior}, listener_id=env.me)
    before = snapshot(env.conn, env.me), ratings_and_arms(env.conn, env.me)
    assert all(before[1])  # there is something to change

    def during() -> None:
        if conflict:
            other_import(env.conn, env.me, "Theirs")

    added, llm = import_during(env, during, "Mine")
    assert added == 1 and len(llm.embed_requests) == 1
    assert stored(env.conn, env.me)[0][0] == ["rockets", *(["Theirs"] if conflict else []), "Mine"]
    assert (snapshot(env.conn, env.me), ratings_and_arms(env.conn, env.me)) == before


def test_a_utf_16_doctype_is_refused_on_your_mix(env: Env) -> None:
    before = stored(env.conn, env.me)
    reply = upload(env, UTF16_DOCTYPE)
    assert reply.status_code == 400 and "isn\u2019t a podcast list" in alert(reply.text)
    assert stored(env.conn, env.me) == before


def test_a_utf_16_doctype_is_refused_on_setup(conn: Connection, tmp_path: Path) -> None:
    llm = SetupLLM(REPLY)
    with client_for(conn, make_setup_config(tmp_path), llm) as client:
        assert "m=seeded" not in setup_upload(client, UTF16_DOCTYPE)
    assert llm.embed_requests == []


def test_a_doctype_after_other_markup_or_before_a_bad_root_keeps_its_message() -> None:
    for data in (
        b"<!-- a comment --><!DOCTYPE opml><opml><body/></opml>",
        b"<?pi x?>\n<!DOCTYPE html><html/>",
    ):
        with pytest.raises(opml.OPMLError) as error:
            opml.parse(data)
        assert str(error.value) == "a DOCTYPE is not allowed"


class Doctypes:
    """A parser target that only records the DOCTYPEs expat reports, and refuses nothing."""

    def __init__(self) -> None:
        self.names: list[str] = []

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        self.names.append(name)


def has_doctype(data: bytes) -> bool:
    """Whether expat, with no guard, reads a DOCTYPE in the file (well-formed or not)."""
    target = Doctypes()
    parser = ET.XMLParser(target=target)
    try:
        parser.feed(data)
        parser.close()
    except (ET.ParseError, LookupError, ValueError):
        pass
    return bool(target.names)


def declared(codec: str, rest: bytes) -> bytes:
    return f'<?xml version="1.0" encoding="{codec}"?>'.encode() + rest


TOKEN = b"<!DOCTYPE"
AFTER = b" opml><opml><body/></opml>"
#: Every codec name Python knows, and the ones it has no alias for.
CODECS = sorted({*encodings.aliases.aliases.values(), "cp874", "koi8_t", "koi8_u", "utf_8_sig"})
#: Those in which expat reads a plain ASCII DOCTYPE when the file declares them.
READABLE = [c for c in CODECS if has_doctype(declared(c, TOKEN + AFTER))]


def test_no_single_byte_codec_spells_a_doctype_the_search_misses() -> None:
    assert len(READABLE) > 40 and {"cp1252", "latin_1", "utf_8"} <= set(READABLE)
    missed = [
        (codec, at, byte)
        for codec in READABLE
        for at in range(len(TOKEN))
        for byte in range(256)
        if byte != TOKEN[at]
        and has_doctype(
            data := declared(codec, TOKEN[:at] + bytes([byte]) + TOKEN[at + 1 :] + AFTER)
        )
        and not opml._DOCTYPE.search(data)
    ]
    assert missed == []


@pytest.mark.parametrize("bom", [True, False], ids=["bom", "no-bom"])
@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be"])
def test_no_utf_16_bytes_spell_a_doctype_the_search_misses(codec: str, bom: bool) -> None:
    mark = "\ufeff" if bom else ""
    start = f'{mark}<?xml version="1.0" encoding="UTF-16"?>'.encode(codec)
    token, after = TOKEN.decode().encode(codec), AFTER.decode().encode(codec)
    assert has_doctype(start + token + after)
    for at in range(len(token)):
        for byte in range(256):
            data = start + token[:at] + bytes([byte]) + token[at + 1 :] + after
            assert opml._DOCTYPE.search(data) or not has_doctype(data), (at, byte)


@pytest.mark.parametrize("name", CODECS)
def test_a_doctype_written_in_any_codec_is_found_or_unreadable(name: str) -> None:
    """The whole file in the codec, whatever it declares, and only the part after that."""
    for label in (name, "UTF-8", "UTF-16"):
        doc = doctype_doc(label, True)
        head, rest = doc.split("?>", 1)
        try:
            files = [doc.encode(name), f"{head}?>".encode() + rest.encode(name), rest.encode(name)]
        except (UnicodeError, LookupError):
            continue  # a codec for bytes, not text, or not on this platform
        for data in files:
            assert opml._DOCTYPE.search(data) or not has_doctype(data), label
            with pytest.raises(opml.OPMLError):
                opml.parse(data)


def test_overlong_utf_8_does_not_spell_a_doctype() -> None:
    for at, char in enumerate(TOKEN):
        overlong = bytes([0xC0 | char >> 6, 0x80 | char & 0x3F])
        data = TOKEN[:at] + overlong + TOKEN[at + 1 :] + AFTER
        assert not has_doctype(data)
        with pytest.raises(opml.OPMLError):
            opml.parse(data)


#: Those expat reads past ASCII too: it knows no multi-byte codec but UTF-8 and UTF-16, and UTF-8
#: only by that spelling.
SINGLE_BYTE = [c for c in READABLE if not c.startswith(("utf_8", "iso2022", "hz"))]


@pytest.mark.parametrize("codec", ["UTF-8", *SINGLE_BYTE])
def test_an_export_without_a_doctype_imports_in_every_readable_encoding(codec: str) -> None:
    accented = "".join(c for c in "\u00e9\u00fc\u0416\u03a9" if c.encode(codec, "ignore"))
    body = (
        "<!-- exported --><opml version='2.0'><head/><body><outline text='Folder'>"
        f"<outline text='Show {accented}' xmlUrl='u' description='On &lt;!DOCTYPE&gt; tags'/>"
        "<outline text='The DOCTYPE Hour' xmlUrl='v'/></outline></body></opml>"
    )
    first, second = opml.parse(declared(codec, body.encode(codec)))
    assert first.title == f"Show {accented}".strip()
    assert second.title == "The DOCTYPE Hour"


@pytest.mark.parametrize("codec", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"])
def test_the_fixture_export_is_the_same_in_every_unicode_form(codec: str) -> None:
    doc = FIXTURE.read_text(encoding="utf-8")
    if codec.startswith("utf-16"):
        doc = doc.replace("UTF-8", "UTF-16").replace("utf-8", "utf-16")
    assert opml.parse(doc.encode(codec)) == SHOWS
