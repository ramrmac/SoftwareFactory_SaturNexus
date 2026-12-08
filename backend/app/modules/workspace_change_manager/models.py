"""SQLAlchemy models for Workspace Change Manager proposals, operations, and reviews."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime
from app.modules.workspace_change_manager.contracts import ChangeProposalStatus


class WorkspaceChangeProposalRecord(Base):
    """Persistent metadata and lifecycle state for a workspace change proposal."""

    __tablename__ = "workspace_change_proposals"
    __table_args__ = (
        UniqueConstraint("global_change_id", name="uq_workspace_change_proposals_global_id"),
        CheckConstraint(
            "status IN ('PENDING_REVIEW','APPROVED','REJECTED','APPLYING','APPLIED','FAILED','STALE')",
            name="ck_workspace_change_proposals_status",
        ),
        CheckConstraint("total_files BETWEEN 1 AND 20", name="ck_workspace_change_proposals_files"),
        CheckConstraint(
            "total_proposed_bytes BETWEEN 0 AND 1048576",
            name="ck_workspace_change_proposals_bytes",
        ),
        CheckConstraint(
            "length(proposal_sha256) = 64",
            name="ck_workspace_change_proposals_sha_len",
        ),
        Index(
            "ix_workspace_change_proposals_workspace_created",
            "global_workspace_id",
            "created_at",
        ),
        Index(
            "ix_workspace_change_proposals_project_created",
            "global_project_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_change_id: Mapped[str] = mapped_column(String(36), nullable=False)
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
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=ChangeProposalStatus.PENDING_REVIEW.value,
    )
    proposal_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    total_files: Mapped[int] = mapped_column(Integer, nullable=False)
    total_proposed_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_dir: Mapped[str] = mapped_column(String(512), nullable=False)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    recovery_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    operations: Mapped[list["WorkspaceChangeOperationRecord"]] = relationship(
        back_populates="proposal",
        order_by="WorkspaceChangeOperationRecord.operation_order",
    )
    review: Mapped["WorkspaceChangeReviewRecord | None"] = relationship(
        back_populates="proposal",
        uselist=False,
    )


class WorkspaceChangeOperationRecord(Base):
    """Per-file operation metadata and evidence references."""

    __tablename__ = "workspace_change_operations"
    __table_args__ = (
        UniqueConstraint(
            "global_change_id",
            "relative_path",
            name="uq_workspace_change_operations_path",
        ),
        CheckConstraint(
            "operation_type IN ('CREATE', 'UPDATE')",
            name="ck_workspace_change_operations_type",
        ),
        CheckConstraint(
            "proposed_size_bytes BETWEEN 0 AND 262144",
            name="ck_workspace_change_operations_size",
        ),
        CheckConstraint(
            "length(proposed_sha256) = 64",
            name="ck_workspace_change_operations_proposed_sha",
        ),
        Index(
            "ix_workspace_change_operations_change_order",
            "global_change_id",
            "operation_order",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_change_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspace_change_proposals.global_change_id", ondelete="RESTRICT"),
        nullable=False,
    )
    operation_order: Mapped[int] = mapped_column(Integer, nullable=False)
    operation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(1_024), nullable=False)
    original_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    proposed_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    applied_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    original_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    proposed_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    diff_artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)
    original_artifact_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    proposed_artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)

    proposal: Mapped[WorkspaceChangeProposalRecord] = relationship(back_populates="operations")


class WorkspaceChangeReviewRecord(Base):
    """Explicit human review decision bound to the reviewed proposal SHA-256."""

    __tablename__ = "workspace_change_reviews"
    __table_args__ = (
        UniqueConstraint("global_change_id", name="uq_workspace_change_reviews_change_id"),
        CheckConstraint(
            "decision IN ('APPROVE', 'REJECT')",
            name="ck_workspace_change_reviews_decision",
        ),
        CheckConstraint(
            "length(reviewed_proposal_sha256) = 64",
            name="ck_workspace_change_reviews_sha",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_change_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspace_change_proposals.global_change_id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reviewer_label: Mapped[str] = mapped_column(String(80), nullable=False)
    reviewed_proposal_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    proposal: Mapped[WorkspaceChangeProposalRecord] = relationship(back_populates="review")
