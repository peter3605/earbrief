"""The topic catalog (EAR-51, docs/specs/topic-catalog.md).

Covers: the checked-in ``config/topics.yaml`` loads through ``load_topics`` and satisfies the
rules (15-25 topics, DC topics carry ``region: dc``, every beta source is primary and at or above
the single-source bar); each rule has a failing case built from a small in-memory catalog (one
outlet, two feeds of one publisher, beta with two outlets, beta below the bar or not primary,
local with sources, unknown key, bad key, duplicates, multi-line description, disabled, email and
unknown source, too few and too many topics); ``sync_topics`` and ``sources sync --topics`` against
the test database (idempotent, position, replaced links, dropped topic disabled, invalid file
changes nothing, missing file skipped); the morning run survives a topics failure; migration 0021
upgrades and downgrades on a database with rows. Tester: an invalid file leaves an already-synced
catalog unchanged; the stored rows match the real file.
"""

from __future__ import annotations

import copy
import importlib.util
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, text

from earbrief import sections
from earbrief import sources as sources_module
from earbrief import topics as topics_module
from earbrief.accounts import offered_topics
from earbrief.eligibility import SINGLE_SOURCE_MIN_TRUST
from earbrief.onboarding import onboarding_topics
from earbrief.sources import SourceSpec, load_sources, main, sync_sources
from earbrief.topics import (
    TopicsError,
    load_best_effort,
    load_topics,
    outlets,
    parse_topics,
    sync_topics,
)

ROOT = Path(__file__).resolve().parent.parent


# ── The checked-in catalog ──────────────────────────────────────────────────


def test_the_real_catalog_loads_and_meets_every_rule() -> None:
    sources = load_sources()
    topics = load_topics(sources=sources)
    by_name = {spec.name: spec for spec in sources}

    assert 15 <= len(topics) <= 25
    for topic in topics:
        if topic.local:
            assert topic.sources == ()
        elif topic.hidden:  # EAR-70: hidden only while it has too few public outlets
            assert len(outlets(topic, sources)) < 2, topic.key
        elif topic.beta:
            assert len(outlets(topic, sources)) == 1
            for name in topic.sources:
                assert by_name[name].source_class == "primary"
                assert by_name[name].trust_score >= SINGLE_SOURCE_MIN_TRUST
        else:
            assert len(outlets(topic, sources)) >= 2, topic.key
        for name in topic.sources:
            assert by_name[name].enabled and by_name[name].kind != "email"
            assert topic.hidden or not by_name[name].primary_only, topic.key


def test_the_dc_topics_carry_region_dc() -> None:
    by_key = {topic.key: topic for topic in load_topics()}

    assert by_key["dc_local"].region == "dc"
    assert by_key["dc_traffic_weather"].region == "dc"
    assert by_key["dc_traffic_weather"].local is True


# ── The rules, on a small in-memory catalog ─────────────────────────────────


def make_sources() -> list[SourceSpec]:
    specs = [
        SourceSpec(
            f"Outlet {i}", "rss", "outlet", f"https://o{i}.example/feed", Decimal("0.80"), ("x",)
        )
        for i in range(60)
    ]
    specs += [
        SourceSpec("Primary A", "rss", "primary", "https://pa.example/f", Decimal("0.90"), ("x",)),
        SourceSpec("Primary B", "rss", "primary", "https://pb.example/f", Decimal("0.90"), ("x",)),
        SourceSpec(
            "Low Primary", "rss", "primary", "https://lp.example/f", Decimal("0.80"), ("x",)
        ),
        SourceSpec(
            "Same Pub 1",
            "rss",
            "outlet",
            "https://s1.example/f",
            Decimal("0.80"),
            ("x",),
            True,
            "Same",
        ),
        SourceSpec(
            "Same Pub 2",
            "rss",
            "outlet",
            "https://s2.example/f",
            Decimal("0.80"),
            ("x",),
            True,
            "The Same",
        ),
        SourceSpec(
            "Off", "rss", "outlet", "https://off.example/f", Decimal("0.80"), ("x",), enabled=False
        ),
        SourceSpec(
            "Personal",
            "rss",
            "primary",
            "https://me.example/f",
            Decimal("0.90"),
            ("x",),
            primary_only=True,
        ),
        SourceSpec("Inbox", "email", "newsletter", None, Decimal("0.70"), ("x",)),
    ]
    return specs


SOURCES = make_sources()


