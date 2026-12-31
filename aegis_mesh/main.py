from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from aegis_mesh.api.health import router
from aegis_mesh.api.supervision import router as tasks_router
from aegis_mesh.core.observability import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown."""

    app.state.ready = False

    configure_logging()

    app.state.ready = True

    try:
        yield

    finally:
        app.state.ready = False


app = FastAPI(
    title="AEGIS-MESH",
    description=(
        "Adaptive, Explainable and Risk-Aware "
        "Multi-Agent Governance Platform"
    ),
    version="0.1.0",
    lifespan=lifespan,
)


app.include_router(router)
app.include_router(tasks_router)
