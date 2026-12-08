"""Execution, authorization metadata, evidence, and human review records."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime


class ExecutionRecord(Base):
    __tablename__ = "executions"
    __table_args__ = (
        UniqueConstraint("global_execution_id", name="uq_executions_global_id"),
        UniqueConstraint("authorization_id", name="uq_executions_authorization_id"),
        CheckConstraint(
            "status IN ('AUTHORIZED','RUNNING','AWAITING_REVIEW','FAILED','REJECTED','ACCEPTED')",
            name="ck_executions_status",
        ),
        CheckConstraint("operation_type = 'TEXT_ONLY'", name="ck_executions_scope"),
        CheckConstraint("provider = 'ollama'", name="ck_executions_provider"),
        CheckConstraint(
            "status NOT IN ('AWAITING_REVIEW','ACCEPTED','REJECTED') OR "
            "(result_text IS NOT NULL AND length(trim(result_text)) > 0 AND finished_at IS NOT NULL)",
            name="ck_executions_result_required",
        ),
        Index("ix_executions_task_created", "global_task_id", "created_at", "global_execution_id"),
        Index("ix_executions_status_created", "status", "created_at"),
        Index(
            "uq_executions_one_active_per_task",
            "global_task_id",
            unique=True,
            sqlite_where=text("status IN ('AUTHORIZED','RUNNING','AWAITING_REVIEW')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_execution_id: Mapped[str] = mapped_column(String(36), nullable=False)
    authorization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tasks.global_task_id", ondelete="RESTRICT"), nullable=False
    )
    operation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    authorized_by_label: Mapped[str] = mapped_column(String(80), nullable=False)
    authorization_confirmed: Mapped[bool] = mapped_column(nullable=False)
    authorized_input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    authorized_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    authorization_consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    authorized_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    started_event_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    succeeded_event_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    provider: Mapped[str] = mapped_column(String(16), nullable=False, default="ollama")
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    global_agent_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("agents.global_agent_id", ondelete="RESTRICT"), nullable=True
    )
    global_proposal_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("agent_proposals.global_proposal_id", ondelete="RESTRICT"), nullable=True
    )
    agent_profile_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence: Mapped["EvidenceRecord | None"] = relationship(back_populates="execution", uselist=False)
    review: Mapped["ReviewRecord | None"] = relationship(back_populates="execution", uselist=False)


class EvidenceRecord(Base):
    __tablename__ = "execution_evidence"
    __table_args__ = (
        UniqueConstraint("global_evidence_id", name="uq_execution_evidence_global_id"),
        UniqueConstraint("global_execution_id", name="uq_execution_evidence_execution"),
        CheckConstraint("length(result_sha256) = 64", name="ck_execution_evidence_sha_length"),
        CheckConstraint("validation_passed IN (0, 1)", name="ck_execution_evidence_validation"),
        CheckConstraint(
            "(workspace_context_id IS NULL AND workspace_context_sha256 IS NULL) OR "
            "(workspace_context_id IS NOT NULL AND workspace_context_sha256 IS NOT NULL "
            "AND length(workspace_context_sha256) = 64)",
            name="ck_execution_evidence_workspace_context_pair",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_evidence_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("executions.global_execution_id", ondelete="RESTRICT"), nullable=False
    )
    global_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tasks.global_task_id", ondelete="RESTRICT"), nullable=False
    )
    operation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_status: Mapped[str] = mapped_column(String(24), nullable=False)
    result_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_version: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_passed: Mapped[bool] = mapped_column(nullable=False)
    validation_checks: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    workspace_context_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("workspace_contexts.global_context_id", ondelete="RESTRICT"),
        nullable=True,
    )
    workspace_context_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    execution: Mapped[ExecutionRecord] = relationship(back_populates="evidence")


class ReviewRecord(Base):
    __tablename__ = "execution_reviews"
    __table_args__ = (
        UniqueConstraint("global_review_id", name="uq_execution_reviews_global_id"),
        UniqueConstraint("global_execution_id", name="uq_execution_reviews_execution"),
        CheckConstraint("decision IN ('ACCEPT','REJECT')", name="ck_execution_reviews_decision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_review_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_execution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("executions.global_execution_id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(8), nullable=False)
    reviewer_label: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewer_identity_authenticated: Mapped[bool] = mapped_column(nullable=False, default=False)
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    note: Mapped[str | None] = mapped_column(String(2_000), nullable=True)
    completion_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    acceptance_criteria_satisfied: Mapped[bool] = mapped_column(nullable=False, default=False)
    execution: Mapped[ExecutionRecord] = relationship(back_populates="review")
