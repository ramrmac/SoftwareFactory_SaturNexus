"""Service health endpoint."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.infrastructure.persistence.database import open_existing_database
from app.infrastructure.persistence.exceptions import DatabaseConnectionError

router = APIRouter()


@router.get(
    "/health",
    response_model=None,
    tags=["health"],
    summary="Check service health",
)
def get_health(request: Request) -> dict[str, str] | JSONResponse:
    """Report service health only when configured persistence is reachable."""
    settings = get_settings()
    database = getattr(request.app.state, "database", None)
    if database is None:
        try:
            database = open_existing_database()
        except DatabaseConnectionError:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unavailable",
                    "service": settings.app_name,
                    "version": settings.app_version,
                    "persistence": "unavailable",
                },
            )
        database.close()
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}
