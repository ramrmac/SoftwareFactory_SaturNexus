"""Domain exceptions for Agent Development Workflow (Foundation 1K)."""


class DevelopmentWorkflowError(RuntimeError):
    """Base error for Agent Development Workflow operations."""


class WorkflowNotFoundError(DevelopmentWorkflowError):
    """Raised when a workflow, task, project, or workspace cannot be found."""


class WorkflowConflictError(DevelopmentWorkflowError):
    """Raised on invalid state transitions or duplicate active workflows."""


class WorkflowValidationError(DevelopmentWorkflowError):
    """Raised when structured agent output or workflow inputs fail strict validation."""


class WorkflowPolicyError(DevelopmentWorkflowError):
    """Raised when policy, workspace, or agent constraints forbid the workflow."""
