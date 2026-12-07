"""Read/append-only event repository contract and SQLAlchemy implementation."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.event_system.contracts import EventFilter
from app.modules.event_system.models import EventRecord


class EventCausationError(ValueError):
    """Raised when causation_id does not identify an already persisted event."""


class EventRepository(Protocol):
    """Append and query events; intentionally exposes no update or delete method."""

    def append(self, session: Session, event: EventRecord) -> None:
        """Add an event to the caller's transaction."""
        ...

    def get(self, session: Session, event_id: UUID) -> EventRecord | None:
        """Return an event by UUID."""
        ...

    def query(self, session: Session, filters: EventFilter) -> tuple[Sequence[EventRecord], int]:
        """Return a stable, filtered page and its total count."""
        ...


class SqlAlchemyEventRepository:
    """SQLAlchemy event repository that shares its caller's session/transaction."""

    def append(self, session: Session, event: EventRecord) -> None:
        if event.causation_id is not None and session.get(EventRecord, event.causation_id) is None:
            raise EventCausationError("causation_id must identify an existing event")
        session.add(event)
        session.flush()

    def get(self, session: Session, event_id: UUID) -> EventRecord | None:
        return session.get(EventRecord, str(event_id))

    def query(self, session: Session, filters: EventFilter) -> tuple[Sequence[EventRecord], int]:
        statement = select(EventRecord)
        if filters.event_type is not None:
            statement = statement.where(EventRecord.event_type == filters.event_type)
        if filters.source_module is not None:
            statement = statement.where(EventRecord.source_module == filters.source_module)
        if filters.correlation_id is not None:
            statement = statement.where(EventRecord.correlation_id == str(filters.correlation_id))
        if filters.occurred_from is not None:
            statement = statement.where(EventRecord.occurred_at >= filters.occurred_from)
        if filters.occurred_to is not None:
            statement = statement.where(EventRecord.occurred_at <= filters.occurred_to)

        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.scalars(
            statement.order_by(
                EventRecord.occurred_at,
                EventRecord.recorded_at,
                EventRecord.event_id,
            )
            .limit(filters.limit)
            .offset(filters.offset)
        ).all()
        return tuple(rows), total
