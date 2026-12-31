"""A checkpoint is single-use. Only the requesting runtime can claim an external grant."""

import os
import re
import time
from contextlib import contextmanager
from uuid import uuid4
from collections.abc import Iterator

import psycopg
from aegis_mesh.database.audit import connect
from aegis_mesh.schemas.tasks import Halt


@contextmanager
def session() -> Iterator:
    try:
        with connect() as db:
            yield db
    except psycopg.Error as exc:
        raise Halt("audit_unavailable") from exc


def rules(key):
    raw = os.getenv(key, "").strip()
    if not raw:
        return set()
    names = {name.strip() for name in raw.split(",")}
    if not all(re.fullmatch(r"[a-z][a-z0-9_.-]{0,62}", name) for name in names):
        raise Halt("policy_unavailable")
    return names


def expire(db):
    db.execute("""UPDATE checkpoints SET state='expired' WHERE state IN ('pending','approved')
                  AND expires_at<=clock_timestamp()""")


def propose(
    execution_id,
    agent,
    operation,
    binding,
    *,
    origin="external",
    meta=None,
    requested=False,
):
    if meta is None:
        meta = {}
    identifier = uuid4()
    state = "pending"
    if origin == "external":
        if operation not in rules("MESH_EXTERNAL_REVIEW"):
            state, reason = "denied", "outside_allowlist"
        else:
            reason = "external_operation"
    elif operation in rules("MESH_REVIEW_TOOLS"):
        reason = "protected_tool"
    elif meta.get("risk", 0) >= 0.85:
        reason = "risk_threshold"
    elif requested:
        reason = "requested_review"
    else:
        return None
    if origin == "internal":
        # A grant covers one invocation only. Never replay a reviewed action.
        meta["check"] = "independent"
    with session() as db:
        return db.execute(
            """INSERT INTO checkpoints
            (id,execution_id,agent,operation,binding,origin,state,reason,risk,input_chars,method)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            RETURNING id,state,reason,expires_at""",
            (
                identifier,
                execution_id,
                agent,
                operation,
                binding,
                origin,
                state,
                reason,
                meta.get("risk"),
                meta.get("input_chars"),
                meta.get("check"),
            ),
        ).fetchone()


def decide(identifier, decision):
    if decision not in ("approved", "denied"):
        raise Halt("invalid_decision")
    with session() as db:
        row = db.execute(
            """UPDATE checkpoints SET state=%s,decided_at=clock_timestamp()
           WHERE id=%s AND state='pending' AND expires_at>clock_timestamp()
           RETURNING id,state""",
            (decision, identifier),
        ).fetchone()
        if not row:
            raise Halt("decision_unavailable")
        return row


def claim(identifier, binding, origin="external"):
    with session() as db:
        row = db.execute(
            """SELECT state,operation FROM checkpoints WHERE id=%s AND binding=%s
            AND origin=%s AND expires_at>clock_timestamp()""",
            (identifier, binding, origin),
        ).fetchone()
        if not row:
            raise Halt("grant_unavailable")
        if row["state"] == "pending":
            return "pending"
        if row["state"] == "denied":
            return "denied"
        if origin == "external" and row["operation"] not in rules(
            "MESH_EXTERNAL_REVIEW"
        ):
            raise Halt("permission_denied")
        got = db.execute(
            """UPDATE checkpoints SET state='claimed',claimed_at=clock_timestamp()
            WHERE id=%s AND binding=%s AND origin=%s AND state='approved'
            AND expires_at>clock_timestamp() RETURNING id""",
            (identifier, binding, origin),
        ).fetchone()
        if not got:
            raise Halt("grant_unavailable")
    return "claimed"


def finish(identifier, binding, success, origin="external"):
    with session() as db:
        row = db.execute(
            """UPDATE checkpoints SET state=%s,finished_at=clock_timestamp()
            WHERE id=%s AND state='claimed' AND binding=%s AND origin=%s RETURNING state""",
            ("succeeded" if success else "failed", identifier, binding, origin),
        ).fetchone()
        if not row:
            raise Halt("grant_unavailable")
        return row


@contextmanager
def before_execution(run_id, role, action, meta, requested=False):
    # Only a server-held nonce can release this specific in-memory call.
    binding = uuid4().hex
    row = propose(
        run_id,
        role,
        action.tool,
        binding,
        origin="internal",
        meta=meta,
        requested=requested,
    )
    if row is None:
        yield
        return
    meta["checkpoint_id"] = str(row["id"])
    meta["review_reason"] = row["reason"]
    started = time.monotonic()
    while True:
        state = claim(row["id"], binding, "internal")
        if state != "pending":
            break
        time.sleep(1)
    meta["review_ms"] = round((time.monotonic() - started) * 1000, 2)
    if state != "claimed":
        raise Halt("permission_denied")
    success = False
    try:
        yield
        success = True
    finally:
        finish(row["id"], binding, success, "internal")


def overview():
    with session() as db:
        expire(db)
        rows = db.execute("""SELECT id, execution_id,agent,operation,origin,state,created_at,
            expires_at,decided_at,claimed_at,finished_at,reason,risk,input_chars,method
            FROM checkpoints ORDER BY (state='pending') DESC, created_at DESC LIMIT 200""").fetchall()
    return {
        "checkpoints": rows,
        "protected": sorted(rules("MESH_REVIEW_TOOLS")),
        "external": sorted(rules("MESH_EXTERNAL_REVIEW")),
    }
