"""Cross-runtime trace lifecycle. Execution, review and evidence are separate facts."""

import hashlib
import json
import time
from typing import Annotated, Literal
from uuid import UUID
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field, JsonValue
from aegis_mesh.api.fleet import Auth, router
from aegis_mesh.governance.policy import Name, Contract
from aegis_mesh.schemas.tasks import Action, Halt, Strict
from aegis_mesh.tools.registry import REGISTRY, execute
from aegis_mesh.verification.checks import verify

Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
HexID = Annotated[str, Field(pattern="^[a-f0-9]{32}$")]


class Proof(Strict):
    binding: Digest


class Start(Proof):
    id: HexID
    trace: HexID
    parent: HexID | None = None
    operation: Name
    passive: bool = False


class Usage(Strict):
    milliseconds: float = Field(ge=0, le=604800000, allow_inf_nan=False)
    tokens: int | None = Field(default=None, ge=0, le=10**10)
    cost_micros: int | None = Field(default=None, ge=0, le=10**12)
    success: bool


class Finish(Proof):
    usage: Usage


class Vote(Strict):
    decision: Literal["approve", "reject"]
    reason: Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9 ._-]{1,95}$")]


class Evidence(Strict):
    contract: Contract | None = None
    result: Literal[
        "PASSED",
        "FAILED",
        "INCONCLUSIVE",
        "VERIFIER_UNAVAILABLE",
        "REQUIRES_HUMAN_REVIEW",
    ]
    evidence: Digest


class Invocation(Strict):
    # Preserve whitespace in source documents. Exact inputs bind the grant.
    model_config = {"str_strip_whitespace": False}
    document: str = Field(min_length=1, max_length=12000)
    arguments: dict[str, JsonValue] = Field(default_factory=dict, max_length=8)


def detail(s, key, *, own=False):
    row = s.db.execute(
        """SELECT *,expires_at<=clock_timestamp() AS expired
    FROM spans WHERE org=%s AND id=%s FOR UPDATE""",
        (s.org, key),
    ).fetchone()
    if not row or (own and row["agent"] != s.agent):
        raise HTTPException(404, "unknown_span")
    if row["expired"] and row["state"] in {"pending", "authorized"}:
        row["state"] = "expired"
        s.db.execute(
            "UPDATE spans SET state='expired',ended_at=expires_at WHERE org=%s AND id=%s",
            (s.org, key),
        )
        s.event("expired", key)
    return row


def summary(row):
    return {
        k: row[k]
        for k in (
            "id",
            "trace",
            "state",
            "mode",
            "decision",
            "expires_at",
            "verification",
        )
    }


@router.post("/runs")
def begin(body: Start, s: Auth):
    s.require("agent")
    a = s.get_agent(s.agent)
    key, trace = UUID(body.id), UUID(body.trace)
    parent = UUID(body.parent) if body.parent else None
    if not trace.int or not key.int or key == parent:
        raise HTTPException(422, "invalid_trace")
    if s.db.execute(
        "SELECT 1 FROM spans WHERE org=%s AND id=%s", (s.org, key)
    ).fetchone():
        row = detail(s, key, own=True)
        if (row["binding"], row["trace"], row["parent"], row["operation"]) != (
            body.binding,
            trace,
            parent,
            body.operation,
        ):
            raise HTTPException(409, "idempotency_conflict")
        return summary(row)
    if (
        parent
        and not s.db.execute(
            "SELECT 1 FROM spans WHERE org=%s AND trace=%s AND id=%s",
            (s.org, trace, parent),
        ).fetchone()
    ):
        raise HTTPException(409, "unlinked_parent")
    decision = s.assess(a, body.operation)
    if body.passive and decision["mode"] != "observe":
        decision.update(state="denied", effect="deny")
        decision["reasons"].append("passive_client_mismatch")
    if decision["mode"] == "enforce" and body.operation not in REGISTRY:
        decision.update(state="denied", effect="deny")
        decision["reasons"].append("gateway_unavailable")
    row = s.db.execute(
        """INSERT INTO spans(org,id,agent,trace,parent,operation,revision,version,binding,mode,state,decision,ended_at)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() END) RETURNING *""",
        (
            s.org,
            key,
            s.agent,
            trace,
            parent,
            body.operation,
            a["revision"],
            a["version"],
            body.binding,
            decision["mode"],
            decision["state"],
            Jsonb(decision),
            decision["state"] == "denied",
        ),
    ).fetchone()
    s.db.execute(
        "UPDATE connected_agents SET last_seen=now() WHERE org=%s AND id=%s",
        (s.org, s.agent),
    )
    s.event("start_" + row["state"], key)
    return summary(row)


@router.post("/runs/{key}/review")
def vote(key: UUID, body: Vote, s: Auth):
    s.require("admin", "reviewer")
    row = detail(s, key)
    if row["state"] != "pending":
        raise HTTPException(409, "review_closed")
    s.db.execute(
        "INSERT INTO review_votes(org,span,actor,decision,reason) VALUES(%s,%s,%s,%s,%s)",
        (s.org, key, s.actor, body.decision, body.reason),
    )
    n = s.db.execute(
        "SELECT count(*) n FROM review_votes WHERE org=%s AND span=%s", (s.org, key)
    ).fetchone()["n"]
    state = (
        "denied"
        if body.decision == "reject"
        else "authorized"
        if n >= row["decision"]["required"]
        else "pending"
    )
    row = s.db.execute(
        """UPDATE spans SET state=%s,ended_at=CASE WHEN %s THEN now() END
                 WHERE org=%s AND id=%s AND expires_at>clock_timestamp() RETURNING *""",
        (state, state == "denied", s.org, key),
    ).fetchone()
    if not row:
        raise HTTPException(409, "review_expired")
    s.event(body.decision, key)
    return summary(row)


