"""Persistence operations scoped to the execution module's own records."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.modules.execution_manager.models import ExecutionRecord, EvidenceRecord, ReviewRecord


class ExecutionRepository:
    def add_execution(self, session: Session, record: ExecutionRecord) -> None:
        session.add(record)
        session.flush()

    def get_execution(self, session: Session, execution_id: UUID) -> ExecutionRecord | None:
        return session.scalar(
            select(ExecutionRecord)
            .where(ExecutionRecord.global_execution_id == str(execution_id))
            .options(selectinload(ExecutionRecord.evidence), selectinload(ExecutionRecord.review))
        )

    def get_execution_for_update(self, session: Session, execution_id: UUID) -> ExecutionRecord | None:
        statement = select(ExecutionRecord).where(
            ExecutionRecord.global_execution_id == str(execution_id)
        )
        return session.scalar(statement)

    def list_task_executions(
        self, session: Session, task_id: UUID, limit: int, offset: int
    ) -> tuple[Sequence[ExecutionRecord], int]:
        base = select(ExecutionRecord).where(ExecutionRecord.global_task_id == str(task_id))
        total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = session.scalars(
            base.options(selectinload(ExecutionRecord.evidence), selectinload(ExecutionRecord.review))
            .order_by(ExecutionRecord.created_at, ExecutionRecord.global_execution_id)
            .limit(limit).offset(offset)
        ).all()
        return tuple(rows), total

    def count_task_attempts(self, session: Session, task_id: UUID) -> int:
        return session.scalar(
            select(func.count()).select_from(ExecutionRecord).where(
                ExecutionRecord.global_task_id == str(task_id),
                ExecutionRecord.authorization_consumed_at.is_not(None),
            )
        ) or 0

    def has_active_execution(self, session: Session, task_id: UUID, now) -> bool:
        return session.scalar(
            select(ExecutionRecord.id).where(
                ExecutionRecord.global_task_id == str(task_id),
                (
                    ExecutionRecord.status.in_(("RUNNING", "AWAITING_REVIEW"))
                    | ((ExecutionRecord.status == "AUTHORIZED") & (ExecutionRecord.expires_at > now))
                ),
            ).limit(1)
        ) is not None

    def expire_authorizations(self, session: Session, task_id: UUID, now) -> tuple[ExecutionRecord, ...]:
        return tuple(session.scalars(
            select(ExecutionRecord).where(
                ExecutionRecord.global_task_id == str(task_id),
                ExecutionRecord.status == "AUTHORIZED",
                ExecutionRecord.expires_at <= now,
            )
        ).all())

    def consume_authorization(
        self, session: Session, execution_id: UUID, *, consumed_at
    ) -> bool:
        result = session.execute(
            update(ExecutionRecord)
            .where(
                ExecutionRecord.global_execution_id == str(execution_id),
                ExecutionRecord.status == "AUTHORIZED",
                ExecutionRecord.authorization_confirmed.is_(True),
                ExecutionRecord.authorization_consumed_at.is_(None),
                ExecutionRecord.expires_at > consumed_at,
            )
            .values(authorization_consumed_at=consumed_at)
        )
        return result.rowcount == 1

    def add_evidence(self, session: Session, evidence: EvidenceRecord) -> None:
        session.add(evidence)
        session.flush()

    def add_review(self, session: Session, review: ReviewRecord) -> None:
        session.add(review)
        session.flush()
