"""Public contracts, validation schemas, and constants for Agent Manager."""

from datetime import datetime
from enum import StrEnum
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DEFAULT_PI_OLLAMA_AGENT_SLUG = "pi-ollama-local"
DEFAULT_PI_OLLAMA_AGENT_NAME = "PI + Ollama Local"
DEFAULT_PI_OLLAMA_DESCRIPTION = (
    "Local text-only execution agent backed by the controlled PI + Ollama adapter."
)

IMPLEMENTED_PROVIDERS = frozenset({"ollama"})
IMPLEMENTED_ADAPTERS = frozenset({"pi"})
IMPLEMENTED_EXECUTION_MODES = frozenset({"TEXT_ONLY"})

KNOWN_CAPABILITY_DESCRIPTIONS: dict[str, str] = {
    "TEXT_ONLY": "Bounded text-only inference via the controlled local PI + Ollama adapter.",
    "STRUCTURED_OUTPUT": "Structured JSON schema output (not yet implemented).",
}
IMPLEMENTED_CAPABILITIES = frozenset({"TEXT_ONLY"})
PROHIBITED_CAPABILITIES = frozenset(
    {
        "CODE_EXECUTION",
        "TERMINAL",
        "FILE_WRITE",
        "REPOSITORY_ACCESS",
        "PARALLEL_EXECUTION",
    }
)

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_CAPABILITY_CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


class AgentStatus(StrEnum):
    ENABLED = "ENABLED"
    DISABLED = "DISABLED"


class AgentType(StrEnum):
    LOCAL_TEXT = "LOCAL_TEXT"


class ActorType(StrEnum):
    OPERATOR = "operator"
    SYSTEM = "system"
    AGENT = "agent"


def validate_slug(value: str) -> str:
    normalized = value.strip().lower()
    if not _SLUG_PATTERN.fullmatch(normalized):
        raise ValueError("slug must use lowercase alphanumeric segments separated by '-'")
    return normalized


