"""Execution policy and lifecycle errors."""


class ExecutionError(RuntimeError):
    """Base execution error."""


class ExecutionNotFoundError(ExecutionError):
    """Execution or evidence was not found."""


class ExecutionConflictError(ExecutionError):
    """Execution is not in a state that permits the requested operation."""


class ExecutionPolicyError(ExecutionError):
    """Policy denied authorization or execution."""


class ExecutionValidationError(ExecutionError):
    """Execution output or evidence failed deterministic validation."""
