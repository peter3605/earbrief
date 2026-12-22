"""Checks docs/source-terms.md against config/sources.yaml (EAR-48).

Covers: one row per configured source and none extra, in file order; feed-terms and
recommendation values are from the allowed lists; every quote is under 15 words; `n/a` links only
for a source with no url; every `replace` row names a replacement (or says "no candidate yet"),
on a host the allowlist does not already carry and not one config/sources.yaml rejected; no
aggregator host appears; the header has the date, disclaimer, uses, the "never aggregators" line
and the replace/ask-permission rule; the Method section lists fetched and failed pages; the NPR
rows say the terms were unread and Peter confirms; the ESPN rows cite Section 2A and the Disney
quote's punctuation; the NBCUniversal rows quote Section 2.1; Forwarded newsletters points to
EAR-50; every source proposed for EAR-52 has a `keep` row (EAR-51); every row has one of the
allowed decisions in its last column (EAR-49); ``primary_only`` in config/sources.yaml matches that
column, and the topic recount matches config/topics.yaml (EAR-70).
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from earbrief.sources import load_sources
from earbrief.topics import load_topics, outlets

ROOT = Path(__file__).resolve().parent.parent
TERMS = {"personal use only", "commercial use allowed", "no terms found", "public domain"}
RECS = {"keep", "replace", "ask permission"}
DECISIONS = {
    "keep",
    "keep (forwarder only, EAR-50)",
    "primary only",
    "keep (Peter, EAR-71, 2026-12-21)",
    "primary only until Peter decides (EAR-73)",
}

# EAR-73: second outlets whose terms could not be read. Making one public takes it off this list.
AWAITING_PETER = {
    "Politico",
    "The 51st",
    "The Guardian NFL",
    "The Guardian NBA",
    "Daily Faceoff",
    "The Guardian Football",
}


def _full_rows() -> list[list[str]]:
    rows = []
    table = (ROOT / "docs" / "source-terms.md").read_text().split("## Topic recount")[0]
    for line in table.splitlines():
        if line.startswith("|") and not line.startswith("|---") and "Terms link" not in line:
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def _rows() -> list[list[str]]:
    """The six research columns, without Peter's Decision (EAR-49)."""
    return [r[:6] for r in _full_rows()]


def test_one_row_per_source_in_file_order() -> None:
    config = yaml.safe_load((ROOT / "config/sources.yaml").read_text())
    names = [s["name"] for s in config["sources"]]
    assert [r[0] for r in _rows()] == names


def test_values_quotes_and_replacements() -> None:
    config = yaml.safe_load((ROOT / "config/sources.yaml").read_text())
    no_url = {s["name"] for s in config["sources"] if not s.get("url")}
    assert all(len(r) == 7 for r in _full_rows()), [r[0] for r in _full_rows() if len(r) != 7]
    for r in _rows():
        name, link, terms, quote, rec, notes = r
        assert link, name
        if link == "n/a":
            assert name in no_url, name
        assert terms in TERMS, name
        assert rec in RECS, name
        if quote == "none":
            assert terms == "no terms found", name
        else:
            assert quote.startswith('"') and quote.endswith('"'), name
            assert len(quote.strip('"').split()) < 15, name
        if rec == "replace":
            m = re.search(r"Replace with:\s*(\S.*)", notes)
            assert m, name


# Tester additions (EAR-48): the header and Method section the brief requires, and that every
# `replace` row names at least one candidate on a host the allowlist does not already carry.

_NONE_YET = "no candidate yet."
_AGGREGATORS = ("hoopsrumors.com", "hoopshype.com", "mlbtraderumors.com", "sciencedaily.com")
_DOMAIN = re.compile(r"\(([a-z0-9.-]+\.[a-z]{2,})(?:/[^)]*)?\)")


def _text() -> str:
    return (ROOT / "docs" / "source-terms.md").read_text()


def _base(host: str) -> str:
    return ".".join(host.lower().removeprefix("www.").split(".")[-2:])


