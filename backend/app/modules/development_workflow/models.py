"""SQLAlchemy persistence model for Agent Development Workflows."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime
from app.modules.development_workflow.contracts import WorkflowStatus


class DevelopmentWorkflowRecord(Base):
    """Tracks one controlled AI-assisted development workflow across existing modules."""

    __tablename__ = "development_workflows"
    __table_args__ = (
        UniqueConstraint("global_workflow_id", name="uq_development_workflows_global_id"),
        CheckConstraint(
            "status IN ('PENDING','AGENT_SELECTED','CONTEXT_READY','RUNNING',"
            "'PROPOSAL_CREATED','AWAITING_REVIEW','APPROVED','REJECTED',"
            "'APPLYING','APPLIED','FAILED','CANCELLED')",
            name="ck_development_workflows_status",
        ),
        Index(
            "ix_development_workflows_project_created",
            "global_project_id",
            "created_at",
        ),
        Index(
            "ix_development_workflows_task_created",
            "global_task_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_workflow_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.global_project_id", ondelete="RESTRICT"),
        nullable=False,
    )
    global_task_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tasks.global_task_id", ondelete="RESTRICT"),
        nullable=False,
    )
    global_workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.global_workspace_id", ondelete="RESTRICT"),
        nullable=False,
    )
    global_agent_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("agents.global_agent_id", ondelete="RESTRICT"),
        nullable=True,
    )
    global_agent_proposal_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("agent_proposals.global_proposal_id", ondelete="RESTRICT"),
        nullable=True,
    )
    global_context_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("workspace_contexts.global_context_id", ondelete="RESTRICT"),
        nullable=True,
    )
    global_execution_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("executions.global_execution_id", ondelete="RESTRICT"),
        nullable=True,
    )
    global_change_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("workspace_change_proposals.global_change_id", ondelete="RESTRICT"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=WorkflowStatus.PENDING.value,
    )
    operator_label: Mapped[str] = mapped_column(String(80), nullable=False)
    context_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    structured_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    unresolved_limitations_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