def catalog(count: int = 15) -> dict[str, Any]:
    return {
        "topics": [
            {
                "key": f"topic_{i}",
                "name": f"Topic {i}",
                "description": f"What topic {i} covers.",
                "sources": [f"Outlet {2 * i}", f"Outlet {2 * i + 1}"],
            }
            for i in range(count)
        ]
    }


def broken(change: Any, count: int = 15) -> dict[str, Any]:
    data = copy.deepcopy(catalog(count))
    change(data["topics"])
    return data


def test_a_valid_small_catalog_parses() -> None:
    assert len(parse_topics(catalog(), SOURCES)) == 15


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda t: t[0].update(sources=["Outlet 0"]), "rule 5"),
        (lambda t: t[0].update(sources=["Same Pub 1", "Same Pub 2"]), "rule 5"),
        (lambda t: t[0].update(beta=True), "rule 6"),
        (lambda t: t[0].update(beta=True, sources=["Primary A", "Primary B"]), "rule 6"),
        (lambda t: t[0].update(beta=True, sources=["Outlet 0"]), "rule 6"),
        (lambda t: t[0].update(beta=True, sources=["Low Primary"]), "rule 6"),
        (lambda t: t[0].update(local=True, region="dc"), "rule 7"),
        (lambda t: t[0].update(local=True, sources=[]), "rule 7"),
        (lambda t: t[0].update(local=True, beta=True, sources=[], region="dc"), "rule 7"),
        (lambda t: t[0].update(key="dc_local", region="us"), "rule 8"),
        (lambda t: t[0].update(extra=1), "unknown key"),
        (lambda t: t[0].update(key="Bad-Key"), "rule 1"),
        (lambda t: t[0].update(key="double__underscore"), "rule 1"),
        (lambda t: t[1].update(key="topic_0"), "duplicate key"),
        (lambda t: t[1].update(name="Topic 0"), "duplicate name"),
        (lambda t: t[0].update(description="line one\nline two"), "rule 2"),
        (lambda t: t[0].update(description=""), "rule 2"),
        (lambda t: t[0].update(description="x" * 201), "rule 2"),
        (lambda t: t[0].update(sources=["Outlet 0", "Off"]), "disabled"),
        (lambda t: t[0].update(sources=["Outlet 0", "Inbox"]), "newsletter"),
        (lambda t: t[0].update(sources=["Outlet 0", "Outlet 1", "Personal"]), "primary_only"),
        (lambda t: t[0].update(beta=True, sources=["Personal"]), "primary_only"),
        (lambda t: t[0].update(hidden=True, sources=["Inbox"]), "newsletter"),
        (lambda t: t[0].update(hidden=True, beta=True, sources=["Primary A"]), "rule 9"),
        (lambda t: t[0].update(hidden=True, local=True, sources=[], region="dc"), "rule 9"),
        (lambda t: t[0].update(hidden="yes"), "hidden must be true or false"),
        (lambda t: t[0].update(sources=["Outlet 0", "Nope"]), "not in the allowlist"),
        (lambda t: t[0].pop("sources"), "missing sources"),
        (lambda t: t[0].update(region="Washington DC"), "region"),
        (lambda t: t[0].update(about="x" * 61), "about"),
        (lambda t: t[0].update(about=""), "about"),
        (lambda t: t[0].update(about="one\ntwo"), "about"),
        (lambda t: t[0].update(section="opera"), "section must be one of"),
    ],
)
def test_a_rule_breaking_topic_fails_the_loader(change: Any, message: str) -> None:
    with pytest.raises(TopicsError, match=message) as caught:
        parse_topics(broken(change), SOURCES)
    assert "topics[0]" in str(caught.value) or "duplicate" in str(caught.value)


