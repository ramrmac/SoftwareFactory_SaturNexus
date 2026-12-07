"""Project Manager domain errors mapped to safe HTTP responses by the API."""


class ProjectManagerError(RuntimeError):
    """Base error for project lifecycle operations."""


class ProjectNotFoundError(ProjectManagerError):
    """Raised when a global project identity does not exist."""


class ProjectConflictError(ProjectManagerError):
    """Raised for slug collisions or incompatible lifecycle transitions."""


class ProjectValidationError(ProjectManagerError):
    """Raised when project input cannot produce a valid canonical record."""


class ProjectArchivedError(ProjectConflictError):
    """Raised when ordinary metadata updates target an archived project."""
