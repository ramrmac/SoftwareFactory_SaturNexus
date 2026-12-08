"""Public contracts and strict structured-output validation for Foundation 1K."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.workspace_change_manager.contracts import (
    ChangeOperationType,
    MAX_FILE_BYTES,
    MAX_FILES_PER_PROPOSAL,
    MAX_PROPOSAL_BYTES,
)


class WorkflowStatus(StrEnum):
    PENDING = "PENDING"
    AGENT_SELECTED = "AGENT_SELECTED"
    CONTEXT_READY = "CONTEXT_READY"
    RUNNING = "RUNNING"
    PROPOSAL_CREATED = "PROPOSAL_CREATED"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    APPLYING = "APPLYING"
    APPLIED = "APPLIED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


ALLOWED_WORKFLOW_TRANSITIONS: dict[WorkflowStatus, frozenset[WorkflowStatus]] = {
    WorkflowStatus.PENDING: frozenset(
        {WorkflowStatus.AGENT_SELECTED, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED}
    ),
    WorkflowStatus.AGENT_SELECTED: frozenset(
        {WorkflowStatus.CONTEXT_READY, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED}
    ),
    WorkflowStatus.CONTEXT_READY: frozenset(
        {WorkflowStatus.RUNNING, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED}
    ),
    WorkflowStatus.RUNNING: frozenset(
        {WorkflowStatus.PROPOSAL_CREATED, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.PROPOSAL_CREATED: frozenset(
        {WorkflowStatus.AWAITING_REVIEW, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.AWAITING_REVIEW: frozenset(
        {
            WorkflowStatus.APPROVED,
            WorkflowStatus.REJECTED,
            WorkflowStatus.FAILED,
            WorkflowStatus.CANCELLED,
        }
    ),
    WorkflowStatus.APPROVED: frozenset(
        {WorkflowStatus.APPLYING, WorkflowStatus.APPLIED, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.APPLYING: frozenset(
        {WorkflowStatus.APPLIED, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.REJECTED: frozenset(),
    WorkflowStatus.APPLIED: frozenset(),
    WorkflowStatus.FAILED: frozenset(),
    WorkflowStatus.CANCELLED: frozenset(),
}


class DevelopmentWorkflowCreate(BaseModel):
    """Request to start an AI-assisted development workflow on an existing READY task."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    global_task_id: UUID
    global_workspace_id: UUID
    context_relative_paths: tuple[str, ...] = Field(min_length=1, max_length=64)
    operator_label: str = Field(min_length=1, max_length=80)
    confirm_execution: Literal[True]

    @field_validator("operator_label")
    @classmethod
    def clean_operator_label(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(ord(ch) < 32 for ch in cleaned):
            raise ValueError("operator_label must be a non-empty printable label")
        return cleaned


class DevelopmentWorkflowCancelRequest(BaseModel):
    """Explicit operator request to cancel a non-terminal workflow."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: str = Field(min_length=2, max_length=500)


class StructuredFileChange(BaseModel):
    """One file change proposed by the local agent; only CREATE and UPDATE are permitted."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_type: ChangeOperationType
    relative_path: str = Field(min_length=1, max_length=1_024)
    proposed_content: str
    justification: str = Field(min_length=2, max_length=1_000)
    related_criteria: tuple[str, ...] = Field(min_length=1, max_length=20)

    @field_validator("proposed_content")
    @classmethod
    def validate_utf8_and_size(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Binary or null-byte content is not permitted")
        try:
            encoded = value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise ValueError("proposed_content must be valid UTF-8 text") from exc
        if len(encoded) > MAX_FILE_BYTES:
            raise ValueError(f"proposed_content exceeds {MAX_FILE_BYTES} bytes")
        return value


class StructuredAgentProposal(BaseModel):
    """Strict structured JSON schema required from PI + Ollama."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    solution_summary: str = Field(min_length=4, max_length=2_000)
    operations: tuple[StructuredFileChange, ...] = Field(
        min_length=1,
        max_length=MAX_FILES_PER_PROPOSAL,
    )
    unresolved_limitations: tuple[str, ...] = Field(default=(), max_length=20)

    @field_validator("operations")
    @classmethod
    def validate_total_bytes(
        cls, value: tuple[StructuredFileChange, ...]
    ) -> tuple[StructuredFileChange, ...]:
        total = sum(len(item.proposed_content.encode("utf-8")) for item in value)
        if total > MAX_PROPOSAL_BYTES:
            raise ValueError(f"Total proposed content exceeds {MAX_PROPOSAL_BYTES} bytes")
        return value


class DevelopmentWorkflowResponse(BaseModel):
    """Public representation of a development workflow and its linked entities."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_workflow_id: UUID
    global_project_id: UUID
    global_task_id: UUID
    global_workspace_id: UUID
    global_agent_id: UUID | None
    global_agent_proposal_id: UUID | None
    global_context_id: UUID | None
    global_execution_id: UUID | None
    global_change_id: UUID | None
    status: WorkflowStatus
    operator_label: str
    context_sha256: str | None
    result_sha256: str | None
    structured_summary: str | None
    unresolved_limitations: tuple[str, ...] = ()
    error_detail: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class DevelopmentWorkflowPage(BaseModel):
    """Paginated list of development workflows."""

    model_config = ConfigDict(frozen=True)

    items: tuple[DevelopmentWorkflowResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
