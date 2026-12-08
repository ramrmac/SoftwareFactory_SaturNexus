"""Loopback-only API for Workspace Change Manager proposals, reviews, and application."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.api.routes.executions import require_loopback_client
from app.infrastructure.persistence.database import Database
from app.modules.workspace_change_manager.contracts import (
    WorkspaceChangeApplyRequest,
    WorkspaceChangeDiffResponse,
    WorkspaceChangeProposalCreate,
    WorkspaceChangeProposalPage,
    WorkspaceChangeProposalResponse,
    WorkspaceChangeReviewRequest,
)
from app.modules.workspace_change_manager.exceptions import (
    WorkspaceChangeAccessError,
    WorkspaceChangeConflictError,
    WorkspaceChangeError,
    WorkspaceChangeNotFoundError,
    WorkspaceChangeValidationError,
)
from app.modules.workspace_change_manager.service import WorkspaceChangeManager

router = APIRouter()
_changes = WorkspaceChangeManager()


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, WorkspaceChangeNotFoundError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, WorkspaceChangeAccessError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, WorkspaceChangeValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, (WorkspaceChangeConflictError, IntegrityError)):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, WorkspaceChangeError):
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(
            status_code=503, detail="Workspace change persistence is unavailable"
        ) from exc
    raise exc


@router.post(
    "/workspaces/{workspace_id}/change-proposals",
    response_model=WorkspaceChangeProposalResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_change_proposal(
    workspace_id: UUID,
    request: WorkspaceChangeProposalCreate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeProposalResponse:
    if request.global_workspace_id != workspace_id:
        raise HTTPException(status_code=422, detail="Workspace path and request must match")
    try:
        return _changes.propose_changes(database, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.get(
    "/projects/{project_id}/change-proposals",
    response_model=WorkspaceChangeProposalPage,
)
def list_project_change_proposals(
    project_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeProposalPage:
    try:
        return _changes.list_proposals(database, project_id=project_id, limit=limit, offset=offset)
    except Exception as exc:
        _raise_http_error(exc)


@router.get(
    "/workspaces/{workspace_id}/change-proposals",
    response_model=WorkspaceChangeProposalPage,
)
def list_workspace_change_proposals(
    workspace_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeProposalPage:
    try:
        return _changes.list_proposals(
            database, workspace_id=workspace_id, limit=limit, offset=offset
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/change-proposals/{change_id}", response_model=WorkspaceChangeProposalResponse)
def get_change_proposal(
    change_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeProposalResponse:
    try:
        return _changes.get_proposal(database, change_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/change-proposals/{change_id}/diff", response_model=WorkspaceChangeDiffResponse)
def get_change_proposal_diff(
    change_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeDiffResponse:
    try:
        return _changes.get_diff(database, change_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/change-proposals/{change_id}/review", response_model=WorkspaceChangeProposalResponse)
def review_change_proposal(
    change_id: UUID,
    request: WorkspaceChangeReviewRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeProposalResponse:
    try:
        return _changes.review_proposal(database, change_id, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/change-proposals/{change_id}/apply", response_model=WorkspaceChangeProposalResponse)
def apply_change_proposal(
    change_id: UUID,
    request: WorkspaceChangeApplyRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceChangeProposalResponse:
    try:
        return _changes.apply_proposal(database, change_id, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)
