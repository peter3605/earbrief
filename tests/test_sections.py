"""Section labels: the map from a source's topic to its spoken section (EAR-43). No database."""

from __future__ import annotations

import pytest

from earbrief import sections
from earbrief.sources import load_sources


def test_every_topic_in_sources_yaml_is_mapped() -> None:
    """A new source topic cannot ship unlabeled by accident."""
    shipped = sections.load()
    topics = {topic for spec in load_sources() for topic in spec.topics}

    assert topics
    assert sorted(topics - set(shipped.by_topic)) == []


def test_an_unmapped_topic_or_none_gets_the_default() -> None:
    shipped = sections.load()

    assert shipped.section("underwater basket weaving") == shipped.default == "the news"
    assert shipped.section(None) == "the news"
    assert shipped.section("") == "the news"


def test_a_mapped_topic_gets_its_section() -> None:
    shipped = sections.load()

    assert shipped.section("tennis, golf, Formula 1") == "sports"
    assert shipped.section("AI") == "tech"


def test_the_map_is_read_from_the_yaml_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "sections.yaml"
    path.write_text("sections:\n  chess: games\ndefault: other\n")

    loaded = sections.load(path)

    assert (loaded.section("chess"), loaded.section("go")) == ("games", "other")


@pytest.mark.parametrize(
    "document",
    [
        "- not a mapping",
        "default: x",
        "sections: {}\ndefault: x",
        "sections:\n  a: b\n",
        "sections:\n  a: b\ndefault: ''",
        "sections:\n  a: 3\ndefault: x",
    ],
)
def test_a_malformed_file_is_refused(document: str) -> None:
    with pytest.raises(ValueError, match="sections file"):
        sections.parse(document)
