"""Where the database lives.

One module owns the DSN so compose, Alembic, the tests and later the pipeline
all reach the same database without the string being retyped. The default
matches ``docker-compose.yml``; ``DATABASE_URL`` overrides it, which is how CI
and the deployed service point somewhere else without a code change.
"""

from __future__ import annotations

import os

DEFAULT_DATABASE_URL = "postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief"


def database_url() -> str:
    """The DSN to connect with.

    Read at call time rather than at import, so a test or a shell can set
    ``DATABASE_URL`` after this module is already loaded.
    """
    return os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