def test_header_states_date_disclaimer_and_uses() -> None:
    head = _text().split("| Source |")[0]
    assert re.search(r"Compiled \d{4}-\d{2}-\d{2}", head)
    assert "not legal advice" in head
    assert "EAR-49" in head
    assert "private feed" in head
    assert "invite-only" in head and "links back" in head


def test_method_section_lists_fetched_and_failed_pages() -> None:
    parts = _text().split("## Method")
    assert len(parts) == 2
    method = parts[1]
    assert "WebFetch" in method
    assert "Could not fetch" in method
    # Every row whose notes say its page was not read is named in Method's failures.
    labels = {
        "BBC News World": "BBC",
        "The Guardian World": "Guardian",
        "WAMU": "WAMU",
        "New York Post NFL": "New York Post",
        "Baltimore Orioles (MLB.com)": "MLB",
        "Ars Technica": "Cond",
        "The Verge": "Vox",
        "MarketWatch Top Stories": "Dow Jones",
        "NPR News": "NPR",
        "NPR Science": "NPR",
        "Politico": "Politico",
        "The 51st": "The 51st",
        "The Guardian NFL": "Guardian",
        "The Guardian NBA": "Guardian",
        "Daily Faceoff": "Daily Faceoff",
        "The Guardian Football": "Guardian",
    }
    failed = method.split("Could not fetch", 1)[1].split("\n- ", 1)[0]
    for name, *_rest, notes in _rows():
        if "not read" in notes or "unread" in notes:
            assert name in labels, f"{name}: not read, but no Method label known to this test"
            assert labels[name] in failed, name
    assert "NPR" in failed  # the key case, timed out


def test_forwarded_newsletters_points_to_email_in_scoping() -> None:
    row = next(r for r in _rows() if r[0] == "Forwarded newsletters")
    assert "EAR-50" in row[5]


def test_replace_rows_name_an_outlet_not_already_allowlisted() -> None:
    config = yaml.safe_load((ROOT / "config/sources.yaml").read_text())
    allowlisted = {_base(s["url"].split("/")[2]) for s in config["sources"] if s.get("url")}
    for name, _link, _terms, _quote, rec, notes in _rows():
        if rec != "replace":
            continue
        candidates = notes.split("Replace with:", 1)[1]
        if candidates.strip().startswith(_NONE_YET):
            continue
        hosts = {_base(h) for h in _DOMAIN.findall(candidates)}
        new = hosts - allowlisted
        assert new, f"{name}: every candidate is already allowlisted ({sorted(hosts)})"


# Round 2 (EAR-48 fix round 1): the ESPN rows cite the section the Disney quote comes from, NPR
# rows say plainly the terms were not read and the call waits on Peter, and no `replace` row
# offers a feed config/sources.yaml's comments already rejected.

_REJECTED = (
    "cbssports.com",
    "foxsports.com",
    "usatoday.com",
    "si.com",
    "theathletic.com",
    "nfl.com",
    "nytimes.com",
    "yahoo.com",
    "sportingnews.com",
)


def test_espn_rows_cite_section_2a() -> None:
    rows = [r for r in _rows() if r[0].startswith("ESPN ")]
    assert len(rows) == 5
    for name, link, *_mid, notes in rows:
        assert "disneytermsofuse.com" in link, name
        assert "Section 2A" in notes and "3H" not in notes, name


def test_npr_rows_say_terms_unread_and_peter_confirms() -> None:
    for name in ("NPR News", "NPR Science"):
        row = next(r for r in _rows() if r[0] == name)
        assert row[2] == "no terms found" and row[3] == "none", name
        notes = row[5]
        assert "unread" in notes or "not read" in notes, name
        assert "EAR-49" in notes and "Peter" in notes, name


def test_replace_candidates_avoid_rejected_feeds() -> None:
    for name, _link, _terms, _quote, rec, notes in _rows():
        if rec != "replace":
            continue
        hosts = {_base(h) for h in _DOMAIN.findall(notes.split("Replace with:", 1)[1])}
        assert not hosts & set(_REJECTED), (
            f"{name}: offers a rejected feed {hosts & set(_REJECTED)}"
        )


