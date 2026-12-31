import secrets

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from aegis_mesh.main import app
from aegis_mesh.governance.access import Window


def test_auditor_cannot_submit(monkeypatch):
    key = secrets.token_hex(24)
    monkeypatch.setenv("MESH_AUDITOR_TOKEN", key)
    monkeypatch.setenv("MESH_OPERATOR_TOKEN", secrets.token_hex(24))
    with TestClient(app, headers={"Authorization": f"Bearer {key}"}) as api:
        assert api.get("/api/v1/tools").status_code == 200
        assert api.post("/api/v1/tasks", content="invalid").status_code == 403
        monkeypatch.setenv("MESH_OPERATOR_TOKEN", key)
        assert api.get("/api/v1/tools").status_code == 503


def test_limits_and_dependencies(monkeypatch):
    key = secrets.token_hex(24)
    monkeypatch.setenv("MESH_OPERATOR_TOKEN", key)
    with TestClient(app) as api:
        assert api.post("/api/v1/tasks", content="invalid").status_code == 401
        assert (
            api.post(
                "/api/v1/tasks",
                content="x" * 65537,
                headers={"authorization": "Bearer " + key},
            ).status_code
            == 413
        )
        monkeypatch.setenv("MESH_REQUIRE_DB", "1")
        monkeypatch.delenv("MESH_DATABASE_URL", raising=False)
        assert api.get("/health/ready").status_code == 503
        assert api.get("/health/live").status_code == 200


def test_window_reset():
    limit = Window()
    limit.check("submit", 1, 1)
    with pytest.raises(HTTPException) as exc:
        limit.check("submit", 1, 59)
    assert exc.value.status_code == 429
    limit.check("read", 1, 59)
    limit.check("submit", 1, 61)
