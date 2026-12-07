"""Local, task-scoped execution API; it offers no arbitrary prompt endpoint."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.api.security import host_header_error, loopback_peer_error
from app.core.config import get_settings
from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.service import LocalAiIntegrationService
from app.infrastructure.persistence.database import Database
from app.modules.execution_manager.contracts import (
    AuthorizationRequest,
    AuthorizationResponse,
    ExecutionPage,
    ExecutionResponse,
    HumanReviewRequest,
    TextExecutionRequest,
)
from app.modules.execution_manager.exceptions import (
    ExecutionConflictError,
    ExecutionNotFoundError,
    ExecutionPolicyError,
    ExecutionValidationError,
)
from app.modules.execution_manager.service import ExecutionManager
from app.modules.orchestrator.service import Orchestrator
from app.modules.task_manager.exceptions import TaskManagerError, TaskNotFoundError
from app.modules.workspace_manager.exceptions import (
    WorkspaceConflictError,
    WorkspaceNotFoundError,
)

router = APIRouter()
_adapter = LocalAiIntegrationService(LocalAiConfig.from_settings(get_settings()))
_orchestrator = Orchestrator(ExecutionManager(_adapter))


def require_loopback_client(request: Request) -> None:
    """Require a loopback peer and an explicitly allowed local Host authority."""
    rejection = loopback_peer_error(request.scope) or host_header_error(request.scope)
    if rejection is not None:
        status_code, detail = rejection
        raise HTTPException(status_code=status_code, detail=detail)


def _handle_error(exc: Exception) -> None:
    if isinstance(exc, (ExecutionNotFoundError, TaskNotFoundError, WorkspaceNotFoundError)):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, ExecutionPolicyError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, ExecutionValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, (ExecutionConflictError, WorkspaceConflictError)):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, IntegrityError):
        raise HTTPException(status_code=409, detail="Execution conflict") from exc
    if isinstance(exc, TaskManagerError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="Execution persistence is unavailable") from exc
    raise exc


@router.post(
    "/tasks/{task_id}/authorize-execution",
    response_model=AuthorizationResponse,
    status_code=status.HTTP_201_CREATED,
)
def authorize_execution(
    task_id: UUID,
    request: AuthorizationRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AuthorizationResponse:
    try:
        return _orchestrator.authorize(database, task_id, request, correlation_id=correlation_id)
    except Exception as exc:
        _handle_error(exc)


@router.post("/executions/{execution_id}/run", response_model=ExecutionResponse)
def run_execution(
    execution_id: UUID,
    request: TextExecutionRequest,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> ExecutionResponse:
    try:
        return _orchestrator.execute(database, execution_id, request)
    except Exception as exc:
        _handle_error(exc)


@router.get("/executions/{execution_id}", response_model=ExecutionResponse)
def get_execution(
    execution_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> ExecutionResponse:
    try:
        return _orchestrator.get_execution(database, execution_id)
    except Exception as exc:
        _handle_error(exc)


@router.get("/tasks/{task_id}/executions", response_model=ExecutionPage)
def list_task_executions(
    task_id: UUID,
    database: Database = Depends(get_existing_database),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    _local: None = Depends(require_loopback_client),
) -> ExecutionPage:
    try:
        return _orchestrator.list_task_executions(database, task_id, limit=limit, offset=offset)
    except Exception as exc:
        _handle_error(exc)


@router.post("/executions/{execution_id}/review", response_model=ExecutionResponse)
def review_execution(
    execution_id: UUID,
    request: HumanReviewRequest,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> ExecutionResponse:
    try:
        return _orchestrator.review(database, execution_id, request)
    except Exception as exc:
        _handle_error(exc)
