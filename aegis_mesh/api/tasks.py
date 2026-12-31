from threading import BoundedSemaphore
from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer
from aegis_mesh.governance.access import authorize_http
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from aegis_mesh.schemas.tasks import Task, Response, Halt
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.tools.registry import REGISTRY


class PrivateValidation(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            authorize_http(request)
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise HTTPException(422, "invalid_request") from exc

        return handle


router = APIRouter(
    prefix="/api/v1",
    route_class=PrivateValidation,
    dependencies=[Depends(HTTPBearer(auto_error=False))],
)


@router.get("/tools")
def catalog():
    return {
        name: dict(
            role=t.role, description=t.description, arguments=t.args.model_json_schema()
        )
        for name, t in REGISTRY.items()
    }


# A paused synchronous run holds one worker. Leave capacity for operator
# decisions and status requests, including during a burst of submissions.
task_slots = BoundedSemaphore(12)


@router.post("/tasks", response_model=Response)
def tasks(task: Task):
    if not task_slots.acquire(blocking=False):
        raise HTTPException(429, "workflow_capacity", headers={"Retry-After": "3"})
    try:
        return run_task(task)
    except Halt as exc:
        code = {
            "permission_denied": 403,
            "audit_unavailable": 503,
            "policy_unavailable": 503,
            "step_limit": 409,
            "grant_unavailable": 409,
            "verification_failed": 409,
        }.get(str(exc), 422)
        raise HTTPException(code, str(exc)) from exc
    finally:
        task_slots.release()


@router.get("/executions")
def history():
    from aegis_mesh.database.audit import recent

    try:
        return recent()
    except Halt as exc:
        raise HTTPException(503, "audit_unavailable") from exc
