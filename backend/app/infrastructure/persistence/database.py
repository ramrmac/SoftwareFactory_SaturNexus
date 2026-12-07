"""Explicit database lifecycle; importing this module performs no I/O."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import PROJECT_ROOT, get_settings
from app.infrastructure.persistence.engine import create_database_engine, resolve_database_path
from app.infrastructure.persistence.exceptions import (
    DatabaseConnectionError,
    DatabaseNotFoundError,
)
from app.infrastructure.persistence.session import create_session_factory, session_scope


@dataclass(slots=True)
class Database:
    """Owned engine and session factory returned by explicit database creation."""

    engine: Engine
    session_factory: sessionmaker[Session]
    path: Path | str

    def session(self) -> AbstractContextManager[Session]:
        """Open a commit/rollback-managed session scope."""
        return session_scope(self.session_factory)

    def close(self) -> None:
        """Dispose the engine and release its connections."""
        self.engine.dispose()


def create_database(
    database_path: str | Path | None = None,
    *,
    project_root: Path | None = None,
) -> Database:
    """Explicitly create/open the configured SQLite file and return its owner.

    Parent directories are created only by this explicit call. Schema creation is
    managed by Alembic and is deliberately not performed here.
    """
    configured_path = database_path if database_path is not None else get_settings().database_path
    resolved = resolve_database_path(
        configured_path,
        project_root=project_root if project_root is not None else PROJECT_ROOT,
    )
    if resolved != ":memory:":
        assert isinstance(resolved, Path)
        resolved.parent.mkdir(parents=True, exist_ok=True)

    engine = create_database_engine(resolved)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
    except Exception as exc:
        engine.dispose()
        raise DatabaseConnectionError("Unable to open configured SQLite database") from exc

    return Database(engine=engine, session_factory=create_session_factory(engine), path=resolved)


def open_existing_database(
    database_path: str | Path | None = None,
    *,
    project_root: Path | None = None,
) -> Database:
    """Open an existing database without creating a directory or file."""
    configured_path = database_path if database_path is not None else get_settings().database_path
    resolved = resolve_database_path(
        configured_path,
        project_root=project_root if project_root is not None else PROJECT_ROOT,
    )
    if resolved == ":memory:":
        raise DatabaseNotFoundError("An in-memory database requires an explicitly owned Database")
    assert isinstance(resolved, Path)
    if not resolved.is_file():
        raise DatabaseNotFoundError("Configured SQLite database does not exist")

    engine = create_database_engine(resolved)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
    except Exception as exc:
        engine.dispose()
        raise DatabaseConnectionError("Unable to open configured SQLite database") from exc
    return Database(engine=engine, session_factory=create_session_factory(engine), path=resolved)