def acquire(s, key, binding, gateway):
    a = s.get_agent(s.agent)
    row = detail(s, key, own=True)
    if binding != row["binding"] or (row["mode"] == "enforce") != gateway:
        raise HTTPException(403, "wrong_boundary_or_input")
    if a["suspended"] or row["revision"] != a["revision"]:
        raise HTTPException(409, "authorization_invalidated")
    if row["state"] in {"pending", "denied", "expired", "cancelled"}:
        return row
    row = s.db.execute(
        """UPDATE spans SET state='running',claimed_at=clock_timestamp()
        WHERE org=%s AND id=%s AND state='authorized' AND expires_at>clock_timestamp() RETURNING *""",
        (s.org, key),
    ).fetchone()
    if not row:
        raise HTTPException(409, "grant_not_available")
    s.event("claim", key)
    return row


@router.post("/runs/{key}/claim")
def claim(key: UUID, body: Proof, s: Auth):
    s.require("agent")
    return summary(acquire(s, key, body.binding, False))


def finish(s, row, usage, status):
    key = row["id"]
    state = "succeeded" if usage.success else "failed"
    row = s.db.execute(
        """UPDATE spans SET state=%s,ended_at=clock_timestamp(),outcome=%s,verification=%s
                     WHERE org=%s AND id=%s RETURNING *""",
        (state, Jsonb(usage.model_dump()), status, s.org, key),
    ).fetchone()
    s.event(state, key)
    return summary(row)


@router.post("/runs/{key}/finish")
def complete(key: UUID, body: Finish, s: Auth):
    s.require("agent")
    row = detail(s, key, own=True)
    if row["mode"] == "enforce" or row["binding"] != body.binding:
        raise HTTPException(403, "wrong_boundary_or_input")
    if row["outcome"] == body.usage.model_dump():
        return summary(row)
    if row["state"] not in {"running", "observing"}:
        raise HTTPException(409, "unexpected_outcome")
    check = {
        "none": "INCONCLUSIVE",
        "human": "REQUIRES_HUMAN_REVIEW",
        "independent": "VERIFIER_UNAVAILABLE",
    }
    return finish(s, row, body.usage, check[row["decision"]["verification"]])


@router.post("/runs/{key}/contract")
def comparison_contract(key: UUID, s: Auth):
    s.require("verifier")
    row = detail(s, key)
    contract = row["decision"].get("contract")
    if not contract or not row["outcome"] or row["evidence"]:
        raise HTTPException(409, "comparison_unavailable")
    return dict(
        run_id=key,
        org=s.org,
        agent=row["agent"],
        operation=row["operation"],
        revision=row["revision"],
        contract=contract,
    )


@router.post("/runs/{key}/verify")
def attest(key: UUID, body: Evidence, s: Auth):
    s.require("verifier")
    row = detail(s, key)
    provided = body.contract.model_dump() if body.contract else None
    if provided != row["decision"].get("contract"):
        raise HTTPException(409, "wrong_verification_contract")
    if row["mode"] == "enforce" or not row["outcome"] or row["evidence"]:
        raise HTTPException(409, "verification_closed")
    if body.result == "VERIFIER_UNAVAILABLE":
        s.event("verifier_unavailable", key)
        return {"verification": body.result}
    s.db.execute(
        "UPDATE spans SET verification=%s,evidence=%s WHERE org=%s AND id=%s",
        (body.result, body.evidence, s.org, key),
    )
    s.event("attest_" + body.result, key)
    return {"verification": body.result}


@router.post("/runs/{key}/execute")
def gateway(key: UUID, body: Invocation, s: Auth):
    """Only the server owns these bounded, side-effect-free operations."""
    s.require("agent")
    # Lock in the same order as suspension/policy edits.
    s.get_agent(s.agent)
    spec = detail(s, key, own=True)
    name = spec["operation"]
    raw = json.dumps(
        [key.hex, name, body.model_dump()],
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )
    row = acquire(s, key, hashlib.sha256(raw.encode()).hexdigest(), True)
    if row["state"] != "running":
        return summary(row)
    then = time.perf_counter()
    role = REGISTRY[name].role
    status = "INCONCLUSIVE"
    output = None
    success = False
    try:
        action = Action(tool=name, arguments=body.arguments)
        output = execute(role, action, body.document)
        success = True
        verify(role, action, body.document, output, "independent")
        status = "PASSED"
    except Halt as error:
        if success:
            status = (
                "VERIFIER_UNAVAILABLE" if str(error) == "verifier_missing" else "FAILED"
            )
        output = None
    elapsed = (time.perf_counter() - then) * 1000
    result = finish(s, row, Usage(success=success, milliseconds=elapsed), status)
    result["output"] = output
    return result
