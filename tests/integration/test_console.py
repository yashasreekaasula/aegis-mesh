from pathlib import Path
import secrets

from fastapi.testclient import TestClient
from aegis_mesh.main import app


def test_console_api(monkeypatch):
    token = secrets.token_hex(32)
    monkeypatch.setenv("MESH_OPERATOR_TOKEN", token)
    with TestClient(app) as api:
        assert api.get("/api/v1/research").status_code == 401
        api.headers.update({"Authorization": "Bearer " + token})
        report = api.get("/api/v1/research").json()
        assert report["split"]["test"]["n"] == 200
        assert report["policies"]["adaptive"]["checks"] == 49
        if Path("web/dist/index.html").exists():
            assert 'id="root"' in api.get("/").text
            assert api.get("/private/local.env").status_code == 404
