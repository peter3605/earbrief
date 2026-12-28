"""EAR-B43: the home page, `/` (docs/specs/home-page.md).

Covers: the five blocks and their wording; the running order drawn from the shipped sample; the
markup the player script drives, and what shows without it; a sample with no section, an unknown
one, a bad field or an unreadable sections file; no sample and a placeholder; and the row heights.
The page's claims are in test_public_site_claims.py; its weight, header and Open Graph tags in
test_public_site.py; the waitlist form's posting in test_waitlist.py.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from earbrief import publish, sections
from earbrief.mailer import FakeMailer
from earbrief.web import create_app
from earbrief.web import sample as samples
from earbrief.web.app import WebConfig
from web_layout_support import ratio, token_blocks

# The shared stylesheet, then the home page's own, as `/` links them (decision 0033).
CSS = "".join(
    (samples.STATIC_DIR / name).read_text(encoding="utf-8") for name in ("earbrief.css", "home.css")
)
ROWS = [
    ("world", "World", "China investigates Politburo member Chen Jining", "1:00", 60),
    ("business", "Business", "Dell rises as AI demand more than doubles sales", "1:14", 75),
    ("sports", "Sports", "Tom Hart is Max Verstappen\u2019s new race engineer", "1:00", 60),
    ("business", "Business", "Fed releases minutes from its discount rate meetings", "1:05", 65),
    ("sports", "Sports", "Five drivers most likely to win in Qatar", "0:56", 55),
    ("sports", "Sports", "Orioles sign \u2018Fastball Freddy\u2019 to a record deal", "0:54", 55),
]
ROW = re.compile(
    r'<button type="button" class="([^"]*)" data-start="([^"]*)" data-end="([^"]*)"'
    r' aria-pressed="false" disabled>\s*<span class="run__section">([^<]*)</span>\s*'
    r'<span class="run__title">([^<]*)</span>\s*<time class="run__length">([^<]*)</time>'
)


def home(tmp_path: Path, *, signin: bool = True) -> str:
    config = WebConfig(
        feed_token="feed-" + "f" * 30,
        public_base_url="https://earbrief.example.test",
        audio_dir=tmp_path,
        listen_salt="salt-" + "s" * 30 if signin else None,
        mailer=FakeMailer() if signin else None,
    )
    with TestClient(create_app(config)) as client:
        response = client.get("/")
    assert response.status_code == 200
    return response.text


def visible(page: str) -> str:
    body = re.sub(r"<script.*?</script>", " ", page.split("<body", 1)[1], flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", body).split())


def use_sample(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, chapters: list[dict], **meta: object
) -> None:
    """Make the app load these chapters as the installed sample."""
    directory = tmp_path / "sample"
    directory.mkdir()
    (directory / samples.AUDIO_NAME).write_bytes(b"ID3")
    data = {"duration_s": 200.0, "chapters": chapters, **meta}
    (directory / samples.META_NAME).write_text(json.dumps(data))
    loaded = samples.load(directory)
    monkeypatch.setattr(samples, "load", lambda: loaded)


def story(start: float, title: str = "A headline", **fields: object) -> dict:
    return {"start_s": start, "title": title, **fields}


# ── The page ───────────────────────────────────────────────────────────────


def test_the_five_blocks_stand_in_order_with_their_wording(tmp_path: Path) -> None:
    page = home(tmp_path)
    text = visible(page)
    said = [
        "A few minutes of news, made for you each morning",
        "Pick your topics. Earbrief reads outlets you can trust overnight and sends one short"
        " episode to your podcast app.",
        "Join the waitlist",
        "Free, with limited places. Written and read by AI.",
        "Already invited? Sign in",
        "Hear a real episode",
        "6 minutes 22 seconds",
        "Every news story is checked before you hear it",
        "Only outlets we chose by hand",
        "No aggregators and no social media. Nothing gets added while the show is being made.",
        "Names and numbers must match the source",
        "Code compares each news story with the headlines and summaries it came from. A story"
        " that fails is dropped.",
        "Two copies of one report count once",
        "If one outlet repeats another, that is one source. You can open the original articles"
        " from any episode.",
        "Tell it what to change, in your own words",
        "Say it once and it becomes a setting you can see and switch off. Rate a story and"
        " tomorrow\u2019s episode learns from it.",
        "Examples. Flipping one here changes nothing.",
        "Less transfer gossip",
        "Explain why it matters, skip the score",
        "More about batteries",
        "Plays in Apple Podcasts, Overcast and Pocket Casts",
        "Join the waitlist",
        "How it\u2019s built · Privacy · Terms",
    ]
    at = 0
    for sentence in said:
        found = text.find(sentence, at)
        assert found >= 0, sentence
        at = found + len(sentence)
    assert page.count("<h1") == 1
    assert "<style" not in page and " style=" not in page
    assert '<body class="home">' in page
    # Not words for a listener.
    assert not re.search(r"\b(feeds?|rss|rules?)\b", text, re.I)


def test_the_title_and_description_follow_the_new_wording(tmp_path: Path) -> None:
    page = home(tmp_path)
    title = "Earbrief: a few minutes of news, made for you each morning"
    assert f"<title>{title}</title>" in page
    assert f'<meta property="og:title" content="{title}">' in page
    assert '<meta name="description" content="Earbrief is ' in page


def test_the_closing_link_leads_to_the_form_and_both_go_with_sign_in_off(tmp_path: Path) -> None:
    on = home(tmp_path)
    assert '<form id="waitlist" class="home__form" method="post" action="/waitlist">' in on
    assert '<a class="button button--signal button--large" href="#waitlist">' in on
    off = home(tmp_path, signin=False)
    assert "<form" not in off and 'id="waitlist"' not in off
    assert "#waitlist" not in off and "/signin" not in off
    assert "Join the waitlist" not in off
    text = visible(off)
    assert "Earbrief is not open to new listeners yet. Written and read by AI." in text


def test_the_switches_are_examples_that_send_nothing(tmp_path: Path) -> None:
    page = home(tmp_path)
    switches = re.findall(r'<label><span>([^<]*)</span><input ([^>]*role="switch"[^>]*)>', page)
    assert [(label, "checked" in attrs.split()) for label, attrs in switches] == [
        ("Less transfer gossip", True),
        ("Explain why it matters, skip the score", True),
        ("More about batteries", False),
    ]
    for _label, attrs in switches:
        assert 'type="checkbox"' in attrs and 'class="switch"' in attrs
        assert "name=" not in attrs and "disabled" not in attrs
    for form in re.findall(r"<form.*?</form>", page, re.S):
        assert "switch" not in form


# ── The running order ──────────────────────────────────────────────────────


def test_the_shipped_sample_draws_six_rows_in_playing_order(tmp_path: Path) -> None:
    page = home(tmp_path)
    rows = ROW.findall(page)
    assert [(c, label, str(title), length) for c, _, _, label, title, length in rows] == [
        (f"section section--{key} run--{step}", label, str(escape(title)), length)
        for key, label, title, length, step in ROWS
    ]
    sample = samples.load()
    assert sample is not None
    starts = [float(start) for _, start, *_ in rows]
    ends = [float(end) for _, _, end, *_ in rows]
    assert starts == [c.start_s for c in sample.chapters[1:-1]]
    assert ends == [c.start_s for c in sample.chapters[2:]]
    assert sample.duration_words == "6 minutes 22 seconds"


def test_without_script_the_native_player_shows_and_nothing_else_offers_to_play(
    tmp_path: Path,
) -> None:
    page = home(tmp_path)
    sample = samples.load()
    assert sample is not None
    audio = re.findall(r"<audio[^>]*>.*?</audio>", page, re.S)
    assert len(audio) == 1
    assert f'<audio id="sample" controls preload="none" src="{sample.audio_path}">' in audio[0]
    assert "Download the MP3" in audio[0]
    play = r'<button type="button" id="play"[^>]* aria-label="Play the sample" hidden>'
    assert re.search(play, page)
    assert '<span id="tap" hidden>. Tap a story to skip to it.</span>' in page
    assert len(ROW.findall(page)) == 6  # every row is disabled until the script enables it
    assert "placeholder audio" not in page


def test_the_script_drives_the_one_player_and_marks_rows_from_its_state(tmp_path: Path) -> None:
    script = home(tmp_path).split("<script>", 1)[1].split("</script>", 1)[0]
    assert 'getElementById("sample")' in script and "new Audio" not in script
    assert "audio.controls = false" in script and "row.disabled = false" in script
    assert "audio.currentTime = at" in script and "loadedmetadata" in script
    assert '["timeupdate", "play", "pause", "ended"]' in script
    assert '"aria-pressed", on ? "true" : "false"' in script
    assert '"Pause the sample" : "Play the sample"' in script
    assert 'addEventListener("error"' in script and "started.catch" in script
    # Only mark() writes aria-pressed: a click does not.
    assert script.count('setAttribute("aria-pressed"') == 1
    # An audio error leaves no row marked: paused stays false, so mark() asks for the error.
    assert "!audio.ended && !audio.error" in script
    handler = script.split('addEventListener("error"', 1)[1].split("audio.controls = false")[0]
    assert "mark();" in handler


def test_the_row_being_heard_is_ink_and_takes_a_ring_in_the_dark() -> None:
    pressed = '.page--home .run button[aria-pressed="true"]'
    assert f"{pressed} {{ background: var(--closing); color: var(--on-closing); }}" in CSS
    dark = re.search(
        r"@media \(prefers-color-scheme: dark\) \{\s*" + re.escape(pressed) + r" \{([^}]*)\}", CSS
    )
    assert dark and "box-shadow" in dark.group(1)


def test_a_row_is_1_3px_a_second_in_5_second_steps_and_never_under_44px() -> None:
    step_rule = r"\.page--home \.run \.run--(\d+) \{ min-height: ([\d.]+)px; \}"
    found = {int(step): float(px) for step, px in re.findall(step_rule, CSS)}
    assert found == {step: max(44.0, step * 13 / 10) for step in range(30, 151, 5)}


@pytest.mark.parametrize(
    ("length", "step"), [(5, 30), (32.4, 30), (33, 35), (74.1, 75), (150, 150), (600, 150)]
)
def test_a_length_takes_the_nearest_step_within_bounds(length: float, step: int) -> None:
    assert samples.Chapter(0, "A", length_s=length).height_step == step


@pytest.mark.parametrize(
    ("seconds", "words"),
    [
        (382.145, "6 minutes 22 seconds"),
        (61, "1 minute 1 second"),
        (120, "2 minutes"),
        (0, "0 seconds"),
    ],
)
def test_the_total_is_said_in_words(seconds: float, words: str) -> None:
    assert samples.Sample("/a", seconds, (), False).duration_words == words


def test_stories_are_every_chapter_but_the_ones_publish_names_for_other_segments() -> None:
    titles = []
    for kind in ("open", "signoff", "local"):
        segment = type("Segment", (), {"kind": kind, "title": None})()
        titles.append(publish._chapter_title(segment, 1))
    assert tuple(sorted(titles)) == tuple(sorted(samples.NOT_STORIES))
    chapters = tuple(samples.Chapter(0, title) for title in [*titles, "A headline"])
    assert [c.title for c in samples.Sample("/a", 1, chapters, False).stories] == ["A headline"]


# ── Sample data that is missing or wrong (EI-11) ───────────────────────────


def test_a_sample_with_no_sections_shows_neutral_rows_under_full_titles(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_sample(
        monkeypatch,
        tmp_path,
        [
            story(0, "Open"),
            story(10, "First <full> headline"),
            story(90, "Traffic and weather"),
            story(100, "Second"),
            story(190, "Sign-off"),
        ],
    )
    rows = ROW.findall(home(tmp_path))
    assert [(c, label, title, length) for c, _, _, label, title, length in rows] == [
        ("section run--80", "", "First &lt;full&gt; headline", "1:20"),
        ("section run--90", "", "Second", "1:30"),
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {"section": "gardening"},
        {"section": 7, "short_title": 7},
        {"section": ["world"], "short_title": "   "},
        {"section": None, "short_title": None},
    ],
)
def test_an_unknown_or_malformed_field_is_a_neutral_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fields: dict
) -> None:
    use_sample(monkeypatch, tmp_path, [story(0, **fields)])
    ((classes, _, _, label, title, _),) = ROW.findall(home(tmp_path))
    assert (classes, label, title) == ("section run--150", "", "A headline")


@pytest.mark.parametrize("fail", [ValueError("bad"), OSError("gone"), KeyError("display")])
def test_an_unreadable_sections_file_is_neutral_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fail: Exception
) -> None:
    def broken() -> sections.Sections:
        raise fail

    monkeypatch.setattr(sections, "load", broken)
    page = home(tmp_path)
    rows = ROW.findall(page)
    assert len(rows) == 6
    assert {label for _, _, _, label, _, _ in rows} == {""}
    assert "section--" not in page


@pytest.mark.parametrize(
    "document",
    [
        "not json",
        "[]",
        '{"chapters": []}',
        '{"duration_s": "soon", "chapters": []}',
        '{"duration_s": 3, "chapters": [{"title": "A"}]}',
        '{"duration_s": 3, "chapters": ["A"]}',
    ],
)
def test_an_unreadable_sample_is_no_sample(tmp_path: Path, document: str) -> None:
    (tmp_path / samples.AUDIO_NAME).write_bytes(b"ID3")
    (tmp_path / samples.META_NAME).write_text(document)
    assert samples.load(tmp_path) is None


def test_with_no_sample_the_page_says_so_and_still_renders(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(samples, "load", lambda: None)
    page = home(tmp_path)
    assert "No sample episode is installed yet." in page
    assert "<audio" not in page and "<script" not in page and 'id="play"' not in page
    assert "Every news story is checked" in page


def test_a_placeholder_sample_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_sample(monkeypatch, tmp_path, [story(0, "Open")], placeholder=True)
    page = home(tmp_path)
    assert "This is placeholder audio." in page
    assert '<ol class="run"' not in page and 'id="tap"' not in page
    assert 'id="play"' in page


def test_an_example_switchs_row_outranks_the_shared_label_rule() -> None:
    # `label:has(> input[type=checkbox])` outranks a plain `.home__examples label`: with it the
    # rows lose the spec's height and regular weight wins over 600.
    rule = re.search(r"\.home__examples label:has\(> input\) \{([^}]*)\}", CSS)
    assert rule and "min-height: 76px" in rule.group(1)
    assert CSS.index("label:has(> input[type=checkbox]),") < rule.start()


@pytest.mark.parametrize(
    "document",
    [
        '{"duration_s": NaN, "chapters": [{"start_s": 0, "title": "A"}]}',
        '{"duration_s": "nan", "chapters": []}',
        '{"duration_s": 1e999, "chapters": [{"start_s": 0, "title": "A"}]}',
        '{"duration_s": 9, "chapters": [{"start_s": 0, "title": "A"},'
        ' {"start_s": NaN, "title": "B"}]}',
    ],
    ids=["nan-duration", "nan-string", "infinite-duration", "nan-start"],
)
def test_a_number_that_is_not_finite_never_breaks_the_page(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, document: str
) -> None:
    # json.loads and float() both take NaN and infinity; round() then raises as the page renders.
    directory = tmp_path / "sample"
    directory.mkdir()
    (directory / samples.AUDIO_NAME).write_bytes(b"ID3")
    (directory / samples.META_NAME).write_text(document)
    loaded = samples.load(directory)
    monkeypatch.setattr(samples, "load", lambda: loaded)
    page = home(tmp_path)  # asserts a 200
    assert "Every news story is checked" in page
    assert not re.search(r"\b(nan|inf)\b", visible(page), re.I)


@pytest.mark.parametrize("title", ["null", "7", '["A"]'], ids=["null", "number", "list"])
def test_a_title_that_is_not_text_makes_the_sample_unreadable(tmp_path: Path, title: str) -> None:
    directory = tmp_path / "sample"
    directory.mkdir()
    (directory / samples.AUDIO_NAME).write_bytes(b"ID3")
    (directory / samples.META_NAME).write_text(
        f'{{"duration_s": 9, "chapters": [{{"start_s": 0, "title": {title}}}]}}'
    )
    assert samples.load(directory) is None


def test_the_closing_block_takes_a_tall_windows_spare_height() -> None:
    page_rule = re.search(r"\.page--home \{([^}]*)\}", CSS)
    assert page_rule and "display: flex; flex-direction: column" in page_rule.group(1)
    closing = re.search(r"\.home__closing \{([^}]*)\}", CSS)
    assert closing and "flex: 1 0 auto" in closing.group(1)
    assert "justify-content: flex-end" in closing.group(1)


def test_the_ring_on_the_row_being_heard_stands_out_in_the_dark() -> None:
    _, dark = token_blocks()
    assert ratio(dark["signal"], dark["closing"]) >= 3
    assert ratio(dark["on-closing"], dark["closing"]) >= 4.5


@pytest.mark.parametrize("title", [None, 7, ["A"]], ids=["null", "number", "list"])
def test_a_title_that_is_not_text_is_never_printed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, title: object
) -> None:
    # The file may count as unreadable (no rows) or the row may be left out; never str(title).
    directory = tmp_path / "sample"
    directory.mkdir()
    (directory / samples.AUDIO_NAME).write_bytes(b"ID3")
    chapters = [{"start_s": 0, "title": title}, {"start_s": 60, "title": "A headline"}]
    (directory / samples.META_NAME).write_text(json.dumps({"duration_s": 90, "chapters": chapters}))
    loaded = samples.load(directory)
    monkeypatch.setattr(samples, "load", lambda: loaded)
    shown = [row[4] for row in ROW.findall(home(tmp_path))]
    assert shown in ([], ["A headline"])
