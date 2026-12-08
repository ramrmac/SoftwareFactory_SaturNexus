"""Domain exceptions for Workspace Change Manager."""


class WorkspaceChangeError(RuntimeError):
    """Base error for Workspace Change Manager operations."""


class WorkspaceChangeNotFoundError(WorkspaceChangeError):
    """Raised when a proposal, workspace, or project cannot be found."""


class WorkspaceChangeConflictError(WorkspaceChangeError):
    """Raised on invalid state transitions, stale targets, or duplicate application."""


class WorkspaceChangeValidationError(WorkspaceChangeError):
    """Raised when paths, UTF-8 encoding, limits, or operations are invalid."""


class WorkspaceChangeAccessError(WorkspaceChangeError):
    """Raised when workspace/project boundaries or human review rules forbid the action."""
