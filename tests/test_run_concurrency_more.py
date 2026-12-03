"""More checks of the morning run's concurrency and global cap (EAR-56, tester).

- **Isolation (EI-4)** with listeners whose episodes really differ: each guest excludes a
  different story, so a run that picked or wrote another listener's segments would show.
- **The global cap under concurrency**: every skip, one alert, the outcome in id order.
- **The outcome line** names the first failure in listener order, not in finishing order,
  and one listener's failure does not stop a concurrent one.
"""

from __future__ import annotations

import datetime as dt
import json

import anyio
import pytest
from sqlalchemy import Engine, text

from earbrief import run as run_command
from earbrief.guards import GLOBAL_CAP_STAGE
from earbrief.worker import PipelineConfig, PipelineError, PipelineResult
from test_run_concurrency import (
    TOPIC,
    WIPED,
    add_listeners,
    episode_rows,
    run_rows,
    start_morning,
)
from test_run_concurrency import capped as capped
from test_run_concurrency import clean_env as clean_env
from test_run_concurrency import committed as committed
from test_run_concurrency import config as config
from test_run_concurrency import ffmpeg as ffmpeg
from test_script import DAY

pytestmark = pytest.mark.anyio

#: One entity from each of the first four stories of ``rss(6)``.
EXCLUDED = {
    "Senate": "Senate passes transit funding bill",
    "Ravens": "Ravens beat Steelers in overtime",
    "Nvidia": "Nvidia reports record quarterly revenue",
    "WHO": "WHO declares measles outbreak in Europe",
}


def aired_titles(engine: Engine) -> dict[int, list[str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT e.listener_id, i.title FROM segments s
                JOIN episodes e ON e.id = s.episode_id
                JOIN stories st ON st.id = s.story_id
                JOIN items i ON i.id = st.canonical_item_id
                WHERE s.kind = 'story' AND e.episode_date = :d
                ORDER BY e.listener_id, s.position
            """),
            {"d": DAY},
        ).all()
    out: dict[int, list[str]] = {}
    for listener, title in rows:
        out.setdefault(listener, []).append(title)
    return out


def give_rules(engine: Engine, guests: list[int]) -> dict[int, str]:
    """Each guest excludes a different story; returns the excluded title by guest."""
    excluded: dict[int, str] = {}
    with engine.begin() as conn:
        for guest, (entity, title) in zip(guests, EXCLUDED.items(), strict=True):
            rules = [{"scope": {"entity": entity}, "action": "exclude"}]
            conn.execute(
                text("""INSERT INTO preferences (text_raw, parsed_rules, listener_id)
                        VALUES (:t, CAST(:r AS jsonb), :l)"""),
                {"t": f"no {entity}", "r": json.dumps(rules), "l": guest},
            )
            excluded[guest] = title
    return excluded


async def test_under_concurrency_each_listener_airs_only_their_own_picks(
    engine: Engine, committed: None, config: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    guests = add_listeners(engine, 4)
    excluded = give_rules(engine, guests)
    start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    sequential = aired_titles(engine)

    # The setup must make the guests' episodes differ, or a mix-up would not show.
    assert sorted(sequential) == [1, *guests]
    for guest in guests:
        assert excluded[guest] not in sequential[guest]
    # Episodes hold 3 stories, so an exclusion outside a guest's top 3 changes nothing;
    # at least three different episodes among the four guests is enough for a swap to show.
    assert len({tuple(sequential[g]) for g in guests}) >= 3

    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {WIPED} CASCADE"))
    for path in config.publish.audio_dir.rglob("*.mp3"):
        path.unlink()

    # TRUNCATE ... CASCADE on episodes empties preferences too, so give the rules again.
    assert give_rules(engine, guests) == excluded

    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config)
    assert await run_command._main(DAY) == 0
    assert morning.saw_two

    concurrent = aired_titles(engine)
    assert concurrent == sequential
    for guest in guests:
        assert excluded[guest] not in concurrent[guest]
    # Each guest's candidate outcomes are their own, under their own id only.
    with engine.connect() as conn:
        owners = {
            row[0]
            for row in conn.execute(
                text("SELECT DISTINCT listener_id FROM candidate_outcomes WHERE episode_date = :d"),
                {"d": DAY},
            )
        }
    assert owners <= {1, *guests}


async def test_the_global_cap_under_concurrency_skips_everyone_after_the_primary(
    engine: Engine,
    committed: None,
    capped: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    guests = add_listeners(engine, 4)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "1")
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    morning = start_morning(monkeypatch, capped)

    assert await run_command._main(DAY) == 1

    assert morning.starts() == [1]
    assert set(episode_rows(engine)) == {1}
    rows = run_rows(engine)
    assert sorted(rows) == sorted([(1, "published"), *[(g, GLOBAL_CAP_STAGE) for g in guests]])
    assert capsys.readouterr().err.strip().splitlines()[-1] == (
        f"status=failed stage={GLOBAL_CAP_STAGE} listener=guest1"
    )
    assert len(morning.ntfy) == 1
    body = morning.ntfy[0].content.decode()
    assert "4 listener" in body
    assert TOPIC not in body  # EI-8


async def test_the_outcome_names_the_first_failure_in_listener_order_not_finishing_order(
    engine: Engine,
    committed: None,
    config: PipelineConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    slow, fast, fine = add_listeners(engine, 3)
    monkeypatch.setenv("LISTENER_CONCURRENCY", "2")
    morning = start_morning(monkeypatch, config)
    inner = run_command.run_pipeline

    async def pipeline(*args: object, **kwargs: object) -> PipelineResult:
        listener = kwargs["listener_id"]
        if listener in (slow, fast):
            assert isinstance(listener, int)
            morning.events.append(("start", listener, bool(kwargs["shared"])))
            await anyio.sleep(0.3 if listener == slow else 0)
            morning.events.append(("end", listener, bool(kwargs["shared"])))
            raise PipelineError(
                "script" if listener == slow else "tts",
                PipelineResult(episode_date=DAY, listener_id=listener),
                RuntimeError("boom"),
            )
        return await inner(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(run_command, "run_pipeline", pipeline)

    assert await run_command._main(DAY) == 1

    # The fast failure finished first, yet the outcome names the first in id order.
    assert morning.index("end", fast) < morning.index("end", slow)
    assert capsys.readouterr().err.strip().splitlines()[-1] == (
        "status=failed stage=script listener=guest1"
    )
    # One listener's failure does not stop another's.
    episodes = episode_rows(engine)
    assert episodes[1][0] == "published" and episodes[fine][0] == "published"
    assert sorted(listener for listener, _ in run_rows(engine)) == sorted([1, slow, fast, fine])


async def test_a_second_date_is_capped_by_its_own_spend_only(
    engine: Engine, committed: None, capped: PipelineConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Yesterday's spend must not count toward today's cap."""
    (guest,) = add_listeners(engine, 1)
    yesterday = DAY - dt.timedelta(days=1)
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO daily_spend (listener_id, episode_date, tokens, tts_characters)
                    VALUES (1, :d, 1000000000, 1000000)"""),
            {"d": yesterday},
        )
    # A cap far above one primary episode but far below yesterday's spend.
    monkeypatch.setenv("GLOBAL_DAILY_SPEND_CENTS", "100000")
    morning = start_morning(monkeypatch, capped)

    assert await run_command._main(DAY) == 0
    assert morning.starts() == [1, guest]
    assert GLOBAL_CAP_STAGE not in {outcome for _, outcome in run_rows(engine)}
