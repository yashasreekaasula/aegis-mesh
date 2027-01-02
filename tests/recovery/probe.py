"""Local fixtures for drill.sh. Each phase runs in a new process."""

import json
import os
from pathlib import Path
import secrets
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
from aegis_mesh.main import app
from aegis_mesh.database.audit import migrate


def check(phase, root):
    if (
        not root.startswith("/tmp/mesh-drill.")
        or os.environ["MESH_DATABASE_URL"]
        != f"host=127.0.0.1 dbname=postgres user=drill port={os.environ['PGPORT']}"
    ):
        raise RuntimeError("Launch through the disposable drill")
    private = Path(root) / "test.json"
    with TestClient(app) as api:

        def call(path, payload=None, *, key=None, status=200):
            res = api.request(
                "GET" if payload is None else "POST",
                "/api/v2/" + path,
                json=payload,
                headers={
                    "Authorization": "Bearer "
                    + (key or os.environ["MESH_OPERATOR_TOKEN"])
                },
            )
            if res.status_code != status:
                raise RuntimeError(
                    f"{path} returned {res.status_code}, expected {status}"
                )
            return res.json()

        if phase == "pending":
            assert api.get("/health/ready").status_code == 503
            migrate()
            assert api.get("/health/ready").status_code == 200
            registration = call(
                "agents",
                {
                    "name": "drill",
                    "policy": {
                        "mode": "supervise",
                        "operations": {"inspect": {"access": "review"}},
                    },
                },
            )
            agent = registration["token"]
            proposal = dict(
                operation="inspect",
                binding=secrets.token_hex(32),
                trace=uuid4().hex,
                id=uuid4().hex,
            )
            row = call("runs", proposal, key=agent)
            assert row["state"] == "pending"
            private.write_text(json.dumps([agent, proposal]))
            print("Pending checkpoint recorded.")
            return
        agent, proposal = json.loads(private.read_text())
        path = "runs/" + proposal["id"] + "/"
        proof = dict(binding=proposal["binding"])
        if phase == "offline":
            call(path + "claim", proof, key=agent, status=503)
            assert api.get("/health/ready").status_code == 503
            print("Database outage blocked authorization and readiness.")
            return
        migrate()
        if phase == "claim":
            assert call("runs", proposal, key=agent)["state"] == "pending"
            call(
                path + "review",
                dict(decision="approve", reason="Disposable recovery drill"),
            )
            assert call(path + "claim", proof, key=agent)["state"] == "running"
            call(
                path + "finish",
                dict(**proof, usage={"success": True, "milliseconds": 1}),
                key=agent,
            )
            print(
                "Fresh application and restarted database resumed a pending v2 proposal."
            )
            return
        if phase != "restored":
            raise RuntimeError("unknown phase")
        fleet = call("fleet")
        assert len(fleet["spans"]) == 1
        row = fleet["spans"][0]
        assert row["state"] == "succeeded" and row["verification"] == "INCONCLUSIVE"
        assert len(row["votes"]) == 1 and row["votes"][0]["decision"] == "approve"
        assert sum(e["action"] == "claim" for e in fleet["events"]) == 1
        call(path + "claim", proof, key=agent, status=409)
        print("Restored vote, audit history and outcome. Consumed grant rejected.")


if __name__ == "__main__":
    check(*sys.argv[1:])
