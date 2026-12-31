import os
import secrets
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from aegis_mesh.main import app
from aegis_mesh.database.audit import migrate
from aegis_mesh.governance.policy import evaluate, Policy
from pydantic import ValidationError


def test_mandatory_and_threshold():
    p = Policy(
        mode="supervise",
        operations={
            "extract": {"access": "allow", "sensitivity": 50},
            "other": {"access": "deny"},
        },
    )
    history = dict(calls=1, failures=2, denials=0)
    assert evaluate(p, "extract", history)["effect"] == "review"
    assert evaluate(p, "other", history)["effect"] == "deny"
    with pytest.raises(ValidationError):
        Policy(mode="enforce", operations={"other": {"mode": "observe"}})


@pytest.fixture
def fleet(monkeypatch):
    if not os.getenv("TEST_PG_URL"):
        pytest.skip("isolated postgres required")
    root = secrets.token_hex(32)
    monkeypatch.setenv("MESH_DATABASE_URL", os.environ["TEST_PG_URL"])
    monkeypatch.setenv("MESH_OPERATOR_TOKEN", root)
    migrate()
    migrate()
    with TestClient(app) as http:

        def api(path, data=None, key=root, expected=200):
            resp = http.request(
                "GET" if data is None else "POST",
                "/api/v2/" + path,
                headers={"authorization": "Bearer " + key},
                json=data,
            )
            assert resp.status_code == expected, (
                path,
                resp.status_code,
                resp.text[:150],
            )
            return resp.json()

        yield api


def new_org(api):
    return api(
        "organizations", dict(name="test-" + uuid4().hex, administrator="admin")
    )["token"]


def enroll(api, admin, mode="observe", **options):
    return api(
        "agents",
        dict(
            name="agent-" + uuid4().hex,
            policy=dict(mode=mode, operations={"text_stats": options}),
        ),
        admin,
    )


def test_tenants_and_scopes(fleet):
    api = fleet
    a, b = new_org(api), new_org(api)
    record = enroll(api, a)
    token = record["token"]
    identifier = record["agent"]
    route = f"agents/{identifier}/"
    api("fleet", key=token, expected=403)
    api("heartbeat", {"version": "v1"}, token)
    data = api("fleet", key=a)
    assert data["agents"][0]["online"] and token not in str(data)
    assert not api("fleet", key=b)["agents"]
    api(route + "suspend", {}, b, 404)
    api("organizations", dict(name="cross", administrator="admin"), a, 403)
    auditor = api("members", dict(role="auditor", label="viewer"), a)["token"]
    api(route + "suspend", {}, auditor, 403)
    assert not api("fleet", key=auditor)["keys"]
    new = api("keys/" + record["id"] + "/rotate", {}, a)
    api("heartbeat", {"version": "v2"}, token, 401)
    assert api("heartbeat", {"version": "v2"}, new["token"])["id"] == identifier
    api("keys/" + new["id"] + "/revoke", {}, a)
    api("heartbeat", {"version": "v2"}, new["token"], 401)


def test_policy_history_and_simulation(fleet):
    a = new_org(fleet)
    path = "agents/" + enroll(fleet, a)["agent"] + "/"
    policy = {"mode": "supervise", "operations": {"inspect": {"access": "allow"}}}
    assert (
        fleet(path + "simulate", dict(operation="inspect", policy=policy), a)["effect"]
        == "allow"
    )
    assert fleet(path + "simulate", dict(operation="inspect"), a)["effect"] == "deny"
    body = dict(policy=policy, expected_revision=1)
    assert fleet(path + "policy", body, a)["revision"] == 2
    fleet(path + "policy", body, a, 409)
    older = fleet(path + "policies", key=a)[1]["rules"]
    fleet(path + "policy", dict(policy=older, expected_revision=2), a)
    fleet(path + "suspend", {}, a)
    assert (
        fleet(path + "simulate", dict(operation="text_stats"), a)["state"] == "denied"
    )
