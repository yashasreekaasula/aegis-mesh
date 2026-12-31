"""Cooperative supervision for a trusted Python runtime on the same host."""

import hashlib
import json
import os
import time
from http.client import HTTPConnection
from uuid import uuid4, UUID


def _post(route, payload):
    conn = HTTPConnection("127.0.0.1", 8000, timeout=8)
    try:
        conn.request(
            "POST",
            "/api/v1/agent/" + route,
            json.dumps(payload),
            {
                "Authorization": "Bearer " + os.environ["MESH_AGENT_TOKEN"],
                "Content-Type": "application/json",
            },
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Supervision request failed ({response.status})")
        return json.load(response)
    finally:
        conn.close()


def supervised_call(operation, callback, payload):
    """Pass an immutable JSON snapshot to the local callback only after a grant.

    The caller supplies the trusted function, never the server or a model. An
    exception reporting the outcome must not trigger an automatic retry.
    """
    run = uuid4().hex
    snapshot = json.dumps(payload, sort_keys=True, allow_nan=False)
    digest = hashlib.sha256(json.dumps([run, operation, snapshot]).encode()).hexdigest()
    proof = {"binding": digest}
    proposal = _post(
        "proposals", {**proof, "execution_id": run, "operation": operation}
    )
    if proposal["state"] != "pending":
        raise PermissionError("Operation blocked by policy")
    identifier = str(UUID(proposal["id"]))
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        state = _post(identifier + "/claim", proof)["state"]
        if state == "claimed":
            break
        if state != "pending":
            raise PermissionError("Review declined")
        time.sleep(1)
    else:
        raise TimeoutError("Review expired")
    try:
        result = callback(json.loads(snapshot))
    except BaseException as error:
        try:
            _post(identifier + "/outcome", {**proof, "success": False})
        except Exception:
            error.add_note("Outcome reporting failed. Reconcile before retrying.")
        raise
    try:
        _post(identifier + "/outcome", {**proof, "success": True})
    except Exception as exc:
        raise RuntimeError(
            "Callback ran. Reporting failed. Do not retry automatically."
        ) from exc
    return result
