"""Where the database lives.

One module owns the DSN so compose, Alembic, the tests and later the pipeline
all reach the same database without the string being retyped. The default
matches ``docker-compose.yml``; ``DATABASE_URL`` overrides it, which is how CI
and the deployed service point somewhere else without a code change.
"""

from __future__ import annotations

import os

from sqlalchemy.engine import make_url

DEFAULT_DATABASE_URL = "postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief"

#: Schemes that name Postgres without naming a driver. apps-infra's
#: ``create-app-db.sh`` writes ``postgres://`` to SSM, which SQLAlchemy refuses
#: outright and would otherwise read as psycopg2, which is not installed.
_BARE_SCHEMES = ("postgres://", "postgresql://")


def database_url() -> str:
    """The DSN to connect with, always naming the psycopg (v3) driver.

    Read at call time rather than at import, so a test or a shell can set
    ``DATABASE_URL`` after this module is already loaded.
    """
    url = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    for scheme in _BARE_SCHEMES:
        if url.startswith(scheme):
            return "postgresql+psycopg://" + url[len(scheme) :]
    return url


def display_database_url() -> str:
    """:func:`database_url` with the password masked, for error messages.

    On the box every message lands in the journal, so the DSN's password must
    never be printed.
    """
    return make_url(database_url()).render_as_string(hide_password=True)
