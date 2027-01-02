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
            if expected is None:
                return resp.status_code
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


def start(api, key, op="text_stats", **kwargs):
    data = dict(
        id=uuid4().hex, trace=uuid4().hex, binding=secrets.token_hex(32), operation=op
    )
    data.update(kwargs)
    return data, api("runs", data, key)


def test_observation_and_independent_review(fleet):
    admin = new_org(fleet)
    other = new_org(fleet)
    key = enroll(fleet, admin, access="deny", verification="independent")["token"]
    data, row = start(fleet, key)
    assert row["state"] == "observing" and row["decision"]["effect"] == "deny"
    path = "runs/" + data["id"] + "/"
    finish = dict(
        binding=data["binding"], usage=dict(milliseconds=3, success=True, tokens=0)
    )
    for _ in range(2):
        assert (
            fleet(path + "finish", finish, key)["verification"]
            == "VERIFIER_UNAVAILABLE"
        )
    verify = dict(result="PASSED", evidence=secrets.token_hex(32))
    fleet(path + "verify", verify, key, 403)
    verifier = fleet("members", dict(role="verifier", label="attestor"), admin)["token"]
    assert fleet(path + "verify", verify, verifier)["verification"] == "PASSED"
    fleet(path + "verify", verify, verifier, 409)
    assert data["binding"] not in str(fleet("fleet", key=admin))
    assert not fleet("fleet", key=other)["spans"]
    start(fleet, key, trace=data["trace"], parent=data["id"])
    fleet(
        "runs",
        dict(data, id=uuid4().hex, parent=data["id"]),
        enroll(fleet, other)["token"],
        409,
    )


def test_two_reviewers_and_idempotent_claim(fleet):
    from concurrent.futures import ThreadPoolExecutor

    a = new_org(fleet)
    key = enroll(fleet, a, "supervise", reviewers=2)["token"]
    review = fleet("members", dict(label="review", role="reviewer"), a)["token"]
    data, row = start(fleet, key)
    assert fleet("runs", data, key)["state"] == "pending"
    fleet("runs", dict(data, binding=secrets.token_hex(32)), key, 409)
    path = "runs/" + data["id"] + "/"
    vote = dict(decision="approve", reason="Checked")
    fleet(path + "review", vote, key, 403)
    assert fleet(path + "review", vote, a)["state"] == "pending"
    fleet(path + "review", vote, a, 409)
    assert fleet(path + "review", vote, review)["state"] == "authorized"
    fleet(path + "claim", {"binding": secrets.token_hex(32)}, key, 403)

    def claim(_):
        return fleet(path + "claim", {"binding": data["binding"]}, key, None)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(claim, range(2))) == [200, 409]


def test_enforced_gateway_and_suspension(fleet):
    import json
    import hashlib

    a = new_org(fleet)
    reg = enroll(fleet, a, "enforce", access="allow")
    key = reg["token"]
    identifier = uuid4().hex
    payload = dict(document="  private document", arguments={})
    raw = json.dumps(
        [identifier, "text_stats", payload], sort_keys=True, separators=(",", ":")
    )
    proof = hashlib.sha256(raw.encode()).hexdigest()
    data, row = start(fleet, key, id=identifier, binding=proof)
    path = "runs/" + identifier + "/"
    fleet(path + "claim", dict(binding=proof), key, 403)
    fleet(path + "execute", dict(payload, document="changed"), key, 403)
    ok = fleet(path + "execute", payload, key)
    assert ok["verification"] == "PASSED" and ok["output"]["characters"] == len(
        payload["document"]
    )
    fleet(path + "execute", payload, key, 409)
    assert "private document" not in str(fleet("fleet", key=a))
    assert start(fleet, key, "unlisted")[1]["state"] == "denied"
    data, row = start(fleet, key)
    fleet("agents/" + reg["agent"] + "/suspend", {}, a)
    assert fleet("runs", data, key)["state"] == "cancelled"
    assert start(fleet, key)[1]["state"] == "denied"


def test_research_cohort_selection(fleet, monkeypatch):
    from aegis_mesh.evaluation.connected import FEATURES

    a = new_org(fleet)
    b = new_org(fleet)
    key = enroll(
        fleet,
        a,
        "observe",
        access="allow",
        verification="independent",
        contract={"kind": "exact"},
    )["token"]
    judge = fleet("members", dict(role="verifier", label="validator"), a)["token"]
    groups = {}
    for result in ("PASSED", "FAILED", None):
        data, run = start(fleet, key)
        groups[data["trace"]] = "c" * 64
        path = "runs/" + data["id"]
        fleet(
            path + "/finish",
            dict(
                binding=data["binding"],
                usage=dict(milliseconds=2, success=True, tokens=123),
            ),
            key,
        )
        if result:
            fleet(
                path + "/verify",
                dict(
                    evidence=secrets.token_hex(32),
                    result=result,
                    contract={"kind": "exact"},
                ),
                judge,
            )
    body = {"families": groups}
    path = "research/export"
    monkeypatch.delenv("MESH_GROUP_KEY", raising=False)
    fleet(path, body, a, 503)
    monkeypatch.setenv("MESH_GROUP_KEY", secrets.token_hex(32))
    fleet(path, body, b, 404)
    fleet(path, body, key, 403)
    first = fleet(path, body, a)
    assert first == fleet(path, body, a)
    assert first["excluded"] == {"unresolved": 1}
    rows = first["samples"]
    assert sorted(row["failed"] for row in rows) == [0, 1]
    assert (
        rows[0]["group"] == rows[1]["group"]
        and rows[0]["partition"] == rows[1]["partition"]
    )
    assert set(rows[0]["context"]) == set(FEATURES)
    assert not any(trace in str(first) for trace in groups)
    assert not any(
        k in str(first)
        for k in ("text_stats", "milliseconds", "tokens", "evidence", "binding")
    )
