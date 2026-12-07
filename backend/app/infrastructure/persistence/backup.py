"""Consistent SQLite backups, integrity checks, and guarded restoration."""

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from app.infrastructure.persistence.exceptions import BackupError, RestoreError


def _resolved(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def _open_read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f"SQLite file does not exist: {path}")
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5.0)


def verify_integrity(database_path: str | Path) -> None:
    """Run SQLite integrity_check without creating a missing file."""
    path = _resolved(database_path)
    try:
        with closing(_open_read_only(path)) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()
        if result != ("ok",):
            raise BackupError(f"SQLite integrity_check failed: {result}")
    except BackupError:
        raise
    except Exception as exc:
        raise BackupError("Unable to verify SQLite database integrity") from exc


def create_backup(source_path: str | Path, backup_path: str | Path) -> Path:
    """Create a consistent backup using SQLite's online backup API.

    Existing destinations and source==destination are rejected. The destination
    parent is created because this function is an explicit file operation.
    """
    source = _resolved(source_path)
    destination = _resolved(backup_path)
    if _same_path(source, destination):
        raise BackupError("Backup destination must differ from the source database")
    if destination.exists():
        raise BackupError("Backup destination already exists")
    if not source.is_file():
        raise BackupError("Source database does not exist")

    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(_open_read_only(source)) as source_connection, closing(
            sqlite3.connect(str(destination))
        ) as target_connection:
            source_connection.backup(target_connection)
            target_connection.commit()
        verify_integrity(destination)
        return destination
    except Exception as exc:
        destination.unlink(missing_ok=True)
        if isinstance(exc, BackupError):
            raise
        raise BackupError("Unable to create a consistent SQLite backup") from exc


def restore_backup(
    backup_path: str | Path,
    destination_path: str | Path,
    *,
    active_database_path: str | Path,
    overwrite: bool = False,
) -> Path:
    """Restore to an explicit destination, never to the active DB path.

    Existing destinations require ``overwrite=True``. Restoration is staged in
    the destination directory, integrity-checked, then atomically replaced.
    """
    backup = _resolved(backup_path)
    destination = _resolved(destination_path)
    active = _resolved(active_database_path)
    if _same_path(destination, active):
        raise RestoreError("Refusing to restore over the active database")
    if _same_path(backup, destination):
        raise RestoreError("Restore destination must differ from the backup")
    if not backup.is_file():
        raise RestoreError("Backup file does not exist")
    if destination.exists() and not overwrite:
        raise RestoreError("Restore destination exists; explicit overwrite is required")
    if Path(f"{destination}-wal").exists() or Path(f"{destination}-shm").exists():
        raise RestoreError("Restore destination has SQLite sidecar files; refusing replacement")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=".saturn-restore-",
            suffix=".sqlite3",
            dir=destination.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

        with closing(_open_read_only(backup)) as source_connection, closing(
            sqlite3.connect(str(temporary_path))
        ) as target_connection:
            source_connection.backup(target_connection)
            target_connection.commit()
        verify_integrity(temporary_path)
        os.replace(temporary_path, destination)
        return destination
    except Exception as exc:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        if isinstance(exc, RestoreError):
            raise
        raise RestoreError("Unable to restore SQLite backup") from exc
