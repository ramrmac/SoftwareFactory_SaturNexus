"""Validated event command, envelope, filter, and page contracts."""

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SUPPORTED_EVENT_TYPES = frozenset(
    {
        "factory.initialized",
        "factory.identity.created",
        "factory.identity.updated",
        "factory.configuration.changed",
        "project.created",
        "project.updated",
        "project.archived",
        "project.restored",
        "task.created",
        "task.updated",
        "task.status_changed",
        "task.completed",
        "task.cancelled",
        "execution.authorized",
        "execution.started",
        "execution.succeeded",
        "execution.failed",
        "execution.reviewed",
        "execution.accepted",
        "execution.rejected",
        "workspace.registered",
        "workspace.updated",
        "workspace.validated",
        "workspace.enabled",
        "workspace.disabled",
        "workspace.inventory_scanned",
        "workspace.context_created",
        "agent.registered",
        "agent.updated",
        "agent.enabled",
        "agent.disabled",
        "agent.profile.updated",
        "agent.capabilities.updated",
        "workspace.change.proposed",
        "workspace.change.approved",
        "workspace.change.rejected",
        "workspace.change.applying",
        "workspace.change.applied",
        "workspace.change.failed",
        "workspace.change.stale",
        "development.workflow.created",
        "development.workflow.agent_selected",
        "development.workflow.context_prepared",
        "development.workflow.started",
        "development.workflow.proposal_created",
        "development.workflow.failed",
        "development.workflow.cancelled",
    }
)
MAX_EVENT_PAYLOAD_BYTES = 64 * 1024
_EVENT_TYPE_PATTERN = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")
_SOURCE_MODULE_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
_RESERVED_PAYLOAD_KEYS = frozenset(
    {
        "event_id",
        "event_type",
        "occurred_at",
        "recorded_at",
        "source_module",
        "correlation_id",
        "causation_id",
        "schema_version",
        "payload",
    }
)
_SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "passwd",
    "secret",
    "apikey",
    "token",
    "authorization",
    "credential",
    "privatekey",
)


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""
    return datetime.now(UTC)


def _validate_payload(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("payload must be a JSON object")

    def check_keys(item: Any, *, top_level: bool = False) -> None:
        if isinstance(item, dict):
            for key, nested in item.items():
                if not isinstance(key, str):
                    raise ValueError("payload object keys must be strings")
                if top_level and key.casefold() in _RESERVED_PAYLOAD_KEYS:
                    raise ValueError(f"payload cannot contain structural key: {key}")
                normalized_key = re.sub(r"[^a-z0-9]", "", key.casefold())
                if any(fragment in normalized_key for fragment in _SENSITIVE_KEY_FRAGMENTS):
                    raise ValueError(f"payload contains a prohibited sensitive field: {key}")
                check_keys(nested)
        elif isinstance(item, list):
            for nested in item:
                check_keys(nested)

    check_keys(value, top_level=True)
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must contain only finite, JSON-serializable values") from exc
    if len(encoded.encode("utf-8")) > MAX_EVENT_PAYLOAD_BYTES:
        raise ValueError(f"payload exceeds {MAX_EVENT_PAYLOAD_BYTES} bytes")
    return json.loads(encoded)


def _normalize_event_type(value: str) -> str:
    if not _EVENT_TYPE_PATTERN.fullmatch(value):
        raise ValueError("event_type must use lowercase alphanumeric segments separated by '.', '_' or '-'")
    if value not in SUPPORTED_EVENT_TYPES:
        raise ValueError("event_type is not supported in this foundation")
    return value


def _normalize_source_module(value: str) -> str:
    normalized = value.strip().lower()
    if not _SOURCE_MODULE_PATTERN.fullmatch(normalized):
        raise ValueError("source_module must be a normalized snake_case identifier")
    return normalized


class EventCreate(BaseModel):
    """Event creation input; persistence assigns event_id and recorded_at."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_type: str = Field(min_length=3, max_length=128)
    occurred_at: datetime = Field(default_factory=utc_now)
    source_module: str = Field(min_length=1, max_length=64)
    correlation_id: UUID = Field(default_factory=uuid4)
    causation_id: UUID | None = None
    schema_version: int = Field(default=1, ge=1)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, value: str) -> str:
        return _normalize_event_type(value)

    @field_validator("source_module")
    @classmethod
    def validate_source_module(cls, value: str) -> str:
        return _normalize_source_module(value)

    @field_validator("occurred_at")
    @classmethod
    def require_aware_utc_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must include a timezone")
        return value.astimezone(UTC)

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value: Any) -> dict[str, Any]:
        return _validate_payload(value)


class EventEnvelope(BaseModel):
    """Complete immutable event envelope returned by persistence and API."""

    model_config = ConfigDict(from_attributes=True, extra="forbid", frozen=True)

    event_id: UUID
    event_type: str
    occurred_at: datetime
    recorded_at: datetime
    source_module: str
    correlation_id: UUID
    causation_id: UUID | None
    schema_version: int = Field(ge=1)
    payload: dict[str, Any]

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, value: str) -> str:
        return _normalize_event_type(value)

    @field_validator("source_module")
    @classmethod
    def validate_source_module(cls, value: str) -> str:
        return _normalize_source_module(value)

    @field_validator("occurred_at", "recorded_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("event timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value: Any) -> dict[str, Any]:
        return _validate_payload(value)


class EventFilter(BaseModel):
    """Bounded event query filters; pagination is capped to limit resource use."""

    model_config = ConfigDict(extra="forbid")

    event_type: str | None = Field(default=None, max_length=128)
    source_module: str | None = Field(default=None, max_length=64)
    correlation_id: UUID | None = None
    occurred_from: datetime | None = None
    occurred_to: datetime | None = None
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=100_000)

    @field_validator("event_type")
    @classmethod
    def validate_optional_event_type(cls, value: str | None) -> str | None:
        return _normalize_event_type(value) if value is not None else None

    @field_validator("source_module")
    @classmethod
    def validate_optional_source(cls, value: str | None) -> str | None:
        return _normalize_source_module(value) if value is not None else None

    @field_validator("occurred_from", "occurred_to")
    @classmethod
    def normalize_optional_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("event time filters must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_time_range(self) -> "EventFilter":
        if self.occurred_from and self.occurred_to and self.occurred_from > self.occurred_to:
            raise ValueError("occurred_from must not be later than occurred_to")
        return self


class EventPage(BaseModel):
    """Stable chronological event page."""

    model_config = ConfigDict(frozen=True)

    items: tuple[EventEnvelope, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
