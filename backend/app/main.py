"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.security import LocalRequestSecurityMiddleware
from app.api.routes.agents import router as agents_router
from app.api.routes.development_workflows import router as development_workflows_router
from app.api.routes.events import router as events_router
from app.api.routes.executions import router as executions_router
from app.api.routes.factory import router as factory_router
from app.api.routes.health import router as health_router
from app.api.routes.local_ai import router as local_ai_router
from app.api.routes.projects import router as projects_router
from app.api.routes.tasks import router as tasks_router
from app.api.routes.workspace_changes import router as workspace_changes_router
from app.api.routes.workspaces import router as workspaces_router
from app.core.config import get_settings
from app.infrastructure.persistence.database import open_existing_database
from app.infrastructure.persistence.exceptions import DatabaseConnectionError

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Own one existing database connection for the application lifetime."""
    database = None
    try:
        database = open_existing_database()
    except DatabaseConnectionError as exc:
        application.state.persistence_error = exc
        logger.error("Factory persistence is unavailable during startup", exc_info=exc)
    application.state.database = database
    try:
        yield
    finally:
        application.state.database = None
        application.state.persistence_error = None
        if database is not None:
            database.close()

settings = get_settings()
is_development = settings.environment.lower() == "development"

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url="/docs" if is_development else None,
    redoc_url="/redoc" if is_development else None,
    openapi_url="/openapi.json" if is_development else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Accept", "Content-Type", "X-Correlation-ID", "X-Causation-ID"],
)
app.add_middleware(
    LocalRequestSecurityMiddleware,
    trusted_origins=settings.cors_origin_list,
)


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
    """Return a stable generic response without leaking internal exception details."""
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Do not echo rejected configuration values from Agent Manager requests."""
    if request.url.path.startswith(f"{settings.api_v1_prefix}/agents"):
        errors = [
            {key: error[key] for key in ("type", "loc", "msg") if key in error}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


app.include_router(health_router, prefix=settings.api_v1_prefix)
app.include_router(local_ai_router, prefix=settings.api_v1_prefix)
app.include_router(factory_router, prefix=f"{settings.api_v1_prefix}/factory", tags=["factory"])
app.include_router(events_router, prefix=f"{settings.api_v1_prefix}/events", tags=["events"])
app.include_router(projects_router, prefix=f"{settings.api_v1_prefix}/projects", tags=["projects"])
app.include_router(tasks_router, prefix=settings.api_v1_prefix, tags=["tasks"])
app.include_router(executions_router, prefix=settings.api_v1_prefix, tags=["executions"])
app.include_router(workspaces_router, prefix=settings.api_v1_prefix, tags=["workspaces"])
app.include_router(workspace_changes_router, prefix=settings.api_v1_prefix, tags=["workspace-changes"])
app.include_router(agents_router, prefix=settings.api_v1_prefix, tags=["agents"])
app.include_router(development_workflows_router, prefix=settings.api_v1_prefix, tags=["development-workflows"])
