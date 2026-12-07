"""HTTP dependencies shared by persistence-backed read endpoints."""

from collections.abc import Iterator

from fastapi import HTTPException

from app.infrastructure.persistence.database import Database, open_existing_database
from app.infrastructure.persistence.exceptions import DatabaseConnectionError


def get_existing_database() -> Iterator[Database]:
    """Open and close the configured database without creating it."""
    try:
        database = open_existing_database()
    except DatabaseConnectionError as exc:
        raise HTTPException(
            status_code=503,
            detail="Factory persistence is not initialized",
        ) from exc
    try:
        yield database
    finally:
        database.close()
