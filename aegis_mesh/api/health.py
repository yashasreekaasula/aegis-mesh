import os
import psycopg
from aegis_mesh.database.audit import connect
from aegis_mesh.schemas.tasks import Halt
from aegis_mesh.risk.operational import load_profile
from fastapi import APIRouter, Request, Response, status


router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


@router.get("/live")
async def live() -> dict[str, str]:
    """Check whether the application is running."""

    return {"status": "alive"}


@router.get(
    "/ready",
    responses={503: {"description": "Startup incomplete"}},
)
def ready(
    request: Request,
    response: Response,
) -> dict[str, str]:
    """Check whether the application is ready."""

    if not getattr(request.app.state, "ready", False):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        return {"status": "not_ready"}

    try:
        load_profile()
        if (
            "MESH_DATABASE_URL" in os.environ
            or os.getenv("MESH_REQUIRE_DB", "0") != "0"
        ):
            with connect() as db:
                db.execute("SELECT execution_id FROM executions LIMIT 0")
                db.execute("SELECT step FROM agent_traces LIMIT 0")
                db.execute("""SELECT c.id, o.org, a.revision, p.digest, v.rules,
                    f.seq, s.verification, r.decision FROM checkpoints c,
                    organizations o, connected_agents a, principals p,
                    policy_versions v, fleet_events f, spans s, review_votes r LIMIT 0""")
    except (Halt, psycopg.Error):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready"}
    return {"status": "ready"}
