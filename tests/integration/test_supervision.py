from concurrent.futures import ThreadPoolExecutor
import os
import secrets
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from aegis_mesh import client
from aegis_mesh.database.audit import migrate, connect
from aegis_mesh.main import app
from aegis_mesh.governance import access

BASE = "/api/v1"


@pytest.fixture
def api(monkeypatch):
    if not os.getenv("TEST_PG_URL"):
        pytest.skip("requires isolated PostgreSQL")
    monkeypatch.setenv("MESH_DATABASE_URL", os.environ["TEST_PG_URL"])
    monkeypatch.setattr(access, "window", access.Window())
    monkeypatch.setenv("MESH_EXTERNAL_REVIEW", "text_stats")
    roles = {}
    for role in ("agent", "operator", "auditor"):
        token = secrets.token_hex(32)
        monkeypatch.setenv(f"MESH_{role.upper()}_TOKEN", token)
        roles[role] = {"Authorization": "Bearer " + token}
    migrate()
    with TestClient(app, headers=roles["operator"]) as http:
        yield http, roles


@pytest.mark.parametrize("approve", [True, False])
def test_hold_before_call(api, approve, monkeypatch):
    http, roles = api
    from aegis_mesh.orchestration import tasks
    from aegis_mesh.verification import checks

    calls = []
    original = tasks.execute

    def record(*args):
        calls.append(True)
        return original(*args)

    monkeypatch.setattr(tasks, "execute", record)
    monkeypatch.setattr(checks, "execute", record)
    monkeypatch.setenv("MESH_REVIEW_TOOLS", "text_stats" if approve else "")
    task = dict(
        goal="Check",
        document="private input",
        actions=[{"tool": "text_stats"}],
        require_review=not approve,
    )
    with ThreadPoolExecutor() as pool:
        future = pool.submit(http.post, BASE + "/tasks", json=task)
        for _ in range(60):
            data = http.get(BASE + "/supervision").json()
            queue = [
                c
                for c in data["checkpoints"]
                if c["state"] == "pending" and c["origin"] == "internal"
            ]
            if queue:
                break
            time.sleep(0.05)
        assert queue and not calls and not future.done()
        assert task["document"] not in str(data)
        path = BASE + "/reviews/" + queue[0]["id"]
        body = {"decision": "approved" if approve else "denied"}
        for role in ("agent", "auditor"):
            assert http.post(path, json=body, headers=roles[role]).status_code == 403
        assert http.post(path, json=body).status_code == 200
        assert http.post(path, json=body).status_code == 409
        assert future.result(timeout=5).status_code == (200 if approve else 403)
        assert len(calls) == int(approve)
        row = http.get(BASE + "/supervision").json()["checkpoints"][0]
        assert row["state"] == ("succeeded" if approve else "denied")
        assert row["method"] == "independent"
        if approve:
            assert future.result().json()["observations"][0]["check"] == "independent"


def test_grants(api):
    http, roles = api

    def post(path, body):
        return http.post(BASE + "/agent/" + path, json=body, headers=roles["agent"])

    proof = {"binding": secrets.token_hex(32)}
    proposal = dict(**proof, execution_id=uuid4().hex, operation="text_stats")
    assert (
        post("proposals", dict(proposal, operation="unlisted")).json()["state"]
        == "denied"
    )
    assert http.get(BASE + "/supervision", headers=roles["agent"]).status_code == 403
    for expired in (False, True):
        key = post("proposals", proposal).json()["id"]
        assert post(key + "/claim", proof).json()["state"] == "pending"
        assert (
            http.post(
                BASE + "/reviews/" + key, json={"decision": "approved"}
            ).status_code
            == 200
        )
        assert (
            post(key + "/claim", {"binding": secrets.token_hex(32)}).status_code == 409
        )
        if expired:
            with connect() as db:
                db.execute(
                    "UPDATE checkpoints SET expires_at=now() WHERE id=%s", (key,)
                )
        else:
            assert post(key + "/claim", proof).json()["state"] == "claimed"
            assert (
                post(key + "/outcome", dict(**proof, success=True)).status_code == 200
            )
        assert post(key + "/claim", proof).status_code == 409


def test_callback(monkeypatch):
    calls = []

    def post(route, data):
        assert "sensitive" not in str(data)
        if route == "proposals":
            return {"id": str(uuid4()), "state": "pending"}
        if route.endswith("claim"):
            return {"state": "denied"}
        raise AssertionError

    monkeypatch.setattr(client, "_post", post)
    with pytest.raises(PermissionError):
        client.supervised_call("text_stats", calls.append, ["sensitive"])
    assert not calls


def test_capacity_preserves_review_access(api, monkeypatch):
    from threading import BoundedSemaphore
    from aegis_mesh.api import tasks

    http, roles = api
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(tasks, "task_slots", slots)
    with slots:
        response = http.post(
            BASE + "/tasks",
            json={
                "goal": "Check",
                "document": "input",
                "actions": [{"tool": "text_stats"}],
            },
        )
        assert response.status_code == 429
        assert http.get(BASE + "/supervision").status_code == 200
        item = http.post(
            BASE + "/agent/proposals",
            headers=roles["agent"],
            json={
                "operation": "text_stats",
                "execution_id": uuid4().hex,
                "binding": secrets.token_hex(32),
            },
        ).json()
        assert (
            http.post(
                BASE + "/reviews/" + item["id"], json={"decision": "denied"}
            ).status_code
            == 200
        )
