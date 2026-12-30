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
async def ready(
    request: Request,
    response: Response,
) -> dict[str, str]:
    """Check whether the application is ready."""

    if not getattr(request.app.state, "ready", False):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        return {"status": "not_ready"}

    return {"status": "ready"}