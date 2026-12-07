"""Persistence errors with operation context and original causes preserved."""


class PersistenceError(RuntimeError):
    """Base exception for persistence infrastructure failures."""


class DatabaseConnectionError(PersistenceError):
    """Raised when an explicitly requested database cannot be opened."""


class BackupError(PersistenceError):
    """Raised when integrity verification or backup creation fails."""


class RestoreError(PersistenceError):
    """Raised when a backup cannot be safely restored."""