@pytest.mark.parametrize(
    "failure", [OSError("gone"), ValueError("bad\nmapping"), yaml.YAMLError("bad\nyaml")]
)
def test_an_unreadable_sections_file_is_a_one_line_refusal(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    def fail() -> None:
        raise failure

    monkeypatch.setattr(sections, "load", fail)
    with pytest.raises(TopicsError, match=r"sections\.yaml cannot be read") as caught:
        parse_topics(broken(lambda t: t[0].update(section="tech")), SOURCES)
    assert "\n" not in str(caught.value)


def test_two_feeds_of_one_publisher_are_one_outlet() -> None:
    topic = parse_topics(
        broken(lambda t: t[0].update(sources=["Outlet 0", "Same Pub 1"])), SOURCES
    )[0]

    from earbrief.topics import Topic

    two_feeds = Topic("k", "n", "d", ("Same Pub 1", "Same Pub 2"))
    assert len(outlets(two_feeds, SOURCES)) == 1
    assert len(outlets(topic, SOURCES)) == 2


def test_beta_and_local_topics_that_follow_the_rules_parse() -> None:
    data = broken(
        lambda t: (
            t[0].update(beta=True, sources=["Primary A"]),
            t[1].update(local=True, region="dc", sources=[]),
        )
    )

    topics = parse_topics(data, SOURCES)

    assert topics[0].beta and topics[1].local


def test_a_hidden_topic_keeps_its_primary_only_sources_and_is_stored_disabled(
    conn: Connection,
) -> None:
    """EAR-70: nobody is offered it, its key and links stay, and unhiding switches it back on."""
    sources = ["Outlet 0", "Personal"]
    hidden = parse_topics(broken(lambda t: t[0].update(hidden=True, sources=sources)), SOURCES)
    seed(conn)
    sync_topics(conn, parse_topics(catalog(), SOURCES))

    sync_topics(conn, hidden)

    assert outlets(hidden[0], SOURCES) == {"outlet 0"}
    assert {r["key"]: r["enabled"] for r in stored_topics(conn)}["topic_0"] is False
    assert links(conn, "topic_0") == sources
    assert "topic_0" not in [key for key, _ in offered_topics(conn)]
    assert "topic_0" not in [t.key for t in onboarding_topics(conn)]
    assert sync_topics(conn, hidden).changed == 0
    sync_topics(conn, parse_topics(catalog(), SOURCES))
    assert {r["key"]: r["enabled"] for r in stored_topics(conn)}["topic_0"] is True


@pytest.mark.parametrize("count", [14, 26])
def test_the_topic_count_must_be_15_to_25(count: int) -> None:
    with pytest.raises(TopicsError, match="rule 1"):
        parse_topics(catalog(count), SOURCES)


def test_the_bounds_themselves_are_allowed() -> None:
    assert len(parse_topics(catalog(25), SOURCES)) == 25


def test_a_file_that_is_not_a_topics_list_is_refused() -> None:
    with pytest.raises(TopicsError, match="top-level"):
        parse_topics({"nope": []}, SOURCES)


# ── Syncing into the database ───────────────────────────────────────────────


def seed(conn: Connection) -> None:
    sync_sources(conn, SOURCES)


def stored_topics(conn: Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("SELECT key, name, region, beta, local, position, enabled FROM topics ORDER BY key")
    )
    return [dict(r) for r in rows.mappings()]


def links(conn: Connection, key: str) -> list[str]:
    return list(
        conn.execute(
            text("""
                SELECT s.name FROM topic_sources t JOIN sources s ON s.id = t.source_id
                WHERE t.topic_key = :k ORDER BY s.name
            """),
            {"k": key},
        ).scalars()
    )


def test_the_real_catalog_syncs_and_a_second_sync_changes_nothing(conn: Connection) -> None:
    sync_sources(conn, load_sources())
    topics = load_topics()

    first = sync_topics(conn, topics)
    again = sync_topics(conn, topics)

    assert first.loaded == len(topics) and first.changed > 0
    assert again.changed == 0 and again.disabled == ()
    assert first.line.startswith("topics: ")
    assert conn.execute(text("SELECT count(*) FROM topics")).scalar_one() == len(topics)


def test_sync_sets_position_from_file_order_and_the_flags(conn: Connection) -> None:
    seed(conn)
    data = broken(
        lambda t: (
            t[0].update(beta=True, sources=["Primary A"]),
            t[1].update(local=True, region="dc", sources=[]),
        )
    )
    topics = parse_topics(data, SOURCES)

    sync_topics(conn, topics)

    rows = stored_topics(conn)
    by_key = {r["key"]: r for r in rows}
    assert [r["key"] for r in sorted(rows, key=lambda r: r["position"])] == [t.key for t in topics]
    assert by_key["topic_0"]["beta"] is True and by_key["topic_1"]["local"] is True
    assert by_key["topic_1"]["region"] == "dc"
    assert links(conn, "topic_1") == []


def test_sync_replaces_a_topics_sources(conn: Connection) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(), SOURCES))
    assert links(conn, "topic_0") == ["Outlet 0", "Outlet 1"]

    changed = broken(lambda t: t[0].update(sources=["Outlet 1", "Outlet 30"]))
    result = sync_topics(conn, parse_topics(changed, SOURCES))

    assert links(conn, "topic_0") == ["Outlet 1", "Outlet 30"]
    assert result.changed == 2
    assert sync_topics(conn, parse_topics(changed, SOURCES)).changed == 0


