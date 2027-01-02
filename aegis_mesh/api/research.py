"""Administrator-only cohort selection for offline research."""

import os
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import APIRouter, HTTPException
from pydantic import Field
from aegis_mesh.api.fleet import Auth, Private
from aegis_mesh.api.spans import HexID
from aegis_mesh.schemas.tasks import Strict
from aegis_mesh.evaluation.connected import dataset


router = APIRouter(prefix="/api/v2", route_class=Private, tags=["AEGIS-TRACE"])


class Cohort(Strict):
    # One stable family per trace. Repeated inputs and variants share a family.
    families: dict[HexID, Annotated[str, Field(pattern="^[a-f0-9]{64}$")]] = Field(
        min_length=1, max_length=500
    )


@router.post("/research/export")
def export(body: Cohort, s: Auth):
    s.require("admin")
    secret = os.getenv("MESH_GROUP_KEY", "")
    if len(secret) < 32:
        raise HTTPException(503, "study_key_unavailable")
    rows = s.db.execute(
        """SELECT id,trace,parent,agent,operation,revision,decision,mode,state,verification,evidence
                FROM spans WHERE org=%s AND trace=ANY(%s) ORDER BY id LIMIT 5001""",
        (s.org, [UUID(k) for k in body.families]),
    ).fetchall()
    if len(rows) > 5000:
        raise HTTPException(413, "cohort_too_large")
    if {r["trace"].hex for r in rows} != set(body.families):
        raise HTTPException(404, "unknown_trace")
    result = dataset(s.org, rows, body.families, secret)
    s.event("export_cohort_" + result["checksum"][:16], uuid4())
    return result
