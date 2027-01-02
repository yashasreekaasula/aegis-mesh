"""Distinct credentials for reviewers and agents. Agents never receive the operator secret."""

from pathlib import Path
import json
from typing import Annotated, Literal
from uuid import UUID
from fastapi import HTTPException, Request
from pydantic import Field
from aegis_mesh.api.tasks import router
from aegis_mesh.database.audit import recent
from aegis_mesh.governance import gate
from aegis_mesh.schemas.tasks import Strict, Halt
from aegis_mesh.tools.registry import REGISTRY


class Decision(Strict):
    decision: Literal["approved", "denied"]


class Bound(Strict):
    binding: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Proposal(Bound):
    execution_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    operation: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.-]{0,62}$")]


class Outcome(Bound):
    success: bool


def guarded(fn, *args):
    try:
        return fn(*args)
    except Halt as exc:
        status = {
            "audit_unavailable": 503,
            "policy_unavailable": 503,
            "permission_denied": 403,
        }.get(str(exc), 409)
        raise HTTPException(status, str(exc)) from exc


@router.get("/supervision")
def snapshot(request: Request):
    return {
        **guarded(gate.overview),
        "role": request.state.identity,
        "tools": {name: spec.role for name, spec in REGISTRY.items()},
        "executions": guarded(recent, 100),
    }


@router.post("/reviews/{identifier}")
def decision(identifier: UUID, payload: Decision):
    return guarded(gate.decide, identifier, payload.decision)


@router.post("/agent/proposals")
def propose(payload: Proposal):
    return guarded(
        gate.propose,
        UUID(payload.execution_id),
        "external",
        payload.operation,
        payload.binding,
    )


@router.post("/agent/{identifier}/claim")
def claim(identifier: UUID, payload: Bound):
    return {"state": guarded(gate.claim, identifier, payload.binding)}


@router.post("/agent/{identifier}/outcome")
def finish(identifier: UUID, payload: Outcome):
    return guarded(gate.finish, identifier, payload.binding, payload.success)


@router.get("/research")
def research():
    path = Path(__file__).resolve().parents[2] / "reports/selection.json"
    return {
        **json.loads(path.read_text()),
        "follow_up": json.loads(path.with_name("robustness.json").read_text()),
    }
