"""Versioned Project Manager HTTP API."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.infrastructure.persistence.database import Database
from app.modules.project_manager.contracts import (
    ProjectCreate,
    ProjectFilters,
    ProjectPage,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
)
from app.modules.project_manager.exceptions import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectValidationError,
)
from app.modules.project_manager.service import ProjectManager

router = APIRouter()
_project_manager = ProjectManager()


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        raise HTTPException(status_code=404, detail="Project was not found") from exc
    if isinstance(exc, ProjectConflictError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, ProjectValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="Project storage is unavailable") from exc
    raise exc


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    request: ProjectCreate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
) -> ProjectResponse:
    """Register a project with a new stable global identity."""
    try:
        return _project_manager.create_project(database, request, correlation_id=correlation_id)
    except (ProjectNotFoundError, ProjectConflictError, ProjectValidationError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.get("", response_model=ProjectPage)
def list_projects(
    database: Database = Depends(get_existing_database),
    project_status: ProjectStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> ProjectPage:
    """List projects newest-first with bounded pagination and optional state filter."""
    try:
        return _project_manager.list_projects(
            database,
            ProjectFilters(status=project_status, limit=limit, offset=offset),
        )
    except SQLAlchemyError as exc:
        _raise_http_error(exc)


@router.get("/{global_project_id}", response_model=ProjectResponse)
def get_project(
    global_project_id: UUID,
    database: Database = Depends(get_existing_database),
) -> ProjectResponse:
    """Retrieve a project by its stable global UUID."""
    try:
        return _project_manager.get_project(database, global_project_id)
    except (ProjectNotFoundError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.patch("/{global_project_id}", response_model=ProjectResponse)
def update_project(
    global_project_id: UUID,
    request: ProjectUpdate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
) -> ProjectResponse:
    """Update allowed metadata while preserving the global UUID and active state."""
    try:
        return _project_manager.update_project(
            database,
            global_project_id,
            request,
            correlation_id=correlation_id,
        )
    except (ProjectNotFoundError, ProjectConflictError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.post("/{global_project_id}/archive", response_model=ProjectResponse)
def archive_project(
    global_project_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
) -> ProjectResponse:
    """Archive a project without physically deleting it."""
    try:
        return _project_manager.archive_project(
            database,
            global_project_id,
            correlation_id=correlation_id,
        )
    except (ProjectNotFoundError, ProjectConflictError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.post("/{global_project_id}/restore", response_model=ProjectResponse)
def restore_project(
    global_project_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
) -> ProjectResponse:
    """Restore the same project identity from archived state."""
    try:
        return _project_manager.restore_project(
            database,
            global_project_id,
            correlation_id=correlation_id,
        )
    except (ProjectNotFoundError, ProjectConflictError, SQLAlchemyError) as exc:
        _raise_http_error(exc)
