"""Importing podcast subscriptions from OPML into the cold-start seed (design 9.0, point 4)."""

from __future__ import annotations

import codecs
import re
from pathlib import Path

import pytest
from sqlalchemy import Connection

from earbrief import opml, preferences
from earbrief import profile as profiles
from earbrief.llm import OfflineLLMClient, fake_embedding
from earbrief.opml import OPMLError, Show
from earbrief.profile import seed_vector
from test_cold_start import (
    INTERESTS_MD,
    REPLY,
    STATEMENTS,
    SetupLLM,
    client_for,
    close,
    make_config,
    stored_setups,
)
from test_preferences import ADMIN

FIXTURE = Path(__file__).parent / "fixtures" / "subscriptions.opml"

SHOWS = [
    Show(
        "The Daily",
        "This is what the news should sound like. The biggest stories of our time, "
        "told by the best journalists in the world.",
    ),
    Show("Today, Explained", "Vox's daily explainer podcast & more."),
    Show("Tifo Football Podcast"),
    Show("Effectively Wild", "A FanGraphs baseball podcast."),
]
SHOW_STATEMENTS = [s.statement for s in SHOWS]


def opml_doc(outlines: str) -> bytes:
    return f'<?xml version="1.0"?><opml version="2.0"><body>{outlines}</body></opml>'.encode()


# ── Parsing ────────────────────────────────────────────────────────────────


def test_the_fixture_export_yields_each_show_once_with_its_description() -> None:
    assert opml.parse(FIXTURE.read_bytes()) == SHOWS


def test_a_statement_is_the_title_and_the_description_when_there_is_one() -> None:
    assert SHOW_STATEMENTS[2] == "Tifo Football Podcast"
    assert SHOW_STATEMENTS[3] == "Effectively Wild: A FanGraphs baseball podcast."


def test_a_title_attribute_wins_over_text_and_a_feedless_leaf_still_counts() -> None:
    doc = opml_doc('<outline text="short" title="Long Name"/><outline text="Folder"><x/></outline>')
    assert opml.parse(doc) == [Show("Long Name")]


def test_long_descriptions_are_cut_at_a_word() -> None:
    doc = opml_doc(f'<outline text="Show" xmlUrl="u" description="{"word " * 200}"/>')
    (show,) = opml.parse(doc)
    assert len(show.description) <= opml.MAX_DESCRIPTION + 1
    assert show.description.endswith("word…")


def test_an_export_is_capped_at_max_shows() -> None:
    doc = opml_doc("".join(f'<outline text="Show {i}" xmlUrl="u{i}"/>' for i in range(150)))
    shows = opml.parse(doc)
    assert len(shows) == opml.MAX_SHOWS and shows[0].title == "Show 0"


@pytest.mark.parametrize(
    "data",
    [
        b"not xml at all",
        b'<?xml version="1.0"?><rss><channel/></rss>',
        b'<?xml version="1.0"?><opml version="2.0"><head/></opml>',
        b'<?xml version="1.0"?><!DOCTYPE opml [<!ENTITY a "aaaa">]>'
        b'<opml><body><outline text="&a;"/></body></opml>',
        b" " * (opml.MAX_OPML_BYTES + 1),
    ],
    ids=["not-xml", "rss", "no-body", "doctype", "too-large"],
)
def test_anything_but_plain_opml_is_refused(data: bytes) -> None:
    with pytest.raises(OPMLError):
        opml.parse(data)


@pytest.mark.parametrize("encoding", ["no-such-encoding", "shift_jis", "gbk"])
def test_an_encoding_that_cannot_be_read_is_refused(encoding: str) -> None:
    data = f'<?xml version="1.0" encoding="{encoding}"?><opml><body/></opml>'.encode()
    with pytest.raises(OPMLError):
        opml.parse(data)


def doctype_doc(declared: str, subset: bool) -> str:
    inner = ' [<!ENTITY a "Injected">]' if subset else ' SYSTEM "opml.dtd"'
    title = "&a;" if subset else "Show"
    return (
        f'<?xml version="1.0" encoding="{declared}"?><!DOCTYPE opml{inner}>'
        f'<opml><body><outline text="{title}" xmlUrl="u"/></body></opml>'
    )


