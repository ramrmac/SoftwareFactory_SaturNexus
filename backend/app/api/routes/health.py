"""Service health endpoint."""

from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter()


@router.get("/health", tags=["health"], summary="Check service health")
def get_health() -> dict[str, str]:
    """Return process health without contacting persistence or external services."""
    settings = get_settings()
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}
