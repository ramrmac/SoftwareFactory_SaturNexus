"""Task Manager domain errors."""


class TaskManagerError(RuntimeError):
    """Base error for task lifecycle operations."""


class TaskNotFoundError(TaskManagerError):
    """Raised when a task UUID does not exist."""


class TaskProjectNotFoundError(TaskManagerError):
    """Raised when the owning project does not exist."""


class TaskConflictError(TaskManagerError):
    """Raised for invalid lifecycle transitions or project-state conflicts."""


class TaskValidationError(TaskManagerError):
    """Raised when a task command is semantically invalid."""
