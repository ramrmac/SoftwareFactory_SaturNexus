"""SQLite engine construction and path resolution without import-time I/O."""

from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config import PROJECT_ROOT

DEFAULT_BUSY_TIMEOUT_MS = 5_000


def resolve_database_path(
    database_path: str | Path,
    *,
    project_root: Path = PROJECT_ROOT,
) -> Path | str:
    """Resolve relative paths from the repository root, independent of CWD."""
    raw_path = str(database_path)
    if raw_path == ":memory:":
        return raw_path

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return path.resolve()


def sqlite_url(database_path: str | Path) -> URL:
    """Build a SQLAlchemy URL for an absolute SQLite path or in-memory DB."""
    resolved = resolve_database_path(database_path)
    return URL.create("sqlite+pysqlite", database=str(resolved))


def create_database_engine(
    database_path: str | Path,
    *,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> Engine:
    """Construct a lazy engine; this function does not create directories or files."""
    resolved = resolve_database_path(database_path)
    in_memory = resolved == ":memory:"
    if busy_timeout_ms < 0:
        raise ValueError("busy_timeout_ms must be non-negative")

    engine = create_engine(
        sqlite_url(resolved),
        connect_args={
            "check_same_thread": False,
            "timeout": busy_timeout_ms / 1_000,
        },
        poolclass=StaticPool if in_memory else NullPool,
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite_connection(dbapi_connection: object, _record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(f"PRAGMA busy_timeout={busy_timeout_ms}")
        finally:
            cursor.close()

    return engine
