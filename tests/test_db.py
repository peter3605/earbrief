"""The DSN: one place, one driver, and never printed with its password."""

from __future__ import annotations

import pytest

from earbrief.db import DEFAULT_DATABASE_URL, database_url, display_database_url


def test_the_default_is_the_compose_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database_url() == DEFAULT_DATABASE_URL


@pytest.mark.parametrize(
    "given",
    [
        # What apps-infra's create-app-db.sh writes to SSM /earbrief/DATABASE_URL.
        "postgres://earbrief:pw@db.example:5432/earbrief?sslmode=require",
        "postgresql://earbrief:pw@db.example:5432/earbrief?sslmode=require",
        "postgresql+psycopg://earbrief:pw@db.example:5432/earbrief?sslmode=require",
    ],
)
def test_a_bare_postgres_url_is_given_the_psycopg_driver(
    monkeypatch: pytest.MonkeyPatch, given: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", given)
    assert (
        database_url()
        == "postgresql+psycopg://earbrief:pw@db.example:5432/earbrief?sslmode=require"
    )


def test_the_displayed_url_hides_the_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://earbrief:s3cret@db.example:5432/earbrief")
    shown = display_database_url()
    assert "s3cret" not in shown
    assert shown == "postgresql+psycopg://earbrief:***@db.example:5432/earbrief"
