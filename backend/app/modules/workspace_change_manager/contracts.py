"""Public contracts and strict limits for Workspace Change Manager."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_FILES_PER_PROPOSAL = 20
MAX_FILE_BYTES = 256 * 1024  # 256 KiB
MAX_PROPOSAL_BYTES = 1024 * 1024  # 1 MiB


class ChangeOperationType(StrEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"


class ChangeProposalStatus(StrEnum):
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    APPLYING = "APPLYING"
    APPLIED = "APPLIED"
    FAILED = "FAILED"
    STALE = "STALE"


class ChangeReviewDecision(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class ChangeOperationInput(BaseModel):
    """One proposed UTF-8 text file operation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_type: ChangeOperationType
    relative_path: str = Field(min_length=1, max_length=1_024)
    proposed_content: str

    @field_validator("proposed_content")
    @classmethod
    def validate_utf8_text_and_size(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Binary or null-byte content is not permitted")
        try:
            encoded = value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise ValueError("Content must be valid UTF-8 text") from exc
        if len(encoded) > MAX_FILE_BYTES:
            raise ValueError(f"Proposed file exceeds {MAX_FILE_BYTES} bytes")
        return value


class WorkspaceChangeProposalCreate(BaseModel):
    """Structured request to propose controlled text changes in a workspace."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    global_project_id: UUID
    global_workspace_id: UUID
    title: str = Field(min_length=2, max_length=160)
    summary: str = Field(default="", max_length=2_000)
    operations: tuple[ChangeOperationInput, ...] = Field(
        min_length=1,
        max_length=MAX_FILES_PER_PROPOSAL,
    )

    @field_validator("title", "summary")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_total_size(self) -> "WorkspaceChangeProposalCreate":
        total = sum(len(op.proposed_content.encode("utf-8")) for op in self.operations)
        if total > MAX_PROPOSAL_BYTES:
            raise ValueError(f"Total proposed content exceeds {MAX_PROPOSAL_BYTES} bytes")
        return self


class WorkspaceChangeReviewRequest(BaseModel):
    """Explicit human review bound to the exact proposal SHA-256."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: ChangeReviewDecision
    reviewer_label: str = Field(min_length=1, max_length=80)
    reviewed_proposal_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    note: str | None = Field(default=None, max_length=2_000)
    actor_type: str = Field(default="operator", min_length=1, max_length=32)

    @field_validator("reviewer_label")
    @classmethod
    def clean_reviewer_label(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(ord(ch) < 32 for ch in cleaned):
            raise ValueError("reviewer_label must be a non-empty printable label")
        return cleaned

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("actor_type")
    @classmethod
    def normalize_actor_type(cls, value: str) -> str:
        return value.strip().lower()


class WorkspaceChangeApplyRequest(BaseModel):
    """Explicit request to apply an already-approved proposal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    confirm_apply: Literal[True]
    expected_proposal_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class ChangeOperationResponse(BaseModel):
    """Metadata and integrity hashes for one operation in a proposal."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    operation_order: int
    operation_type: ChangeOperationType
    relative_path: str
    original_sha256: str | None
    proposed_sha256: str
    applied_sha256: str | None
    original_size_bytes: int | None
    proposed_size_bytes: int


class ChangeOperationDiffResponse(BaseModel):
    """Human-readable unified diff for one proposed file operation."""

    model_config = ConfigDict(frozen=True)

    operation_order: int
    operation_type: ChangeOperationType
    relative_path: str
    original_sha256: str | None
    proposed_sha256: str
    diff_text: str


class WorkspaceChangeDiffResponse(BaseModel):
    """Full diff view for a change proposal."""

    model_config = ConfigDict(frozen=True)

    global_change_id: UUID
    proposal_sha256: str
    items: tuple[ChangeOperationDiffResponse, ...]


class ChangeReviewResponse(BaseModel):
    """Recorded human review decision for a change proposal."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    decision: ChangeReviewDecision
    reviewer_label: str
    reviewed_proposal_sha256: str
    note: str | None
    reviewed_at: datetime


class WorkspaceChangeProposalResponse(BaseModel):
    """Public summary of a workspace change proposal."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_change_id: UUID
    global_project_id: UUID
    global_workspace_id: UUID
    title: str
    summary: str
    status: ChangeProposalStatus
    proposal_sha256: str
    total_files: int
    total_proposed_bytes: int
    error_detail: str | None
    recovery_status: str | None
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None
    operations: tuple[ChangeOperationResponse, ...] = ()
    review: ChangeReviewResponse | None = None


class WorkspaceChangeProposalPage(BaseModel):
    """Paginated list of workspace change proposals."""

    model_config = ConfigDict(frozen=True)

    items: tuple[WorkspaceChangeProposalResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
