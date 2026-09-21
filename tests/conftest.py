from __future__ import annotations

import pytest


@pytest.fixture
def anyio_backend() -> str:
    # One backend is enough; the app only ever runs on asyncio.
    return "asyncio"