# Round 3 (EAR-48 fix round 2): the NBCUniversal rows quote Section 2.1 (the licence to use the
# Services), not Section 1.5 (account registration), and the ESPN quote keeps the page's comma.


def test_nbcuniversal_rows_quote_section_2_1_not_account_terms() -> None:
    names = ("Pro Football Talk", "CNBC Top News", "CNBC Earnings")
    rows = {r[0]: r for r in _rows() if r[0] in names}
    assert set(rows) == set(names)
    for name, (_n, link, terms, quote, _rec, notes) in rows.items():
        assert "nbcuniversal.com/terms" in link, name
        assert terms == "personal use only", name
        assert quote == '"for your personal use, and only in accordance with these TOS."', name
        assert "1.5" not in notes and "account" not in notes.lower(), name
    for name in ("Pro Football Talk", "CNBC Top News"):
        assert "Section 2.1" in rows[name][5], name


def test_espn_quote_matches_disney_page_punctuation() -> None:
    for name, _link, _terms, quote, *_rest in _rows():
        if name.startswith("ESPN "):
            assert quote == '"for your personal, noncommercial use only,"', name


# Round 4 (EAR-48, 2026-12-02): no aggregator candidates; "no candidate yet" is the only
# alternative to naming one; the header says candidates are never aggregators.


def test_no_aggregator_hosts_in_the_file() -> None:
    text = _text().lower()
    for host in _AGGREGATORS:
        assert host not in text, host


def test_header_says_candidates_are_never_aggregators() -> None:
    head = " ".join(_text().split("| Source |")[0].split())
    assert "never aggregators" in head
    assert "`ask permission`" in head and "`replace`" in head


def test_no_candidate_yet_is_exact_and_only_for_espn_nba() -> None:
    for name, _link, _terms, _quote, rec, notes in _rows():
        if rec == "replace" and "Replace with: no candidate yet." in notes:
            # NPR Science's candidate, NASA, was allowlisted by EAR-51, so that row now has none.
            assert name in ("ESPN NBA", "NPR Science")


# Tester additions, round 4 (EAR-48, 2026-12-02): the Method section matches the rows, a "no
# candidate yet" row names nothing after it, and no candidate is new since the reviewed table.

_KNOWN_CANDIDATES = {
    "aljazeera.com",
    "dw.com",
    "thehill.com",
    "politico.com",
    "nasa.gov",
    "profootballnetwork.com",
    "bleacherreport.com",
    "sportsnet.ca",
    "thehockeynews.com",
    "skysports.com",
    "football365.com",
}


def _method_item(method: str, label: str) -> str:
    return method.split(f"- {label}", 1)[1].split("\n- ", 1)[0]


def test_method_matches_the_rows() -> None:
    method = _text().split("## Method", 1)[1]
    flat = " ".join(method.split())
    assert "eleven quotes were checked word for word" in flat
    assert "fix round" not in method
    quoted = _method_item(method, "Fetched and quoted")
    unusable = _method_item(method, "Fetched, no usable feed terms")
    assert "Cloudflare" in unusable and "Cloudflare" not in quoted
    assert "NPR (timed out on five attempts)" in " ".join(
        _method_item(method, "Could not fetch").split()
    )
    cf = next(r for r in _rows() if r[0] == "The Cloudflare Blog")
    assert cf[3] == "none"
    # The "Fetched and quoted" list names eleven publishers, as "eleven quotes" says.
    assert len(quoted.split(",")) == 11
    for name in ("NPR News", "NPR Science"):
        notes = next(r for r in _rows() if r[0] == name)[5]
        assert "five attempts" in notes and "four" not in notes, name


def test_no_candidate_yet_rows_name_no_host_after_it() -> None:
    for name, _link, _terms, _quote, rec, notes in _rows():
        if rec != "replace":
            continue
        candidates = notes.split("Replace with:", 1)[1].strip()
        if candidates.startswith(_NONE_YET):
            assert not _DOMAIN.findall(candidates), name
    nba = next(r for r in _rows() if r[0] == "ESPN NBA")[5]
    assert "Replace with: no candidate yet." in nba
    assert "New York Post NBA is already on the allowlist" in nba


