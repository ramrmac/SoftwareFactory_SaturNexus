"""Task repository contract and SQLAlchemy implementation."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.task_manager.contracts import TaskFilters
from app.modules.task_manager.models import TaskRecord


class TaskRepository(Protocol):
    """Persistence operations used by Task Manager services; no delete operation."""

    def add(self, session: Session, task: TaskRecord) -> None: ...

    def get(self, session: Session, global_task_id: UUID) -> TaskRecord | None: ...

    def list_project_tasks(
        self, session: Session, global_project_id: UUID, filters: TaskFilters
    ) -> tuple[Sequence[TaskRecord], int]: ...


class SqlAlchemyTaskRepository:
    """Repository bound to the caller-owned transaction."""

    def add(self, session: Session, task: TaskRecord) -> None:
        session.add(task)
        session.flush()

    def get(self, session: Session, global_task_id: UUID) -> TaskRecord | None:
        return session.scalar(
            select(TaskRecord).where(TaskRecord.global_task_id == str(global_task_id))
        )

    def list_project_tasks(
        self, session: Session, global_project_id: UUID, filters: TaskFilters
    ) -> tuple[Sequence[TaskRecord], int]:
        statement = select(TaskRecord).where(
            TaskRecord.global_project_id == str(global_project_id)
        )
        if filters.status is not None:
            statement = statement.where(TaskRecord.status == filters.status)
        if filters.priority is not None:
            statement = statement.where(TaskRecord.priority == filters.priority)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        records = session.scalars(
            statement.order_by(TaskRecord.created_at.desc(), TaskRecord.global_task_id.asc())
            .limit(filters.limit)
            .offset(filters.offset)
        ).all()
        return tuple(records), total