def test_a_topic_dropped_from_the_file_is_disabled_not_deleted(conn: Connection) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(16), SOURCES))

    result = sync_topics(conn, parse_topics(catalog(15), SOURCES))

    assert result.disabled == ("topic_15",)
    by_key = {r["key"]: r for r in stored_topics(conn)}
    assert by_key["topic_15"]["enabled"] is False and by_key["topic_14"]["enabled"] is True
    assert links(conn, "topic_15") == ["Outlet 30", "Outlet 31"]
    # Back in the file, it is switched on again.
    sync_topics(conn, parse_topics(catalog(16), SOURCES))
    assert {r["key"]: r for r in stored_topics(conn)}["topic_15"]["enabled"] is True


def test_a_rekeyed_topic_can_keep_the_name_a_disabled_topic_held(conn: Connection) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(16), SOURCES))
    name = {r["key"]: r["name"] for r in stored_topics(conn)}["topic_15"]

    # topic_15 leaves the file; topic_new takes its name in the same sync.
    renamed = broken(lambda t: None, 15)
    renamed["topics"].append({**catalog(16)["topics"][15], "key": "topic_new", "name": name})
    result = sync_topics(conn, parse_topics(renamed, SOURCES))

    by_key = {r["key"]: r for r in stored_topics(conn)}
    assert by_key["topic_new"]["name"] == name and by_key["topic_new"]["enabled"] is True
    assert by_key["topic_15"]["enabled"] is False and by_key["topic_15"]["name"] != name
    assert result.disabled == ("topic_15",)
    assert sync_topics(conn, parse_topics(renamed, SOURCES)).changed == 0


def test_two_topics_can_swap_names(conn: Connection) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(), SOURCES))
    names = {r["key"]: r["name"] for r in stored_topics(conn)}

    swapped = broken(
        lambda t: (
            t[0].update(name=names["topic_1"]),
            t[1].update(name=names["topic_0"]),
        )
    )
    sync_topics(conn, parse_topics(swapped, SOURCES))

    after = {r["key"]: r["name"] for r in stored_topics(conn)}
    assert after["topic_0"] == names["topic_1"] and after["topic_1"] == names["topic_0"]
    assert sync_topics(conn, parse_topics(swapped, SOURCES)).changed == 0


def test_sync_refuses_a_source_that_is_not_in_the_table(conn: Connection) -> None:
    with pytest.raises(TopicsError, match="sync them first"):
        sync_topics(conn, parse_topics(catalog(), SOURCES))


# ── The command ─────────────────────────────────────────────────────────────


