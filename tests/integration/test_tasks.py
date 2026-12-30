import json
from secrets import token_hex
import pytest
from fastapi.testclient import TestClient
from aegis_mesh.main import app
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.schemas.tasks import Task, Halt
from aegis_mesh.verification.checks import verify


def payload():
    return {
        "goal": "Summarize the input vector",
        "document": json.dumps({"values": list(range(12))}),
        "actions": [
            {"tool": "json_field", "arguments": {"key": "values"}},
            {"tool": "integer_stats", "source": "previous"},
        ],
    }


@pytest.fixture
def api(monkeypatch):
    key = token_hex(24)
    monkeypatch.setenv("MESH_OPERATOR_TOKEN", key)
    with TestClient(app, headers={"Authorization": "Bearer " + key}) as client:
        yield client


def test_pipeline(api):
    assert api.get("/api/v1/tools").status_code == 200
    res = api.post("/api/v1/tasks", json=payload())
    assert res.status_code == 200, res.text
    obj = res.json()
    assert obj["steps"] == 7 and obj["model_calls"] == 0
    assert obj["observations"][1]["result"]["total"] == 66


def test_deny(api, monkeypatch):
    url = "/api/v1/tasks"
    assert (
        api.post(url, json=payload(), headers={"Authorization": "invalid"}).status_code
        == 401
    )
    assert (
        api.post(url, json={**payload(), "actions": [{"tool": "shell"}]}).status_code
        == 403
    )
    r = api.post(url, json={**payload(), "verified": "private-value"})
    assert r.status_code == 422 and "private-value" not in r.text
    monkeypatch.delenv("MESH_OPERATOR_TOKEN")
    assert api.post(url, json=payload()).status_code == 503


def test_trace():
    rows = []
    task = Task(**payload())
    res = run_task(task, sink=rows.append)
    assert all(e["execution_id"] == str(res.execution_id) for e in rows)
    assert [e["step"] for e in rows] == list(range(1, 8))
    assert "values" not in json.dumps(rows)
    with pytest.raises(Halt, match="verification_failed"):
        verify("execution", task.actions[0], task.document, None, "independent")


def test_fail_closed(monkeypatch):
    with pytest.raises(Halt, match="policy_unavailable"):
        run_task(Task(**payload()), policy=lambda _: None)
    monkeypatch.setenv("AEGIS_MAX_WORKFLOW_STEPS", "6")
    with pytest.raises(Halt, match="step_limit"):
        run_task(Task(**payload()))
