"""Versioned Task Manager HTTP API."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.infrastructure.persistence.database import Database
from app.modules.task_manager.contracts import (
    TaskCompletion,
    TaskCreate,
    TaskFilters,
    TaskPage,
    TaskPriority,
    TaskResponse,
    TaskStatus,
    TaskTransition,
    TaskUpdate,
)
from app.modules.task_manager.exceptions import (
    TaskConflictError,
    TaskManagerError,
    TaskNotFoundError,
    TaskProjectNotFoundError,
    TaskValidationError,
)
from app.modules.task_manager.service import TaskManager

router = APIRouter()
_task_manager = TaskManager()


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, (TaskNotFoundError, TaskProjectNotFoundError)):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, TaskConflictError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, TaskValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="Task storage is unavailable") from exc
    raise exc


@router.post(
    "/projects/{global_project_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    global_project_id: UUID,
    request: TaskCreate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    causation_id: UUID | None = Header(default=None, alias="X-Causation-ID"),
) -> TaskResponse:
    try:
        return _task_manager.create_task(
            database,
            global_project_id,
            request,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.get("/projects/{global_project_id}/tasks", response_model=TaskPage)
def list_project_tasks(
    global_project_id: UUID,
    database: Database = Depends(get_existing_database),
    task_status: TaskStatus | None = Query(default=None, alias="status"),
    priority: TaskPriority | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> TaskPage:
    try:
        return _task_manager.list_project_tasks(
            database,
            global_project_id,
            TaskFilters(status=task_status, priority=priority, limit=limit, offset=offset),
        )
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.get("/tasks/{global_task_id}", response_model=TaskResponse)
def get_task(
    global_task_id: UUID,
    database: Database = Depends(get_existing_database),
) -> TaskResponse:
    try:
        return _task_manager.get_task(database, global_task_id)
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.patch("/tasks/{global_task_id}", response_model=TaskResponse)
def update_task(
    global_task_id: UUID,
    request: TaskUpdate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    causation_id: UUID | None = Header(default=None, alias="X-Causation-ID"),
) -> TaskResponse:
    try:
        return _task_manager.update_task(
            database,
            global_task_id,
            request,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.post("/tasks/{global_task_id}/transition", response_model=TaskResponse)
def transition_task(
    global_task_id: UUID,
    request: TaskTransition,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    causation_id: UUID | None = Header(default=None, alias="X-Causation-ID"),
) -> TaskResponse:
    try:
        return _task_manager.transition_task(
            database,
            global_task_id,
            request.status,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.post("/tasks/{global_task_id}/complete", response_model=TaskResponse)
def complete_task(
    global_task_id: UUID,
    request: TaskCompletion,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    causation_id: UUID | None = Header(default=None, alias="X-Causation-ID"),
) -> TaskResponse:
    try:
        return _task_manager.complete_task(
            database,
            global_task_id,
            request,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)


@router.post("/tasks/{global_task_id}/cancel", response_model=TaskResponse)
def cancel_task(
    global_task_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    causation_id: UUID | None = Header(default=None, alias="X-Causation-ID"),
) -> TaskResponse:
    try:
        return _task_manager.cancel_task(
            database,
            global_task_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
    except (TaskManagerError, SQLAlchemyError) as exc:
        _raise_http_error(exc)
