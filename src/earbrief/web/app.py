"""The FastAPI application.

``/healthz`` is here from the first commit because the deploy target needs
something to probe before there is anything to serve. The feed and audio routes
arrive with the stories that produce audio.
"""

from __future__ import annotations

from fastapi import FastAPI

from earbrief import __version__


def create_app() -> FastAPI:
    """Build the app.

    A factory rather than a module-level singleton so tests get a fresh
    instance and so settings can be injected once there are any.
    """
    app = FastAPI(title="earbrief", version=__version__)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app
