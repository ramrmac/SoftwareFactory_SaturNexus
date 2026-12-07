"""Persistence models for registered workspaces and bounded read evidence."""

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
from app.modules.workspace_manager.contracts import WorkspaceValidationStatus


class WorkspaceRecord(Base):
    """Explicitly registered filesystem boundary for one project."""

    __tablename__ = "workspaces"
    __table_args__ = (
        UniqueConstraint("global_workspace_id", name="uq_workspaces_global_workspace_id"),
        CheckConstraint(
            "validation_status IN ('UNVALIDATED', 'VALID', 'INVALID')",
            name="ck_workspaces_validation_status",
        ),
        CheckConstraint("enabled IN (0, 1)", name="ck_workspaces_enabled"),
        CheckConstraint("max_depth BETWEEN 1 AND 8", name="ck_workspaces_max_depth"),
        CheckConstraint("max_inventory_files BETWEEN 1 AND 500", name="ck_workspaces_max_inventory_files"),
        CheckConstraint("max_file_bytes BETWEEN 1 AND 262144", name="ck_workspaces_max_file_bytes"),
        CheckConstraint("max_context_bytes BETWEEN 1 AND 16384", name="ck_workspaces_max_context_bytes"),
        Index(
            "ix_workspaces_project_enabled",
            "global_project_id",
            "enabled",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_workspace_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.global_project_id", ondelete="RESTRICT"),
        nullable=False,
    )
    declared_path: Mapped[str] = mapped_column(String(1_024), nullable=False)
    validated_path: Mapped[str | None] = mapped_column(String(1_024), nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=WorkspaceValidationStatus.UNVALIDATED.value,
    )
    enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    additional_excluded_names: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    max_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    max_inventory_files: Mapped[int] = mapped_column(Integer, nullable=False)
    max_file_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    max_context_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class WorkspaceContextRecord(Base):
    """Immutable, bounded snapshot of files explicitly selected for a task."""

    __tablename__ = "workspace_contexts"
    __table_args__ = (
        UniqueConstraint("global_context_id", name="uq_workspace_contexts_global_context_id"),
        CheckConstraint("total_bytes BETWEEN 0 AND 16384", name="ck_workspace_contexts_total_bytes"),
        Index(
            "ix_workspace_contexts_task_generated",
            "global_task_id",
            "generated_at",
            "global_context_id",
        ),
        Index(
            "ix_workspace_contexts_execution",
            "global_execution_id",
            "generated_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_context_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_workspace_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("workspaces.global_workspace_id", ondelete="RESTRICT"),
        nullable=False,
    )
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
    global_execution_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("executions.global_execution_id", ondelete="RESTRICT"),
        nullable=True,
    )
    context_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    total_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    files_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    limits_json: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
