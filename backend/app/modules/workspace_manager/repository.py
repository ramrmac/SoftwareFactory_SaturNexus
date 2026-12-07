"""Persistence operations for workspaces and immutable context evidence."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.workspace_manager.models import WorkspaceContextRecord, WorkspaceRecord


class WorkspaceRepository(Protocol):
    def add_workspace(self, session: Session, record: WorkspaceRecord) -> None: ...

    def get_workspace(
        self, session: Session, workspace_id: UUID, *, for_update: bool = False
    ) -> WorkspaceRecord | None: ...

    def list_workspaces(
        self, session: Session, project_id: UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[WorkspaceRecord], int]: ...

    def add_context(self, session: Session, record: WorkspaceContextRecord) -> None: ...

    def get_context(
        self, session: Session, context_id: UUID
    ) -> WorkspaceContextRecord | None: ...


class SqlAlchemyWorkspaceRepository:
    """SQLAlchemy workspace repository; transaction scope belongs to the service."""

    def add_workspace(self, session: Session, record: WorkspaceRecord) -> None:
        session.add(record)
        session.flush()

    def get_workspace(
        self, session: Session, workspace_id: UUID, *, for_update: bool = False
    ) -> WorkspaceRecord | None:
        statement = select(WorkspaceRecord).where(
            WorkspaceRecord.global_workspace_id == str(workspace_id)
        )
        if for_update:
            statement = statement.with_for_update()
        return session.scalar(statement)

    def list_workspaces(
        self, session: Session, project_id: UUID, *, limit: int, offset: int
    ) -> tuple[Sequence[WorkspaceRecord], int]:
        statement = select(WorkspaceRecord).where(
            WorkspaceRecord.global_project_id == str(project_id)
        )
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        records = session.scalars(
            statement.order_by(
                WorkspaceRecord.created_at.asc(),
                WorkspaceRecord.global_workspace_id.asc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
        return tuple(records), total

    def add_context(self, session: Session, record: WorkspaceContextRecord) -> None:
        session.add(record)
        session.flush()

    def get_context(
        self, session: Session, context_id: UUID
    ) -> WorkspaceContextRecord | None:
        return session.scalar(
            select(WorkspaceContextRecord).where(
                WorkspaceContextRecord.global_context_id == str(context_id)
            )
        )
