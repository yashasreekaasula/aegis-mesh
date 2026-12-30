import os
from secrets import compare_digest
from fastapi import APIRouter, HTTPException, Header, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from aegis_mesh.schemas.tasks import Task, Response, Halt
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.tools.registry import REGISTRY


class PrivateValidation(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise HTTPException(422, "invalid_request") from exc

        return handle


def operator(authorization: str | None = Header(default=None)):
    token = os.getenv("MESH_OPERATOR_TOKEN", "")
    if len(token) < 32:
        raise HTTPException(503, "operator_not_configured")
    if not authorization or not compare_digest(
        authorization.encode(), ("Bearer " + token).encode()
    ):
        raise HTTPException(401, "authentication_required")


router = APIRouter(
    prefix="/api/v1", route_class=PrivateValidation, dependencies=[Depends(operator)]
)


@router.get("/tools")
def catalog():
    return {
        name: dict(
            role=t.role, description=t.description, arguments=t.args.model_json_schema()
        )
        for name, t in REGISTRY.items()
    }


@router.post("/tasks", response_model=Response)
def tasks(task: Task):
    try:
        return run_task(task)
    except Halt as exc:
        code = {
            "permission_denied": 403,
            "audit_unavailable": 503,
            "policy_unavailable": 503,
            "step_limit": 409,
            "verification_failed": 409,
        }.get(str(exc), 422)
        raise HTTPException(code, str(exc)) from exc


@router.get("/executions")
def history():
    from aegis_mesh.database.audit import recent

    try:
        return recent()
    except Halt as exc:
        raise HTTPException(503, "audit_unavailable") from exc
