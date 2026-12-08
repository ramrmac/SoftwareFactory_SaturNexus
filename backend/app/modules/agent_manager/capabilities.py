"""Capability catalog and validation for Agent Manager."""

from app.modules.agent_manager.contracts import (
    AgentCapabilityInput,
    AgentCapabilityResponse,
    AgentStatus,
    IMPLEMENTED_CAPABILITIES,
    KNOWN_CAPABILITY_DESCRIPTIONS,
    PROHIBITED_CAPABILITIES,
)
from app.modules.agent_manager.exceptions import AgentValidationError
from app.modules.agent_manager.models import AgentCapabilityRecord


class AgentCapabilityRegistry:
    """Validates and maps declared agent capabilities against implemented support."""

    def validate_capability_inputs(
        self,
        capabilities: tuple[AgentCapabilityInput, ...],
    ) -> list[tuple[str, str, bool]]:
        if not capabilities:
            raise AgentValidationError("At least one capability must be declared")

        seen: set[str] = set()
        normalized: list[tuple[str, str, bool]] = []
        for item in capabilities:
            code = item.capability_code
            if code in seen:
                raise AgentValidationError(f"Duplicate capability declared: {code}")
            seen.add(code)

            if code in PROHIBITED_CAPABILITIES:
                raise AgentValidationError(
                    f"Capability '{code}' is prohibited in this foundation"
                )
            if code not in KNOWN_CAPABILITY_DESCRIPTIONS:
                raise AgentValidationError(f"Unknown capability: {code}")

            if item.available and code not in IMPLEMENTED_CAPABILITIES:
                raise AgentValidationError(
                    f"Capability '{code}' cannot be marked available without a verified implementation"
                )

            description = (item.description or KNOWN_CAPABILITY_DESCRIPTIONS[code]).strip()
            normalized.append((code, description, item.available))

        return sorted(normalized, key=lambda entry: entry[0])

    def to_response(
        self,
        record: AgentCapabilityRecord,
        *,
        agent_status: AgentStatus,
    ) -> AgentCapabilityResponse:
        implemented = record.capability_code in IMPLEMENTED_CAPABILITIES
        executable = bool(
            record.available and implemented and agent_status is AgentStatus.ENABLED
        )
        return AgentCapabilityResponse(
            capability_code=record.capability_code,
            description=record.description,
            available=record.available,
            implemented=implemented,
            executable=executable,
            updated_at=record.updated_at,
        )
