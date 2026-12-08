"""Loopback-only API for Agent Development Workflows (Foundation 1K)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.api.routes.executions import _orchestrator, require_loopback_client
from app.infrastructure.persistence.database import Database
from app.modules.development_workflow.contracts import (
    DevelopmentWorkflowCancelRequest,
    DevelopmentWorkflowCreate,
    DevelopmentWorkflowPage,
    DevelopmentWorkflowResponse,
)
from app.modules.development_workflow.exceptions import (
    DevelopmentWorkflowError,
    WorkflowConflictError,
    WorkflowNotFoundError,
    WorkflowPolicyError,
    WorkflowValidationError,
)
from app.modules.development_workflow.service import DevelopmentWorkflowService

router = APIRouter()
_workflows = DevelopmentWorkflowService(_orchestrator)


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, WorkflowNotFoundError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, WorkflowPolicyError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, WorkflowValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, (WorkflowConflictError, IntegrityError)):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, DevelopmentWorkflowError):
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(
            status_code=503, detail="Development workflow persistence is unavailable"
        ) from exc
    raise exc


@router.post(
    "/development-workflows",
    response_model=DevelopmentWorkflowResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_development_workflow(
    request: DevelopmentWorkflowCreate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> DevelopmentWorkflowResponse:
    try:
        return _workflows.start_workflow(database, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.get(
    "/projects/{project_id}/development-workflows",
    response_model=DevelopmentWorkflowPage,
)
def list_project_development_workflows(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> DevelopmentWorkflowPage:
    try:
        return _workflows.list_project_workflows(
            database, project_id, limit=limit, offset=offset
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.get(
    "/development-workflows/{workflow_id}",
    response_model=DevelopmentWorkflowResponse,
)
def get_development_workflow(
    workflow_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> DevelopmentWorkflowResponse:
    try:
        return _workflows.get_workflow(database, workflow_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post(
    "/development-workflows/{workflow_id}/cancel",
    response_model=DevelopmentWorkflowResponse,
)
def cancel_development_workflow(
    workflow_id: UUID,
    request: DevelopmentWorkflowCancelRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> DevelopmentWorkflowResponse:
    try:
        return _workflows.cancel_workflow(
            database, workflow_id, request, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)
