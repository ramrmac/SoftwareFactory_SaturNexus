"""SQLAlchemy task registry model."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime
from app.modules.task_manager.contracts import TaskPriority, TaskStatus


def _enum_values(enum_type: type[TaskStatus] | type[TaskPriority]) -> list[str]:
    return [member.value for member in enum_type]


class TaskRecord(Base):
    """Canonical task row; the integer PK is internal only."""

    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("global_task_id", name="uq_tasks_global_task_id"),
        CheckConstraint(
            "status IN ('PENDING', 'READY', 'IN_PROGRESS', 'BLOCKED', 'COMPLETED', 'CANCELLED')",
            name="ck_tasks_status",
        ),
        CheckConstraint("priority IN ('P0', 'P1', 'P2', 'P3')", name="ck_tasks_priority"),
        CheckConstraint(
            "status != 'COMPLETED' OR "
            "(completed_at IS NOT NULL AND length(trim(completion_summary)) > 0 "
            "AND completion_declaration IS NOT NULL)",
            name="ck_tasks_completion_requirements",
        ),
        CheckConstraint(
            "status != 'CANCELLED' OR cancelled_at IS NOT NULL",
            name="ck_tasks_cancelled_timestamp",
        ),
        Index("ix_tasks_project_created", "global_project_id", "created_at", "global_task_id"),
        Index(
            "ix_tasks_project_status_priority_created",
            "global_project_id",
            "status",
            "priority",
            "created_at",
            "global_task_id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_task_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.global_project_id", ondelete="RESTRICT"),
        nullable=False,
    )
    global_workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.global_workspace_id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TaskStatus] = mapped_column(
        Enum(
            TaskStatus,
            native_enum=False,
            create_constraint=False,
            validate_strings=True,
            values_callable=_enum_values,
            length=16,
        ),
        nullable=False,
    )
    priority: Mapped[TaskPriority] = mapped_column(
        Enum(
            TaskPriority,
            native_enum=False,
            create_constraint=False,
            validate_strings=True,
            values_callable=_enum_values,
            length=2,
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    acceptance_criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    completion_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    completion_declaration: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
