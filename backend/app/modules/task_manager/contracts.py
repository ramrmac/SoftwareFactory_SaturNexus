"""Typed Task Manager commands, filters, and response contracts."""

import re
from datetime import UTC, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_TASK_TITLE_LENGTH = 200
MAX_TASK_DESCRIPTION_LENGTH = 10_000
MAX_COMPLETION_SUMMARY_LENGTH = 4_000
MAX_ACCEPTANCE_CRITERIA = 50


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TaskPriority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class AcceptanceCriterion(BaseModel):
    """One stable, human-readable acceptance criterion."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    criterion_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
    description: str = Field(min_length=1, max_length=500)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("acceptance criterion description must not be empty")
        return normalized


AcceptanceCriteria = list[AcceptanceCriterion]


def _validate_criteria(criteria: AcceptanceCriteria) -> AcceptanceCriteria:
    if len(criteria) > MAX_ACCEPTANCE_CRITERIA:
        raise ValueError(f"at most {MAX_ACCEPTANCE_CRITERIA} acceptance criteria are allowed")
    identifiers = [criterion.criterion_id.casefold() for criterion in criteria]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("acceptance criterion identifiers must be unique")
    return criteria


def _normalize_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("task timestamps must include a timezone")
    return value.astimezone(UTC)


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=1, max_length=MAX_TASK_TITLE_LENGTH)
    workspace_id: UUID
    description: str | None = Field(default=None, max_length=MAX_TASK_DESCRIPTION_LENGTH)
    priority: TaskPriority = TaskPriority.P2
    due_at: datetime | None = None
    acceptance_criteria: AcceptanceCriteria = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("title must not be empty")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        normalized = value.strip() if value is not None else None
        return normalized or None

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: datetime | None) -> datetime | None:
        return _normalize_datetime(value)

    @field_validator("acceptance_criteria")
    @classmethod
    def validate_acceptance_criteria(cls, value: AcceptanceCriteria) -> AcceptanceCriteria:
        return _validate_criteria(value)


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TASK_TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_TASK_DESCRIPTION_LENGTH)
    priority: TaskPriority | None = None
    due_at: datetime | None = None
    acceptance_criteria: AcceptanceCriteria | None = Field(default=None)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("title must not be empty")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        normalized = value.strip() if value is not None else None
        return normalized or None

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: datetime | None) -> datetime | None:
        return _normalize_datetime(value)

    @field_validator("acceptance_criteria")
    @classmethod
    def validate_acceptance_criteria(cls, value: AcceptanceCriteria | None) -> AcceptanceCriteria | None:
        return _validate_criteria(value) if value is not None else None

    @model_validator(mode="after")
    def validate_patch(self) -> "TaskUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one task field must be supplied")
        if any(getattr(self, name) is None for name in ("title", "priority", "acceptance_criteria")
               if name in self.model_fields_set):
            raise ValueError("title, priority, and acceptance_criteria cannot be null")
        return self


class TaskTransition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TaskStatus

    @field_validator("status")
    @classmethod
    def reject_terminal_completion(cls, value: TaskStatus) -> TaskStatus:
        if value is TaskStatus.COMPLETED:
            raise ValueError("use the completion operation to mark a task completed")
        return value


class TaskCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    completion_summary: str = Field(min_length=1, max_length=MAX_COMPLETION_SUMMARY_LENGTH)
    acceptance_criteria_satisfied: Literal[True]

    @field_validator("completion_summary")
    @classmethod
    def normalize_summary(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("completion_summary must not be empty")
        return normalized


class CompletionDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    declared_by: Literal["requester"]
    acceptance_criteria_satisfied: Literal[True]
    declared_at: datetime

    @field_validator("declared_at")
    @classmethod
    def validate_declared_at(cls, value: datetime) -> datetime:
        normalized = _normalize_datetime(value)
        assert normalized is not None
        return normalized


class TaskFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=100_000)


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_task_id: UUID
    global_project_id: UUID
    global_workspace_id: UUID
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    created_at: datetime
    updated_at: datetime
    due_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    acceptance_criteria: AcceptanceCriteria
    completion_summary: str | None
    completion_declaration: CompletionDeclaration | None


class TaskPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[TaskResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
