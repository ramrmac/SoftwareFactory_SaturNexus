"""Event append and query services; all writes join the supplied transaction."""

from datetime import UTC, datetime
import json
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.modules.event_system.contracts import EventCreate, EventEnvelope, EventFilter, EventPage
from app.modules.event_system.models import EventRecord
from app.modules.event_system.repository import EventRepository, SqlAlchemyEventRepository


class EventService:
    """Persist and query versioned event envelopes."""

    def __init__(self, repository: EventRepository | None = None) -> None:
        self._repository = repository or SqlAlchemyEventRepository()

    def record(self, session: Session, event: EventCreate) -> EventEnvelope:
        """Append the event without committing; caller owns transaction boundary."""
        validated = EventCreate.model_validate(event.model_dump())
        row = EventRecord(
            event_id=str(uuid4()),
            event_type=validated.event_type,
            occurred_at=validated.occurred_at,
            recorded_at=datetime.now(UTC),
            source_module=validated.source_module,
            correlation_id=str(validated.correlation_id),
            causation_id=str(validated.causation_id) if validated.causation_id is not None else None,
            schema_version=validated.schema_version,
            payload=json.loads(json.dumps(validated.payload, ensure_ascii=False, allow_nan=False)),
        )
        self._repository.append(session, row)
        return EventEnvelope.model_validate(row)

    def get(self, session: Session, event_id: UUID) -> EventEnvelope | None:
        """Retrieve one event by identifier."""
        row = self._repository.get(session, event_id)
        return EventEnvelope.model_validate(row) if row is not None else None

    def query(self, session: Session, filters: EventFilter) -> EventPage:
        """Retrieve a filtered event page in stable chronological order."""
        rows, total = self._repository.query(session, filters)
        return EventPage(
            items=tuple(EventEnvelope.model_validate(row) for row in rows),
            total=total,
            limit=filters.limit,
            offset=filters.offset,
        )