@pytest.mark.parametrize("subset", [True, False], ids=["internal-subset", "external-id"])
@pytest.mark.parametrize(
    ("declared", "codec", "bom"),
    [
        ("UTF-8", "utf-8", b""),
        ("UTF-8", "utf-8", codecs.BOM_UTF8),
        ("UTF-16", "utf-16-le", codecs.BOM_UTF16_LE),
        ("UTF-16", "utf-16-be", codecs.BOM_UTF16_BE),
        ("ISO-8859-1", "latin-1", b""),
    ],
    ids=["utf-8", "utf-8-bom", "utf-16-le", "utf-16-be", "latin-1"],
)
def test_a_doctype_is_refused_in_every_encoding(
    declared: str, codec: str, bom: bytes, subset: bool
) -> None:
    with pytest.raises(OPMLError) as error:
        opml.parse(bom + doctype_doc(declared, subset).encode(codec))
    assert str(error.value) == "a DOCTYPE is not allowed"


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be", "utf-32", "cp1252", "cp037", "utf-7"])
def test_a_doctype_in_any_other_encoding_is_refused_too(codec: str) -> None:
    with pytest.raises(OPMLError):
        opml.parse(doctype_doc(codec, True).encode(codec))


@pytest.mark.parametrize("padding", [0, 600_000], ids=["plain", "long-comment"])
@pytest.mark.parametrize(
    ("declared", "codec", "bom"),
    [
        ("UTF-8", "utf-8", b""),
        ("UTF-16", "utf-16-le", codecs.BOM_UTF16_LE),
        ("UTF-16", "utf-16-be", codecs.BOM_UTF16_BE),
    ],
    ids=["utf-8", "utf-16-le", "utf-16-be"],
)
def test_the_parser_is_never_given_a_file_with_a_doctype(
    monkeypatch: pytest.MonkeyPatch, declared: str, codec: str, bom: bytes, padding: int
) -> None:
    given: list[bytes] = []
    monkeypatch.setattr(opml.ET, "fromstring", lambda data, parser=None: given.append(data))
    # Half as many characters in UTF-16, to stay under the upload limit.
    comment = "c" * (padding if codec == "utf-8" else padding // 2)
    doc = doctype_doc(declared, True).replace("<!DOCTYPE", f"<!--{comment}--><!doctype")
    with pytest.raises(OPMLError) as error:
        opml.parse(bom + doc.encode(codec))
    assert str(error.value) == "a DOCTYPE is not allowed"
    assert given == []


@pytest.mark.parametrize("codec", ["utf-8", "utf-16"])
def test_the_parser_refuses_a_doctype_the_search_misses(
    monkeypatch: pytest.MonkeyPatch, codec: str
) -> None:
    monkeypatch.setattr(opml, "_DOCTYPE", re.compile(rb"(?!)"))
    with pytest.raises(OPMLError) as error:
        opml.parse(doctype_doc(codec.upper(), True).encode(codec))
    assert str(error.value) == "a DOCTYPE is not allowed"


def test_a_utf_16_export_without_a_doctype_keeps_its_accented_names() -> None:
    doc = (
        '<?xml version="1.0" encoding="UTF-16"?><opml version="2.0"><body>'
        '<outline text="Émissions à Zürich" xmlUrl="u"/></body></opml>'
    )
    for bom, codec in ((codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")):
        assert opml.parse(bom + doc.encode(codec)) == [Show("Émissions à Zürich")]


# ── The upload on /setup ───────────────────────────────────────────────────


def upload(client, data: bytes | None, name: str = "subscriptions.opml") -> str:
    files = {"subscriptions": (name, data or b"", "text/x-opml")}
    response = client.post(
        "/setup",
        params={"t": ADMIN},
        data={"want": "- tactics\n- mlb", "dont_want": "- gossip"},
        files=files,
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return response.headers["location"]


@pytest.mark.anyio
async def test_uploading_opml_folds_each_show_into_the_seed_vector(
    conn: Connection, tmp_path: Path
) -> None:
    llm = SetupLLM(REPLY)
    with client_for(conn, make_config(tmp_path), llm) as client:
        location = upload(client, FIXTURE.read_bytes())
        page = client.get(location)

    assert "m=seeded" in location
    assert "Tifo Football Podcast" in page.text

    # One embeddings call: the typed statements, then each show, then the labels.
    (embedded,) = llm.embed_requests
    assert embedded[: len(STATEMENTS) + len(SHOWS)] == [*STATEMENTS, *SHOW_STATEMENTS]

    # The seed is the normalized mean of all of them: one vector, not two.
    profile = profiles.load(conn)
    assert profile is not None
    assert profile.interests == [*STATEMENTS, *SHOW_STATEMENTS]
    expected = seed_vector([fake_embedding(s) for s in [*STATEMENTS, *SHOW_STATEMENTS]])
    assert profile.seed_embedding is not None and close(profile.seed_embedding, expected, 1e-5)
    assert profile.embedding is not None and close(profile.embedding, expected, 1e-5)
    without_shows = seed_vector([fake_embedding(s) for s in STATEMENTS])
    assert not close(profile.seed_embedding, without_shows, 1e-3)

    # Shows shape the vector, not which arms were asked for.
    stated = {a["topic"] for a in profiles.arms(conn) if a["prior"] == "stated"}
    assert stated == {"premier_league", "mlb"}


@pytest.mark.anyio
async def test_shows_alone_seed_the_profile_when_the_answer_has_no_interests(
    conn: Connection, tmp_path: Path
) -> None:
    reply = {"rules": REPLY["rules"], "interests": [], "interest_topics": []}
    with client_for(conn, make_config(tmp_path), SetupLLM(reply)) as client:
        location = upload(client, FIXTURE.read_bytes())

    assert "m=seeded" in location
    profile = profiles.load(conn)
    assert profile is not None and profile.interests == SHOW_STATEMENTS


@pytest.mark.anyio
async def test_no_file_chosen_is_a_plain_setup(conn: Connection, tmp_path: Path) -> None:
    llm = SetupLLM(REPLY)
    with client_for(conn, make_config(tmp_path), llm) as client:
        location = upload(client, None, name="")

    assert "m=seeded" in location
    profile = profiles.load(conn)
    assert profile is not None and profile.interests == STATEMENTS


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"<rss/>", "bad-opml"),
        (b'<?xml version="1.0" encoding="gbk"?><opml><body/></opml>', "bad-opml"),
        (opml_doc('<outline text="Folder"><x/></outline>'), "no-shows"),
    ],
    ids=["not-opml", "unreadable-encoding", "no-shows"],
)
def test_a_bad_upload_saves_nothing_and_calls_no_model(
    conn: Connection, tmp_path: Path, data: bytes, message: str
) -> None:
    llm = SetupLLM(REPLY)
    with client_for(conn, make_config(tmp_path), llm) as client:
        location = upload(client, data)
        page = client.get(location)

    assert f"m={message}" in location
    assert "Nothing was saved" in page.text
    assert stored_setups(conn) == []
    assert profiles.load(conn) is None
    assert llm.requests == [] and llm.embed_requests == []


def test_the_setup_form_offers_the_upload(conn: Connection, tmp_path: Path) -> None:
    with client_for(conn, make_config(tmp_path), SetupLLM(REPLY)) as client:
        page = client.get("/setup", params={"t": ADMIN}).text

    assert 'enctype="multipart/form-data"' in page
    assert 'type="file"' in page and 'name="subscriptions"' in page


@pytest.mark.anyio
async def test_opml_import_works_end_to_end_offline(conn: Connection, tmp_path: Path) -> None:
    want, dont_want = profiles.default_answers(INTERESTS_MD)
    with client_for(conn, make_config(tmp_path), OfflineLLMClient(preferences.RESPONDERS)) as c:
        response = c.post(
            "/setup",
            params={"t": ADMIN},
            data={"want": want, "dont_want": dont_want},
            files={"subscriptions": ("subs.opml", FIXTURE.read_bytes(), "text/x-opml")},
            follow_redirects=False,
        )

    assert "m=seeded" in response.headers["location"]
    profile = profiles.load(conn)
    assert profile is not None and len(profile.interests) == 14 + len(SHOWS)
