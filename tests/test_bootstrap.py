from fastapi import FastAPI
from fastapi.testclient import TestClient

from ayakodev import build_app


def test_build_app_returns_usable_fastapi_app() -> None:
    app = build_app()

    assert isinstance(app, FastAPI)
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
