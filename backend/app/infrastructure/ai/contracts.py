"""Typed, provider-neutral contracts for local agent integration."""

from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.infrastructure.ai.exceptions import LocalAiErrorCode


class ComponentStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    NOT_CHECKED = "not_checked"


class ProbeStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class TextTaskResult(BaseModel):
    """Bounded result of a user-provided text-only request executed by PI."""

    model_config = ConfigDict(frozen=True)

    run_id: UUID
    provider: Literal["ollama"] = "ollama"
    agent_environment: Literal["pi"] = "pi"
    model_id: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    status: ProbeStatus
    result: str | None = Field(default=None, max_length=16_000)
    error_code: LocalAiErrorCode | None = None


class LocalAiModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    model_id: str
    size_bytes: int = Field(ge=0)
    modified_at: datetime | None = None
    selected: bool = False


class LocalAiHealth(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ComponentStatus
    provider: Literal["ollama"] = "ollama"
    agent_environment: Literal["pi"] = "pi"
    ollama_status: ComponentStatus
    pi_status: ComponentStatus
    selected_model: str
    selected_model_installed: bool
    ollama_version: str | None = None
    pi_version: str | None = None
    error_code: LocalAiErrorCode | None = None


class LocalAiModelList(BaseModel):
    model_config = ConfigDict(frozen=True)

    available: bool
    selected_model: str
    models: tuple[LocalAiModel, ...] = ()
    error_code: LocalAiErrorCode | None = None


class LocalAiCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: Literal["ollama"] = "ollama"
    agent_environment: Literal["pi"] = "pi"
    operations: tuple[str, ...] = (
        "check_health",
        "get_capabilities",
        "list_available_models",
        "run_read_only_probe",
        "run_text_task",
        "run_text_task_with_context",
    )
    probe_types: tuple[str, ...] = ("read_only_summary", "text_only_summary")
    tool_execution_enabled: bool = False
    cloud_fallback_enabled: bool = False
    project_file_access_enabled: bool = False
    workspace_context_enabled: bool = True


class ReadOnlyProbeResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    provider: Literal["ollama"] = "ollama"
    agent_environment: Literal["pi"] = "pi"
    model_id: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    status: ProbeStatus
    probe_type: Literal["read_only_summary"] = "read_only_summary"
    summary: str | None = Field(default=None, max_length=500)
    error_code: LocalAiErrorCode | None = None


class LocalAgentAdapter(Protocol):
    """Provider-independent surface consumed by Saturn Nexus services."""

    def check_health(self) -> LocalAiHealth: ...

    def get_capabilities(self) -> LocalAiCapabilities: ...

    def list_available_models(self) -> LocalAiModelList: ...

    def run_read_only_probe(self) -> ReadOnlyProbeResult: ...

    def run_text_task(self, input_text: str) -> TextTaskResult: ...

    def run_text_task_with_context(
        self, input_text: str, context_text: str
    ) -> TextTaskResult: ...
