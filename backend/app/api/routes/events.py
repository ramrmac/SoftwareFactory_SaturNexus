"""Read-only, bounded event query endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.infrastructure.persistence.database import Database
from app.modules.event_system.contracts import EventEnvelope, EventFilter, EventPage
from app.modules.event_system.service import EventService

router = APIRouter()
_event_service = EventService()


def parse_event_filter(
    event_type: str | None = Query(default=None, max_length=128),
    source_module: str | None = Query(default=None, max_length=64),
    correlation_id: UUID | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> EventFilter:
    """Validate normalized event filters and an ordered UTC interval."""
    try:
        return EventFilter(
            event_type=event_type,
            source_module=source_module,
            correlation_id=correlation_id,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
            limit=limit,
            offset=offset,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Event filters are invalid") from exc


@router.get("", response_model=EventPage, summary="Query persistent factory events")
def list_events(
    filters: EventFilter = Depends(parse_event_filter),
    database: Database = Depends(get_existing_database),
) -> EventPage:
    """Return an immutable, chronologically ordered event page."""
    try:
        with database.session() as session:
            return _event_service.query(session, filters)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Factory persistence is unavailable") from exc


@router.get("/{event_id}", response_model=EventEnvelope, summary="Get an event by identifier")
def get_event(
    event_id: UUID,
    database: Database = Depends(get_existing_database),
) -> EventEnvelope:
    """Return one event without exposing database or filesystem details."""
    try:
        with database.session() as session:
            event = _event_service.get(session, event_id)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Factory persistence is unavailable") from exc
    if event is None:
        raise HTTPException(status_code=404, detail="Event was not found")
    return event
