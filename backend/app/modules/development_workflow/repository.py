"""SQLAlchemy repository for Agent Development Workflows."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.development_workflow.models import DevelopmentWorkflowRecord


class DevelopmentWorkflowRepository:
    """Encapsulates persistence queries for development workflows."""

    def add(self, session: Session, record: DevelopmentWorkflowRecord) -> None:
        session.add(record)

    def get(self, session: Session, workflow_id: UUID) -> DevelopmentWorkflowRecord | None:
        statement = select(DevelopmentWorkflowRecord).where(
            DevelopmentWorkflowRecord.global_workflow_id == str(workflow_id)
        )
        return session.scalar(statement)

    def list_by_project(
        self,
        session: Session,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[DevelopmentWorkflowRecord], int]:
        total_stmt = (
            select(func.count())
            .select_from(DevelopmentWorkflowRecord)
            .where(DevelopmentWorkflowRecord.global_project_id == str(project_id))
        )
        total = int(session.scalar(total_stmt) or 0)

        statement = (
            select(DevelopmentWorkflowRecord)
            .where(DevelopmentWorkflowRecord.global_project_id == str(project_id))
            .order_by(
                DevelopmentWorkflowRecord.created_at.desc(),
                DevelopmentWorkflowRecord.global_workflow_id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(session.scalars(statement)), total
