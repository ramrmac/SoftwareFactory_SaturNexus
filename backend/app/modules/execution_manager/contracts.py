"""Versioned commands and safe response contracts for local task executions."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_INPUT_BYTES = 8_192
MAX_RESULT_BYTES = 16_000


class ExecutionStatus(StrEnum):
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    ACCEPTED = "ACCEPTED"


class ReviewDecision(StrEnum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"


class AuthorizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confirmed: Literal[True]
    scope: Literal["TEXT_ONLY"]
    operator_label: str = Field(min_length=1, max_length=80)
    proposal_id: UUID
    agent_id: UUID | None = None

    @field_validator("operator_label")
    @classmethod
    def clean_label(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("operator_label must be a non-empty printable label")
        return value


class TextExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confirm_task_text: Literal[True]
    workspace_context_id: UUID | None = None


class HumanReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: ReviewDecision
    reviewer_label: str = Field(min_length=1, max_length=80)
    completion_summary: str | None = Field(default=None, min_length=1, max_length=4_000)
    acceptance_criteria_satisfied: bool = False
    note: str | None = Field(default=None, max_length=2_000)

    @field_validator("reviewer_label")
    @classmethod
    def clean_label(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("reviewer_label must be a non-empty printable label")
        return value

    @field_validator("completion_summary", "note")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_decision(self) -> "HumanReviewRequest":
        if self.decision is ReviewDecision.ACCEPT:
            if not self.completion_summary:
                raise ValueError("acceptance requires a human completion summary")
            if not self.acceptance_criteria_satisfied:
                raise ValueError("acceptance requires explicit criteria confirmation")
        elif self.acceptance_criteria_satisfied or self.completion_summary:
            raise ValueError("rejection cannot declare completion or satisfied criteria")
        return self


class AuthorizationResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    execution_id: UUID
    authorization_id: UUID
    task_id: UUID
    scope: Literal["TEXT_ONLY"]
    status: ExecutionStatus
    authorized_by_label: str
    authorized_at: datetime
    expires_at: datetime


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    evidence_id: UUID
    execution_id: UUID
    task_id: UUID
    operation_type: Literal["TEXT_ONLY"]
    provider: Literal["ollama"]
    model: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    execution_status: ExecutionStatus
    result_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    contract_version: Literal["execution-v1"]
    validation_passed: bool
    validation_checks: tuple[str, ...]
    workspace_context_id: UUID | None = None
    workspace_context_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ReviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: UUID
    execution_id: UUID
    decision: ReviewDecision
    reviewer_label: str
    reviewer_identity_authenticated: Literal[False] = False
    reviewed_at: datetime
    note: str | None
    completion_summary: str | None
    acceptance_criteria_satisfied: bool


class ExecutionResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    execution_id: UUID
    authorization_id: UUID
    task_id: UUID
    agent_id: UUID | None
    proposal_id: UUID | None
    status: ExecutionStatus
    operation_type: Literal["TEXT_ONLY"]
    provider: Literal["ollama"]
    model: str
    authorized_by_label: str
    authorized_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    result: str | None
    error_code: str | None
    evidence: EvidenceResponse | None
    review: ReviewResponse | None


class ExecutionPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[ExecutionResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
