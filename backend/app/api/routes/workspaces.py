"""Loopback-only API for explicit, read-only workspace context operations."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.api.routes.executions import _orchestrator, require_loopback_client
from app.infrastructure.persistence.database import Database
from app.modules.execution_manager.exceptions import (
    ExecutionConflictError,
    ExecutionNotFoundError,
    ExecutionPolicyError,
)
from app.modules.project_manager.exceptions import ProjectNotFoundError
from app.modules.task_manager.exceptions import TaskNotFoundError
from app.modules.workspace_manager.contracts import (
    WorkspaceContextBuildRequest,
    WorkspaceContextPage,
    WorkspaceContextResponse,
    WorkspaceCreate,
    WorkspaceFileReadRequest,
    WorkspaceInventoryRequest,
    WorkspaceInventoryResponse,
    WorkspacePage,
    WorkspacePathValidationResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
)
from app.modules.workspace_manager.exceptions import (
    WorkspaceAccessError,
    WorkspaceConflictError,
    WorkspaceLimitError,
    WorkspaceNotFoundError,
    WorkspaceValidationError,
)
from app.modules.workspace_manager.service import WorkspaceManager

router = APIRouter()
_workspaces = WorkspaceManager()


def _raise_http_error(exc: Exception) -> None:
    if isinstance(
        exc,
        (
            WorkspaceNotFoundError,
            ProjectNotFoundError,
            TaskNotFoundError,
            ExecutionNotFoundError,
        ),
    ):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, (WorkspaceAccessError, ExecutionPolicyError)):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, (WorkspaceValidationError, WorkspaceLimitError)):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, (WorkspaceConflictError, ExecutionConflictError, IntegrityError)):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="Workspace persistence is unavailable") from exc
    raise exc


@router.post(
    "/projects/{project_id}/workspaces",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_workspace(
    project_id: UUID,
    request: WorkspaceCreate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceResponse:
    if request.global_project_id != project_id:
        raise HTTPException(status_code=422, detail="Project path and request must match")
    try:
        return _workspaces.register_workspace(
            database, request, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/projects/{project_id}/workspaces", response_model=WorkspacePage)
def list_project_workspaces(
    project_id: UUID,
    database: Database = Depends(get_existing_database),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    _local: None = Depends(require_loopback_client),
) -> WorkspacePage:
    try:
        return _workspaces.list_workspaces(
            database, project_id, limit=limit, offset=offset
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
def get_workspace(
    workspace_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceResponse:
    try:
        return _workspaces.get_workspace(database, workspace_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace(
    workspace_id: UUID,
    request: WorkspaceUpdate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceResponse:
    try:
        return _workspaces.update_workspace(
            database,
            workspace_id,
            request,
            correlation_id=correlation_id,
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/workspaces/{workspace_id}/validate", response_model=WorkspacePathValidationResponse)
def validate_workspace(
    workspace_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspacePathValidationResponse:
    try:
        return _workspaces.validate_workspace(
            database, workspace_id, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/workspaces/{workspace_id}/enable", response_model=WorkspacePathValidationResponse)
def enable_workspace(
    workspace_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspacePathValidationResponse:
    try:
        return _workspaces.enable_workspace(
            database, workspace_id, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/workspaces/{workspace_id}/disable", response_model=WorkspaceResponse)
def disable_workspace(
    workspace_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceResponse:
    try:
        return _workspaces.disable_workspace(
            database, workspace_id, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.post(
    "/workspaces/{workspace_id}/inventory",
    response_model=WorkspaceInventoryResponse,
)
def inventory_workspace(
    workspace_id: UUID,
    request: WorkspaceInventoryRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceInventoryResponse:
    try:
        return _workspaces.inventory(
            database, workspace_id, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.post(
    "/workspaces/{workspace_id}/files/read",
    response_model=WorkspaceContextResponse,
    status_code=status.HTTP_201_CREATED,
)
def read_workspace_file(
    workspace_id: UUID,
    request: WorkspaceFileReadRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceContextResponse:
    context_request = WorkspaceContextBuildRequest(
        task_id=request.task_id,
        relative_paths=(request.relative_path,),
        confirm_read=True,
    )
    try:
        return _orchestrator.create_workspace_context(
            database,
            workspace_id,
            context_request,
            correlation_id=correlation_id,
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.post(
    "/workspaces/{workspace_id}/contexts",
    response_model=WorkspaceContextResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_context(
    workspace_id: UUID,
    request: WorkspaceContextBuildRequest,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceContextResponse:
    try:
        if request.execution_id is None:
            return _workspaces.create_context(
                database,
                workspace_id,
                request,
                correlation_id=correlation_id,
            )
        return _orchestrator.create_workspace_context(
            database,
            workspace_id,
            request,
            correlation_id=correlation_id,
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/workspace-contexts/{context_id}", response_model=WorkspaceContextResponse)
def get_workspace_context(
    context_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceContextResponse:
    try:
        return _workspaces.get_context(database, context_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.get(
    "/tasks/{task_id}/workspace-contexts",
    response_model=WorkspaceContextPage,
)
def list_task_contexts(
    task_id: UUID,
    database: Database = Depends(get_existing_database),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    _local: None = Depends(require_loopback_client),
) -> WorkspaceContextPage:
    try:
        return _workspaces.list_task_contexts(
            database, task_id, limit=limit, offset=offset
        )
    except Exception as exc:
        _raise_http_error(exc)
