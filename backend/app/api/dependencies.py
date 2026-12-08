"""HTTP dependencies shared by persistence-backed read endpoints."""

from collections.abc import Iterator

from fastapi import HTTPException, Request

from app.infrastructure.persistence.database import Database, open_existing_database
from app.infrastructure.persistence.exceptions import DatabaseConnectionError


def get_existing_database(request: Request) -> Iterator[Database]:
    """Use the lifespan-owned DB, or open/close one explicitly in tests."""
    lifespan_database = getattr(request.app.state, "database", None)
    if lifespan_database is not None:
        yield lifespan_database
        return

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
