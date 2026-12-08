"""Public interface for Saturn Nexus Agent Manager."""

from app.modules.agent_manager.capabilities import AgentCapabilityRegistry
from app.modules.agent_manager.contracts import (
    ActorType,
    AgentCapabilitiesResponse,
    AgentCapabilitiesUpdate,
    AgentCapabilityInput,
    AgentCapabilityResponse,
    AgentCandidateEvaluation,
    AgentCreate,
    AgentPage,
    AgentProfileInput,
    AgentProfileResponse,
    AgentProfileUpdate,
    AgentResponse,
    AgentSelectionRequest,
    AgentSelectionResponse,
    AgentStatus,
    AgentType,
    AgentUpdate,
    DEFAULT_PI_OLLAMA_AGENT_NAME,
    DEFAULT_PI_OLLAMA_AGENT_SLUG,
)
from app.modules.agent_manager.exceptions import (
    AgentConflictError,
    AgentManagerError,
    AgentNotFoundError,
    AgentPolicyError,
    AgentValidationError,
)
from app.modules.agent_manager.selection import AgentSelectionService
from app.modules.agent_manager.service import AgentManagerService

__all__ = [
    "ActorType",
    "AgentCapabilitiesResponse",
    "AgentCapabilitiesUpdate",
    "AgentCapabilityInput",
    "AgentCapabilityRegistry",
    "AgentCapabilityResponse",
    "AgentCandidateEvaluation",
    "AgentConflictError",
    "AgentCreate",
    "AgentManagerError",
    "AgentManagerService",
    "AgentNotFoundError",
    "AgentPage",
    "AgentPolicyError",
    "AgentProfileInput",
    "AgentProfileResponse",
    "AgentProfileUpdate",
    "AgentResponse",
    "AgentSelectionRequest",
    "AgentSelectionResponse",
    "AgentSelectionService",
    "AgentStatus",
    "AgentType",
    "AgentUpdate",
    "AgentValidationError",
    "DEFAULT_PI_OLLAMA_AGENT_NAME",
    "DEFAULT_PI_OLLAMA_AGENT_SLUG",
]
