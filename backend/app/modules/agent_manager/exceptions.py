"""Domain exceptions for Agent Manager."""


class AgentManagerError(RuntimeError):
    """Base error for Agent Manager operations."""


class AgentNotFoundError(AgentManagerError):
    """Raised when an agent or its profile/capabilities cannot be found."""


class AgentConflictError(AgentManagerError):
    """Raised when an agent UUID or slug conflicts with an existing record."""


class AgentValidationError(AgentManagerError):
    """Raised when an agent definition, profile, or capability is invalid."""


class AgentPolicyError(AgentManagerError):
    """Raised when an operation violates safety or authorization boundaries."""