def test_no_new_candidates_since_review() -> None:
    hosts = set()
    for _name, _link, _terms, _quote, rec, notes in _rows():
        if rec == "replace":
            hosts |= {_base(h) for h in _DOMAIN.findall(notes.split("Replace with:", 1)[1])}
    assert hosts <= _KNOWN_CANDIDATES, sorted(hosts - _KNOWN_CANDIDATES)


# Tester additions (EAR-51, 2026-12-02): every source EAR-51 proposed has a `keep` row with a
# quote, and the "no candidate yet" rows are exactly the two the current table has.


def _proposed_ear52() -> list[str]:
    names, current = [], None
    for line in (ROOT / "config/sources.yaml").read_text().splitlines():
        m = re.match(r"\s*- name:\s*(.+?)\s*$", line)
        if m:
            current = m.group(1)
        elif current and "proposed, EAR-52" in line and "trust_score" in line:
            names.append(current)
    return names


def test_every_source_proposed_for_ear52_has_a_keep_row() -> None:
    proposed = _proposed_ear52()
    assert {"NASA", "FDA press releases"} <= set(proposed)
    rows = {r[0]: r for r in _rows()}
    for name in proposed:
        _n, link, terms, quote, rec, _notes = rows[name]
        assert rec == "keep", name
        assert terms in {"public domain", "commercial use allowed"}, name
        assert link.startswith("<https://") and quote.startswith('"'), name


def test_no_candidate_yet_rows_are_exactly_espn_nba_and_npr_science() -> None:
    none_yet = {
        name
        for name, _link, _terms, _quote, rec, notes in _rows()
        if rec == "replace" and "Replace with: no candidate yet." in notes
    }
    assert none_yet == {"ESPN NBA", "NPR Science"}
    npr = next(r for r in _rows() if r[0] == "NPR Science")[5]
    assert "NASA is already on the allowlist (EAR-51)" in npr


# EAR-49: Peter's decision per source, in the table's last column.


def test_every_row_has_an_allowed_decision() -> None:
    header = next(ln for ln in _text().splitlines() if ln.startswith("| Source |"))
    assert header.endswith("| Notes | Decision |")
    for r in _full_rows():
        name, terms, decision = r[0], r[2], r[-1]
        assert decision in DECISIONS, name
        # Public: public-domain sources, and the 20 with unread terms that Peter decided on.
        assert (decision == "keep") == (terms == "public domain"), name
        assert (decision == "primary only") == (terms == "personal use only"), name
        assert (decision == "keep (forwarder only, EAR-50)") == (name == "Forwarded newsletters")
        assert (decision == "keep (Peter, EAR-71, 2026-12-21)") == (
            terms == "no terms found"
            and name != "Forwarded newsletters"
            and name not in AWAITING_PETER
        ), name
        waiting = decision == "primary only until Peter decides (EAR-73)"
        assert waiting == (name in AWAITING_PETER), name
        assert name not in AWAITING_PETER or terms == "no terms found", name


# EAR-70: the decision is what the code runs on.


def test_primary_only_marks_match_the_decision_column() -> None:
    decided = {r[0] for r in _full_rows() if r[-1].startswith("primary only")}
    marked = {spec.name for spec in load_sources() if spec.primary_only}
    assert marked == decided and len(marked) == 12 + len(AWAITING_PETER)


def test_the_topic_recount_matches_the_catalog() -> None:
    sources = load_sources()
    by_name = {spec.name: spec for spec in sources}
    section = _text().split("## Topic recount")[1].split("## Method")[0]
    rows = [
        [c.strip() for c in line.strip().strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("|") and not line.startswith(("|---", "| Topic |"))
    ]
    expected = []
    for topic in load_topics(sources=sources):
        public = [n for n in topic.sources if not by_name[n].primary_only]
        assert len(outlets(topic, sources)) == len(public), "name publishers, not feeds"
        named = ", ".join(public) or "none"
        if topic.local:
            named = "none (live local data, no outlets)"
        status = "hidden" if topic.hidden else "beta" if topic.beta else "public"
        expected.append([topic.name, named, status])
    assert rows == expected
