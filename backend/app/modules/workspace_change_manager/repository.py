"""SQLAlchemy repository for Workspace Change Manager."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.modules.workspace_change_manager.models import (
    WorkspaceChangeOperationRecord,
    WorkspaceChangeProposalRecord,
    WorkspaceChangeReviewRecord,
)


class WorkspaceChangeRepository:
    """Encapsulates persistence queries for workspace change proposals."""

    def add_proposal(self, session: Session, record: WorkspaceChangeProposalRecord) -> None:
        session.add(record)

    def add_operation(self, session: Session, record: WorkspaceChangeOperationRecord) -> None:
        session.add(record)

    def add_review(self, session: Session, record: WorkspaceChangeReviewRecord) -> None:
        session.add(record)

    def get_proposal(
        self,
        session: Session,
        change_id: UUID,
    ) -> WorkspaceChangeProposalRecord | None:
        statement = (
            select(WorkspaceChangeProposalRecord)
            .options(
                selectinload(WorkspaceChangeProposalRecord.operations),
                selectinload(WorkspaceChangeProposalRecord.review),
            )
            .where(WorkspaceChangeProposalRecord.global_change_id == str(change_id))
        )
        return session.scalar(statement)

    def list_proposals(
        self,
        session: Session,
        *,
        project_id: UUID | None = None,
        workspace_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[WorkspaceChangeProposalRecord], int]:
        filters = []
        if project_id is not None:
            filters.append(WorkspaceChangeProposalRecord.global_project_id == str(project_id))
        if workspace_id is not None:
            filters.append(WorkspaceChangeProposalRecord.global_workspace_id == str(workspace_id))

        total_stmt = select(func.count()).select_from(WorkspaceChangeProposalRecord).where(*filters)
        total = int(session.scalar(total_stmt) or 0)

        statement = (
            select(WorkspaceChangeProposalRecord)
            .options(
                selectinload(WorkspaceChangeProposalRecord.operations),
                selectinload(WorkspaceChangeProposalRecord.review),
            )
            .where(*filters)
            .order_by(
                WorkspaceChangeProposalRecord.created_at.desc(),
                WorkspaceChangeProposalRecord.global_change_id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(session.scalars(statement)), total