@pytest.fixture
def in_test_transaction(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> Connection:
    @contextmanager
    def begin() -> Iterator[Connection]:
        yield conn

    monkeypatch.setattr(sources_module, "_begin", begin)
    return conn


def files(tmp_path: Path, topics: dict[str, Any] | str) -> tuple[str, str]:
    allowlist = tmp_path / "sources.yaml"
    entries = [
        {
            "name": s.name,
            "kind": s.kind,
            "class": s.source_class,
            "url": s.url,
            "trust_score": float(s.trust_score),
            "topics": list(s.topics),
            "enabled": s.enabled,
            **({"publisher": s.publisher} if s.publisher else {}),
        }
        for s in SOURCES
    ]
    allowlist.write_text(yaml.safe_dump({"sources": entries}), encoding="utf-8")
    catalog_file = tmp_path / "topics.yaml"
    catalog_file.write_text(
        topics if isinstance(topics, str) else yaml.safe_dump(topics), encoding="utf-8"
    )
    return str(allowlist), str(catalog_file)


def test_the_sync_command_loads_topics_and_is_idempotent(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config, topics = files(tmp_path, catalog())

    assert main(["sync", "--config", config, "--topics", topics]) == 0
    assert "topics: 15 loaded, 0 disabled" in capsys.readouterr().out
    assert main(["sync", "--config", config, "--topics", topics]) == 0
    assert "topics: 15 loaded, 0 disabled, 0 rows changed" in capsys.readouterr().out
    assert len(stored_topics(in_test_transaction)) == 15


def test_an_invalid_topics_file_exits_two_and_changes_nothing(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config, topics = files(tmp_path, broken(lambda t: t[0].update(sources=["Outlet 0"])))

    assert main(["sync", "--config", config, "--topics", topics]) == 2

    assert "rule 5" in capsys.readouterr().err
    assert in_test_transaction.execute(text("SELECT count(*) FROM sources")).scalar_one() == 0
    assert in_test_transaction.execute(text("SELECT count(*) FROM topics")).scalar_one() == 0


def test_a_topics_file_that_is_not_yaml_exits_two(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config, topics = files(tmp_path, "topics: [unclosed")

    assert main(["sync", "--config", config, "--topics", topics]) == 2
    assert "not valid YAML" in capsys.readouterr().err
    assert in_test_transaction.execute(text("SELECT count(*) FROM sources")).scalar_one() == 0


def test_a_missing_topics_file_is_skipped_and_sources_still_sync(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config, _ = files(tmp_path, catalog())
    missing = str(tmp_path / "absent.yaml")

    assert main(["sync", "--config", config, "--topics", missing]) == 0

    out = capsys.readouterr().out
    assert "catalog skipped" in out and "topics: 15 loaded" not in out
    assert in_test_transaction.execute(text("SELECT count(*) FROM sources")).scalar_one() > 0
    assert in_test_transaction.execute(text("SELECT count(*) FROM topics")).scalar_one() == 0


# ── The morning run (its pipeline tests are in test_run.py) ─────────────────


def test_load_best_effort_skips_a_missing_or_broken_file_with_a_log_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bad = tmp_path / "topics.yaml"
    bad.write_text("topics: [unclosed", encoding="utf-8")

    with caplog.at_level(logging.INFO, logger="earbrief.topics"):
        assert load_best_effort(bad, SOURCES) is None
        assert load_best_effort(tmp_path / "absent.yaml", SOURCES) is None

    assert [r.getMessage().startswith("topics: ") for r in caplog.records] == [True, True]


# ── Migration 0021 ──────────────────────────────────────────────────────────


def test_migration_0021_upgrades_and_downgrades_with_rows(conn: Connection) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(), SOURCES))
    path = ROOT / "migrations/versions/0021_topics.py"
    spec = importlib.util.spec_from_file_location("migration_0021", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def tables() -> set[str]:
        return set(
            conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
                )
            ).scalars()
        )

    sources_before = conn.execute(text("SELECT count(*) FROM sources")).scalar_one()
    # A real downgrade runs 0034 (EAR-B55) and 0025 (EAR-58) first: their tables
    # reference topics.
    spec = importlib.util.spec_from_file_location(
        "migration_0034", ROOT / "migrations/versions/0034_topic_changes.py"
    )
    assert spec and spec.loader
    newest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(newest)
    with Operations.context(MigrationContext.configure(conn)):
        newest.downgrade()
    conn.execute(text("DROP TABLE listener_topics"))
    with Operations.context(MigrationContext.configure(conn)):
        migration.downgrade()
        assert not {"topics", "topic_sources"} & tables()
        migration.upgrade()
    later = importlib.util.spec_from_file_location(
        "migration_0025", ROOT / "migrations/versions/0025_listener_topics.py"
    )
    assert later and later.loader
    later_migration = importlib.util.module_from_spec(later)
    later.loader.exec_module(later_migration)
    with Operations.context(MigrationContext.configure(conn)):
        later_migration.upgrade()
        newest.upgrade()

    assert {"topics", "topic_sources"} <= tables()
    assert conn.execute(text("SELECT count(*) FROM sources")).scalar_one() == sources_before
    sync_topics(conn, parse_topics(catalog(), SOURCES))
    assert len(stored_topics(conn)) == 15


def test_the_topics_module_has_no_unused_default_path_drift() -> None:
    assert topics_module.DEFAULT_PATH == ROOT / "config" / "topics.yaml"
    assert sources_module.TOPICS_PATH == topics_module.DEFAULT_PATH


# Tester additions (EAR-51): an invalid file leaves an already-synced catalog exactly as it was;
# the stored rows match the real file.


def test_an_invalid_topics_file_leaves_a_synced_catalog_unchanged(
    in_test_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config, topics = files(tmp_path, catalog(16))
    assert main(["sync", "--config", config, "--topics", topics]) == 0
    before = stored_topics(in_test_transaction)
    links_before = links(in_test_transaction, "topic_0")

    # Drops topic_15 and moves topic_0's sources, but topic_1 breaks rule 5.
    bad = broken(
        lambda t: (
            t[0].update(sources=["Outlet 40", "Outlet 41"]),
            t[1].update(sources=["Outlet 2"]),
        )
    )
    _, bad_topics = files(tmp_path, bad)
    capsys.readouterr()

    assert main(["sync", "--config", config, "--topics", bad_topics]) == 2
    assert "rule 5" in capsys.readouterr().err
    assert stored_topics(in_test_transaction) == before
    assert links(in_test_transaction, "topic_0") == links_before


def test_the_stored_catalog_matches_the_real_file(conn: Connection) -> None:
    sync_sources(conn, load_sources())
    topics = load_topics()
    sync_topics(conn, topics)

    rows = conn.execute(
        text("SELECT key, name, region, beta, local, position, enabled FROM topics")
    ).mappings()
    by_key = {r["key"]: r for r in rows}
    for position, topic in enumerate(topics):
        row = by_key[topic.key]
        assert (row["name"], row["region"], row["beta"], row["local"]) == (
            topic.name,
            topic.region,
            topic.beta,
            topic.local,
        )
        assert row["position"] == position and row["enabled"] is not topic.hidden
        assert sorted(links(conn, topic.key)) == sorted(topic.sources)


def test_a_database_error_in_the_topics_sync_exits_two_with_one_line(
    in_test_transaction: Connection,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.exc import IntegrityError

    def boom(conn: Connection, topics: Any) -> None:
        raise IntegrityError("INSERT", {}, Exception("duplicate key\nDETAIL: more"))

    monkeypatch.setattr(topics_module, "sync_topics", boom)
    config, topics = files(tmp_path, catalog())

    assert main(["sync", "--config", config, "--topics", topics]) == 2
    err = capsys.readouterr().err.strip()
    assert err.count("\n") == 0 and "nothing changed" in err and "duplicate key" in err


# ── Tester, round 2: name collisions and a real database error ──────────────


def test_three_topics_can_rotate_names(conn: Connection) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(), SOURCES))

    rotated = broken(
        lambda t: (
            t[0].update(name="Topic 1"),
            t[1].update(name="Topic 2"),
            t[2].update(name="Topic 0"),
        )
    )
    sync_topics(conn, parse_topics(rotated, SOURCES))

    after = {r["key"]: r["name"] for r in stored_topics(conn)}
    assert (after["topic_0"], after["topic_1"], after["topic_2"]) == (
        "Topic 1",
        "Topic 2",
        "Topic 0",
    )
    assert sync_topics(conn, parse_topics(rotated, SOURCES)).changed == 0


def test_a_disabled_topic_takes_its_name_back_from_the_topic_that_held_it(
    conn: Connection,
) -> None:
    seed(conn)
    sync_topics(conn, parse_topics(catalog(16), SOURCES))
    # topic_15 leaves; topic_0 takes its name.
    sync_topics(conn, parse_topics(broken(lambda t: t[0].update(name="Topic 15")), SOURCES))

    # topic_15 comes back with its name; topic_0 returns to its own.
    result = sync_topics(conn, parse_topics(catalog(16), SOURCES))

    after = {r["key"]: r for r in stored_topics(conn)}
    assert after["topic_15"]["name"] == "Topic 15" and after["topic_15"]["enabled"] is True
    assert after["topic_0"]["name"] == "Topic 0"
    assert result.disabled == ()


@pytest.fixture
def in_rollback_transaction(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> Connection:
    """Like ``_begin``: an exception inside rolls the whole sync back."""

    @contextmanager
    def begin() -> Iterator[Connection]:
        with conn.begin_nested():
            yield conn

    monkeypatch.setattr(sources_module, "_begin", begin)
    return conn


def test_a_real_database_error_in_the_topics_sync_exits_two_and_rolls_back(
    in_rollback_transaction: Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = in_rollback_transaction
    config, topics = files(tmp_path, catalog(16))
    assert main(["sync", "--config", config, "--topics", topics]) == 0
    before_sources = conn.execute(text("SELECT count(*) FROM sources")).scalar_one()
    before = stored_topics(conn)
    capsys.readouterr()

    # topic_15 leaves and its name goes to topic_1, so the sync renames topic_15 to
    # "(freed) topic_15"; topic_0 asks for that name too: a genuine UniqueViolation.
    clash = broken(lambda t: (t[0].update(name="(freed) topic_15"), t[1].update(name="Topic 15")))
    _, topics = files(tmp_path, clash)
    assert main(["sync", "--config", config, "--topics", topics]) == 2

    err = capsys.readouterr().err.strip()
    assert err and "\n" not in err and "nothing changed" in err and "Traceback" not in err
    assert stored_topics(conn) == before
    assert conn.execute(text("SELECT count(*) FROM sources")).scalar_one() == before_sources
