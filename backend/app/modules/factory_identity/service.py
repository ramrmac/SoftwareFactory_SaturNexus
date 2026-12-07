"""Explicit, idempotent factory identity initialization and queries."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.infrastructure.persistence.database import Database
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService
from app.modules.factory_identity.contracts import FactoryIdentityResponse
from app.modules.factory_identity.models import FactoryIdentityRecord
from app.modules.factory_identity.repository import (
    FactoryIdentityRepository,
    SqlAlchemyFactoryIdentityRepository,
)

FACTORY_NAME = "Saturn Nexus"


class FactoryIdentityError(RuntimeError):
    """Base class for factory identity service errors."""


class FactoryIdentityNotFoundError(FactoryIdentityError):
    """Raised when identity has not been explicitly initialized."""


class FactoryIdentityInconsistencyError(FactoryIdentityError):
    """Raised when more than one identity or an invalid singleton is present."""


class FactoryIdentityService:
    """Own the single persistent identity for a Saturn Nexus installation."""

    SINGLETON_KEY = "installation"

    def __init__(
        self,
        repository: FactoryIdentityRepository | None = None,
        event_service: EventService | None = None,
    ) -> None:
        self._repository = repository or SqlAlchemyFactoryIdentityRepository()
        self._event_service = event_service or EventService()

    def initialize(self, database: Database) -> FactoryIdentityResponse:
        """Create identity and its two foundation events atomically, or return it."""
        try:
            with database.session() as session:
                existing = self._single_identity(session)
                if existing is not None:
                    return FactoryIdentityResponse.model_validate(existing)

                now = datetime.now(UTC)
                identity = FactoryIdentityRecord(
                    factory_id=str(uuid4()),
                    singleton_key=self.SINGLETON_KEY,
                    name=FACTORY_NAME,
                    system_version=get_settings().app_version,
                    created_at=now,
                    updated_at=now,
                )
                self._repository.add(session, identity)
                session.flush()

                correlation_id = uuid4()
                created_event = self._event_service.record(
                    session,
                    EventCreate(
                        event_type="factory.identity.created",
                        source_module="factory_identity",
                        correlation_id=correlation_id,
                        payload={"factory_id": identity.factory_id, "name": identity.name},
                    ),
                )
                self._event_service.record(
                    session,
                    EventCreate(
                        event_type="factory.initialized",
                        source_module="factory_identity",
                        correlation_id=correlation_id,
                        causation_id=created_event.event_id,
                        payload={"factory_id": identity.factory_id},
                    ),
                )
                return FactoryIdentityResponse.model_validate(identity)
        except IntegrityError:
            # A concurrent initializer may win the singleton unique constraint.
            with database.session() as session:
                existing = self._single_identity(session)
                if existing is not None:
                    return FactoryIdentityResponse.model_validate(existing)
            raise

    def get(self, database: Database) -> FactoryIdentityResponse:
        """Read identity without initializing or creating a database."""
        with database.session() as session:
            identity = self._single_identity(session)
            if identity is None:
                raise FactoryIdentityNotFoundError("Factory identity has not been initialized")
            return FactoryIdentityResponse.model_validate(identity)

    def update_name(self, database: Database, name: str) -> FactoryIdentityResponse:
        """Explicitly rename the installation and record the update atomically."""
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > 120:
            raise ValueError("name must contain 1 to 120 non-whitespace characters")

        with database.session() as session:
            identity = self._single_identity(session)
            if identity is None:
                raise FactoryIdentityNotFoundError("Factory identity has not been initialized")
            if identity.name == normalized_name:
                return FactoryIdentityResponse.model_validate(identity)

            old_name = identity.name
            identity.name = normalized_name
            identity.updated_at = datetime.now(UTC)
            session.flush()
            self._event_service.record(
                session,
                EventCreate(
                    event_type="factory.identity.updated",
                    source_module="factory_identity",
                    payload={
                        "factory_id": identity.factory_id,
                        "previous_name": old_name,
                        "name": normalized_name,
                    },
                ),
            )
            return FactoryIdentityResponse.model_validate(identity)

    def _single_identity(self, session: Session) -> FactoryIdentityRecord | None:
        rows = self._repository.list_all(session)
        if len(rows) > 1:
            raise FactoryIdentityInconsistencyError("Multiple factory identities were found")
        if not rows:
            return None
        if rows[0].singleton_key != self.SINGLETON_KEY:
            raise FactoryIdentityInconsistencyError("Factory identity singleton key is invalid")
        return rows[0]
