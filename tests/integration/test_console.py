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


def test_follow_up_matches_pilot():
    from aegis_mesh.api.supervision import research
    import math

    pilot = research()
    follow = pilot["follow_up"]
    assert follow["wheel_sha256"] == pilot["wheel_sha256"]
    assert follow["test_n"] == pilot["split"]["test"]["n"]
    assert follow["threshold"] == pilot["threshold"]
    assert (
        follow["policies"]["adaptive"]["checks"] == follow["uniform_random"]["checks"]
    )
    for policy in [*follow["policies"].values(), *follow["ablations"].values()]:
        assert (
            policy["flagged_errors"] + policy["missed_errors"]
            == pilot["split"]["test"]["failures"]
        )
        assert policy["flagged_correct"] + policy["flagged_errors"] == policy["checks"]
        assert (
            policy["correct"]
            == pilot["policies"]["none"]["correct"]
            + policy["fixed"]
            - policy["introduced"]
        )
    assert math.isclose(pilot["test"]["brier"], follow["reliability"]["raw"]["brier"])
    e = pilot["first_test_explanation"]
    assert math.isclose(
        e["baseline"] + sum(e["contributions"].values()), e["probability"], abs_tol=1e-5
    )
