import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from aegis_mesh.main import app


@pytest.fixture
def client():
    """Create a test client with application lifespan."""

    with TestClient(app) as test_client:
        yield test_client


def test_live(client):
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_ready(client):
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_unavailable(client, monkeypatch):
    monkeypatch.setattr(app.state, "ready", False)

    assert client.get("/health/live").status_code == 200

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_invalid_config_blocks_startup(monkeypatch):
    monkeypatch.setenv("AEGIS_MAX_RETRIES", "100")

    with pytest.raises(ValidationError):
        with TestClient(app):
            pass


def test_docs(client):
    assert client.get("/docs").status_code == 200

    paths = client.get("/openapi.json").json()["paths"]

    assert "/health/live" in paths
    assert "/health/ready" in paths