class AgentCapabilityInput(BaseModel):
    """Administrative input to declare or update one agent capability."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    capability_code: str = Field(min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    available: bool = False

    @field_validator("capability_code")
    @classmethod
    def normalize_capability_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CAPABILITY_CODE_PATTERN.fullmatch(normalized):
            raise ValueError("capability_code must be UPPER_SNAKE_CASE")
        return normalized


class AgentProfileInput(BaseModel):
    """Validated profile definition for an agent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str = Field(min_length=1, max_length=32)
    adapter_id: str = Field(min_length=1, max_length=32)
    model_id: str = Field(min_length=1, max_length=128)
    execution_mode: str = Field(default="TEXT_ONLY", min_length=1, max_length=32)

    @field_validator("provider_id", "adapter_id")
    @classmethod
    def normalize_lower_identifier(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("identifier must not be empty")
        return normalized

    @field_validator("model_id")
    @classmethod
    def normalize_model_id(cls, value: str) -> str:
        normalized = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", normalized) or ":cloud" in normalized.casefold():
            raise ValueError("model_id must be a valid local model identifier")
        return normalized

    @field_validator("execution_mode")
    @classmethod
    def normalize_execution_mode(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("execution_mode must not be empty")
        return normalized


class AgentCreate(BaseModel):
    """Input to register an agent together with its validated profile and capabilities."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    global_agent_id: UUID | None = None
    slug: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    agent_type: AgentType = AgentType.LOCAL_TEXT
    provider: str = Field(default="ollama", min_length=1, max_length=32)
    status: AgentStatus = AgentStatus.DISABLED
    # Arbitrary persisted agent configuration is deliberately not accepted.
    profile: AgentProfileInput
    capabilities: tuple[AgentCapabilityInput, ...] = (
        AgentCapabilityInput(capability_code="TEXT_ONLY", available=True),
    )

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        return validate_slug(value)

    @field_validator("name", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.strip().lower()

    @model_validator(mode="after")
    def validate_provider_consistency(self) -> "AgentCreate":
        if self.provider != self.profile.provider_id:
            raise ValueError("agent provider must match profile.provider_id")
        return self


class AgentUpdate(BaseModel):
    """Allowed non-identity metadata updates for a registered agent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name", "description")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class AgentProfileUpdate(BaseModel):
    """Administrative update for an agent profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str | None = Field(default=None, min_length=1, max_length=32)
    adapter_id: str | None = Field(default=None, min_length=1, max_length=32)
    model_id: str | None = Field(default=None, min_length=1, max_length=128)
    execution_mode: str | None = Field(default=None, min_length=1, max_length=32)

    @field_validator("provider_id", "adapter_id")
    @classmethod
    def normalize_optional_lower(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None

    @field_validator("model_id")
    @classmethod
    def normalize_optional_model(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("execution_mode")
    @classmethod
    def normalize_optional_mode(cls, value: str | None) -> str | None:
        return value.strip().upper() if value is not None else None


class AgentCapabilitiesUpdate(BaseModel):
    """Administrative update for an agent's declared capabilities."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    capabilities: tuple[AgentCapabilityInput, ...] = Field(min_length=1)


class AgentCapabilityResponse(BaseModel):
    """Public representation of one declared agent capability."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    capability_code: str
    description: str
    available: bool
    implemented: bool = False
    executable: bool = False
    updated_at: datetime


class AgentCapabilitiesResponse(BaseModel):
    """Capabilities collection for a single agent."""

    model_config = ConfigDict(frozen=True)

    global_agent_id: UUID
    agent_status: AgentStatus
    items: tuple[AgentCapabilityResponse, ...]


class AgentProfileResponse(BaseModel):
    """Public non-sensitive profile of an agent."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_agent_id: UUID
    provider_id: str
    adapter_id: str
    model_id: str
    execution_mode: str
    configuration_version: int
    is_valid: bool
    created_at: datetime
    updated_at: datetime


class AgentResponse(BaseModel):
    """Public summary of a registered agent."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_agent_id: UUID
    slug: str
    name: str
    description: str
    agent_type: AgentType
    provider: str
    status: AgentStatus
    created_at: datetime
    updated_at: datetime
    profile: AgentProfileResponse | None = None
    capabilities: tuple[AgentCapabilityResponse, ...] = ()


class AgentPage(BaseModel):
    """Paginated list of registered agents."""

    model_config = ConfigDict(frozen=True)

    items: tuple[AgentResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class AgentSelectionRequest(BaseModel):
    """Explicit deterministic requirements for proposing a candidate agent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    task_type: str = Field(default="TEXT_ONLY", min_length=1, max_length=64)
    required_capabilities: tuple[str, ...] = ("TEXT_ONLY",)
    allowed_provider: str | None = Field(default=None, max_length=32)
    execution_mode: str = Field(default="TEXT_ONLY", min_length=1, max_length=32)
    task_id: UUID | None = None

    @field_validator("task_type", "execution_mode")
    @classmethod
    def normalize_upper(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"TEXT_ONLY"}:
            raise ValueError("Only the TEXT_ONLY task type and execution mode are implemented")
        return normalized

    @field_validator("allowed_provider")
    @classmethod
    def normalize_optional_provider(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip().lower()
        return stripped or None

    @field_validator("required_capabilities")
    @classmethod
    def normalize_required_capabilities(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("required_capabilities must contain at least one capability")
        return tuple(item.strip().upper() for item in value)


class AgentCandidateEvaluation(BaseModel):
    """Deterministic evaluation result for one registered agent."""

    model_config = ConfigDict(frozen=True)

    agent_id: UUID
    slug: str
    name: str
    selected: bool
    reasons: tuple[str, ...]


class AgentSelectionResponse(BaseModel):
    """Deterministic agent proposal; never executes or authorizes execution."""

    model_config = ConfigDict(frozen=True)

    selected: bool
    proposal_id: UUID | None = None
    proposal_expires_at: datetime | None = None
    agent_id: UUID | None = None
    slug: str | None = None
    name: str | None = None
    provider: str | None = None
    adapter_id: str | None = None
    model_id: str | None = None
    profile_version: int | None = None
    compatible_capabilities: tuple[str, ...] = ()
    selection_reason: str
    discard_reasons: tuple[AgentCandidateEvaluation, ...] = ()
    authorization_required: Literal[True] = True
    policy_note: str = (
        "Agent selection is a deterministic proposal only; PolicyManager authorization is still required."
    )
