"""The web surface is deployable from the first commit."""

from __future__ import annotations

from fastapi.testclient import TestClient

from earbrief import __version__
from earbrief.web import create_app


def test_healthz_reports_ok_and_the_running_version() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_create_app_returns_a_fresh_instance_each_call() -> None:
    assert create_app() is not create_app()
