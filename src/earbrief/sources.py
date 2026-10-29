"""The source allowlist: ``config/sources.yaml`` and the command that checks it.

Design section 3 makes the allowlist the whole credibility model — nothing enters
the system unless it was added by hand with a trust score — so the file is
validated against the same constraints the ``sources`` table enforces, and the
check proves every enabled feed actually answers before a night depends on it.

The check does not have its own HTTP or parsing code. It calls ingest's
``fetch_all`` and ``parse_feed`` through ingest's ``new_client``, so "the check
passed" means "ingest would have got items from this source", not that some
other fetcher could.

    uv run python -m earbrief.sources check [--config PATH]
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import anyio
import httpx
import yaml

from earbrief.ingest import (
    DEFAULT_RETRY,
    FETCHABLE_KINDS,
    MAX_CONCURRENCY,
    Failed,
    Fetched,
    NotModified,
    RetryPolicy,
    Source,
    fetch_all,
    new_client,
    parse_feed,
)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"

# The CHECK constraints on ``sources`` in migration 0001, restated so a bad
# entry is caught when the file is read rather than when the row is inserted.
# tests/test_sources.py inserts the real file into the real table, which is
# what keeps these from drifting from the schema.
KINDS = frozenset({"rss", "api", "email", "sitemap"})
CLASSES = frozenset({"wire", "outlet", "primary", "reporter", "newsletter"})

_REQUIRED = ("name", "kind", "class", "url", "trust_score", "topics")
_OPTIONAL = ("enabled",)


class SourceConfigError(ValueError):
    """The allowlist file is malformed. The message names the offending entry."""


@dataclass(frozen=True)
class SourceSpec:
    """One allowlist entry, in the shape of a ``sources`` row."""

    name: str
    kind: str
    source_class: str
    url: str | None
    trust_score: Decimal
    topics: tuple[str, ...]
    enabled: bool = True


# ── Loading ─────────────────────────────────────────────────────────────────


def _spec(index: int, entry: Any) -> SourceSpec:
    where = f"sources[{index}]"
    if not isinstance(entry, dict):
        raise SourceConfigError(f"{where}: expected a mapping, got {type(entry).__name__}")
    if isinstance(entry.get("name"), str):
        where = f"{where} ({entry['name']})"

    missing = [key for key in _REQUIRED if key not in entry]
    if missing:
        raise SourceConfigError(f"{where}: missing {', '.join(missing)}")
    unknown = sorted(set(entry) - set(_REQUIRED) - set(_OPTIONAL))
    if unknown:
        # A typo'd ``enabeld: false`` would otherwise leave a source switched on.
        raise SourceConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")

    name = entry["name"]
    if not isinstance(name, str) or not name.strip():
        raise SourceConfigError(f"{where}: name must be a non-empty string")

    kind = entry["kind"]
    if kind not in KINDS:
        raise SourceConfigError(f"{where}: kind {kind!r} is not one of {sorted(KINDS)}")

    source_class = entry["class"]
    if source_class not in CLASSES:
        raise SourceConfigError(f"{where}: class {source_class!r} is not one of {sorted(CLASSES)}")

    url = entry["url"]
    if kind == "email":
        # Newsletters are delivered to us; there is nothing to GET.
        if url is not None:
            raise SourceConfigError(f"{where}: an email source has no url; set it to null")
    elif not isinstance(url, str) or not url.startswith("https://"):
        raise SourceConfigError(f"{where}: url must be an https:// URL, got {url!r}")

    # Through str() so the YAML float 0.8 becomes Decimal("0.8"), not its
    # binary expansion. numeric(3,2) holds two decimal places and no more.
    raw_score = entry["trust_score"]
    try:
        if isinstance(raw_score, bool):
            raise InvalidOperation
        trust_score = Decimal(str(raw_score))
    except InvalidOperation:
        raise SourceConfigError(f"{where}: trust_score {raw_score!r} is not a number") from None
    if not Decimal(0) <= trust_score <= Decimal(1) or trust_score.as_tuple().exponent < -2:
        raise SourceConfigError(
            f"{where}: trust_score {raw_score!r} must be between 0 and 1, to two places"
        )

    topics = entry["topics"]
    if (
        not isinstance(topics, list)
        or not topics
        or not all(isinstance(topic, str) and topic.strip() for topic in topics)
    ):
        raise SourceConfigError(f"{where}: topics must be a non-empty list of strings")

    enabled = entry.get("enabled", True)
    if not isinstance(enabled, bool):
        raise SourceConfigError(f"{where}: enabled must be true or false, got {enabled!r}")

    return SourceSpec(
        name=name,
        kind=kind,
        source_class=source_class,
        url=url,
        trust_score=trust_score,
        topics=tuple(topics),
        enabled=enabled,
    )


def parse_sources(document: str) -> list[SourceSpec]:
    """Validate an allowlist document. Raises :class:`SourceConfigError`."""
    loaded = yaml.safe_load(document)
    if not isinstance(loaded, dict) or not isinstance(loaded.get("sources"), list):
        raise SourceConfigError("expected a top-level 'sources:' list")

    specs = [_spec(index, entry) for index, entry in enumerate(loaded["sources"])]

    # Two entries for one feed would count it twice toward corroboration, which
    # is exactly the laundering section 3 rule 5 exists to stop.
    for field_name in ("name", "url"):
        seen: set[str] = set()
        for spec in specs:
            value = getattr(spec, field_name)
            if value is None:
                continue
            if value in seen:
                raise SourceConfigError(f"duplicate {field_name}: {value}")
            seen.add(value)

    return specs


def load_sources(path: Path = DEFAULT_PATH) -> list[SourceSpec]:
    """Read and validate the allowlist file."""
    return parse_sources(path.read_text(encoding="utf-8"))


# ── Checking ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CheckResult:
    """Whether one enabled source would give ingest something tonight."""

    spec: SourceSpec
    items: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


async def check_sources(
    specs: Sequence[SourceSpec],
    client: httpx.AsyncClient,
    *,
    retry: RetryPolicy = DEFAULT_RETRY,
    concurrency: int = MAX_CONCURRENCY,
) -> list[CheckResult]:
    """Fetch every enabled source once and report which ones yield items.

    A pass is exactly what ingest needs: a 200 whose body parses to at least one
    item. A 200 with nothing in it passes ingest's reachability test but would
    contribute nothing, so here it fails. Disabled and email sources are not
    fetched and not reported.

    The requests are unconditional — no stored ``etag`` is sent — so a 304 can
    only mean a server that answers 304 to everything, and is a failure.
    """
    results: dict[int, CheckResult] = {}
    to_fetch: list[Source] = []

    for index, spec in enumerate(specs):
        if not spec.enabled or spec.kind == "email":
            continue
        if spec.kind not in FETCHABLE_KINDS:
            # Ingest's query filters on FETCHABLE_KINDS, so this source would be
            # skipped every night without a single log line. Say so here.
            results[index] = CheckResult(
                spec, error=f"ingest does not fetch kind {spec.kind!r} yet"
            )
            continue
        assert spec.url is not None  # _spec guarantees it for every non-email kind
        to_fetch.append(Source(id=index, name=spec.name, url=spec.url))

    fetched = await fetch_all(client, to_fetch, retry=retry, concurrency=concurrency)
    for index, outcome in fetched.items():
        spec = specs[index]
        match outcome:
            case Fetched(body=body):
                count = len(parse_feed(body))
                results[index] = CheckResult(
                    spec, items=count, error=None if count else "200 but no parseable items"
                )
            case NotModified():
                results[index] = CheckResult(spec, error="304 to an unconditional request")
            case Failed(error=error):
                results[index] = CheckResult(spec, error=error)

    return [results[index] for index in sorted(results)]


def _report(results: Sequence[CheckResult]) -> str:
    width = max((len(result.spec.name) for result in results), default=0)
    lines = []
    for result in results:
        status = f"ok    {result.items:>4} items" if result.ok else f"FAIL  {result.error}"
        lines.append(f"{result.spec.name:<{width}}  {status}")
    failed = sum(not result.ok for result in results)
    lines.append(f"\n{len(results) - failed} of {len(results)} enabled sources ok")
    return "\n".join(lines)


async def _check(path: Path) -> int:
    try:
        specs = load_sources(path)
    except (OSError, SourceConfigError) as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 2

    async with new_client() as client:
        results = await check_sources(specs, client)

    print(_report(results))
    if not results:
        print("no enabled sources to check", file=sys.stderr)
        return 1
    return 0 if all(result.ok for result in results) else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m earbrief.sources")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="fetch every enabled source and report")
    check.add_argument("--config", type=Path, default=DEFAULT_PATH, help="allowlist file")
    args = parser.parse_args(argv)

    if args.command == "check":
        return anyio.run(_check, args.config)
    raise AssertionError(f"unhandled command {args.command}")  # argparse rejects others


if __name__ == "__main__":
    sys.exit(main())
