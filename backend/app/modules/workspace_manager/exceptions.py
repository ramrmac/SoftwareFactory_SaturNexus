"""Workspace registry and filesystem policy errors."""


class WorkspaceError(RuntimeError):
    """Base workspace error."""


class WorkspaceNotFoundError(WorkspaceError):
    """Workspace or context evidence was not found."""


class WorkspaceConflictError(WorkspaceError):
    """Workspace state does not permit the requested operation."""


class WorkspaceValidationError(WorkspaceError):
    """Workspace configuration or requested input is invalid."""


class WorkspaceAccessError(WorkspaceError):
    """A filesystem operation was denied by workspace policy."""


class WorkspaceLimitError(WorkspaceError):
    """A workspace read exceeded a configured safety limit."""
