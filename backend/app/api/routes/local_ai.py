"""Read-only diagnostics for the local PI + Ollama integration."""

from fastapi import APIRouter

from app.core.config import get_settings
from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAiHealth,
    LocalAiModelList,
)
from app.infrastructure.ai.exceptions import LocalAiError, LocalAiErrorCode
from app.infrastructure.ai.service import LocalAiIntegrationService

router = APIRouter()


def _service() -> LocalAiIntegrationService:
    config = LocalAiConfig.from_settings(get_settings())
    return LocalAiIntegrationService(config)


@router.get("/local-ai/health", response_model=LocalAiHealth, tags=["local-ai"])
def local_ai_health() -> LocalAiHealth:
    settings = get_settings()
    try:
        return _service().check_health()
    except LocalAiError as exc:
        return LocalAiHealth(
            status=ComponentStatus.UNAVAILABLE,
            ollama_status=ComponentStatus.NOT_CHECKED,
            pi_status=ComponentStatus.NOT_CHECKED,
            selected_model=settings.local_ai_model,
            selected_model_installed=False,
            error_code=exc.code,
        )


@router.get("/local-ai/models", response_model=LocalAiModelList, tags=["local-ai"])
def local_ai_models() -> LocalAiModelList:
    settings = get_settings()
    try:
        return _service().list_available_models()
    except LocalAiError as exc:
        return LocalAiModelList(
            available=False,
            selected_model=settings.local_ai_model,
            models=(),
            error_code=exc.code,
        )
    except Exception:
        return LocalAiModelList(
            available=False,
            selected_model=settings.local_ai_model,
            models=(),
            error_code=LocalAiErrorCode.CONFIGURATION_ERROR,
        )
