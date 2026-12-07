"""Factory identity and event tests using only per-test files or in-memory SQLite."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_existing_database
from app.core.config import get_settings
from app.infrastructure.persistence.database import Database, create_database, open_existing_database
from app.main import app
from app.modules.event_system.contracts import EventCreate, EventFilter
from app.modules.event_system.models import EventRecord
from app.modules.event_system.repository import EventCausationError
from app.modules.event_system.service import EventService
from app.modules.factory_identity.contracts import FactoryIdentityResponse
from app.modules.factory_identity.repository import SqlAlchemyFactoryIdentityRepository
from app.modules.factory_identity.service import (
    FactoryIdentityInconsistencyError,
    FactoryIdentityService,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


def _migrated_database(path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    get_settings.cache_clear()
    return create_database(path)


def _read_events(database: Database) -> list[EventRecord]:
    with database.session() as session:
        return list(session.scalars(select(EventRecord).order_by(EventRecord.recorded_at)))


def test_factory_identity_is_created_explicitly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database = _migrated_database(tmp_path / "identity.sqlite3", monkeypatch)
    service = FactoryIdentityService()
    try:
        identity = service.initialize(database)
        assert isinstance(identity, FactoryIdentityResponse)
        assert identity.factory_id is not None
        assert identity.name == "Saturn Nexus"
        assert identity.system_version == get_settings().app_version
        assert identity.created_at.tzinfo is not None
        assert identity.updated_at.tzinfo is not None
    finally:
        database.close()


def test_factory_identity_survives_a_new_database_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "identity-persistent.sqlite3"
    database = _migrated_database(path, monkeypatch)
    expected = FactoryIdentityService().initialize(database)
    database.close()

    reopened = open_existing_database(path)
    try:
        actual = FactoryIdentityService().get(reopened)
        assert actual.factory_id == expected.factory_id
        assert actual.created_at == expected.created_at
    finally:
        reopened.close()


def test_factory_initialization_is_idempotent_and_does_not_duplicate_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "idempotent.sqlite3", monkeypatch)
    service = FactoryIdentityService()
    try:
        first = service.initialize(database)
        second = service.initialize(database)
        assert first.factory_id == second.factory_id
        initial_events = _read_events(database)
        assert len(initial_events) == 2
        assert {event.event_type for event in initial_events} == {
            "factory.identity.created",
            "factory.initialized",
        }
        created = next(event for event in initial_events if event.event_type == "factory.identity.created")
        initialized = next(event for event in initial_events if event.event_type == "factory.initialized")
        assert initialized.causation_id == created.event_id

        updated = service.update_name(database, "Saturn Nexus Operations")
        assert updated.name == "Saturn Nexus Operations"
        assert updated.updated_at > updated.created_at
        service.update_name(database, "Saturn Nexus Operations")
        assert len(_read_events(database)) == 3
        assert _read_events(database)[-1].event_type == "factory.identity.updated"
    finally:
        database.close()


def test_factory_identity_service_rejects_multiple_rows() -> None:
    database = create_database(":memory:")

    class MultipleIdentityRepository:
        def list_all(self, _session: object) -> list[SimpleNamespace]:
            return [
                SimpleNamespace(singleton_key="installation"),
                SimpleNamespace(singleton_key="installation"),
            ]

        def add(self, _session: object, _identity: object) -> None:
            raise AssertionError("add must not be called for inconsistent state")

    service = FactoryIdentityService(repository=MultipleIdentityRepository())
    try:
        with pytest.raises(FactoryIdentityInconsistencyError):
            service.initialize(database)
    finally:
        database.close()


def test_events_validate_payload_and_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database = _migrated_database(tmp_path / "event-roundtrip.sqlite3", monkeypatch)
    service = EventService()
    try:
        with database.session() as session:
            created = service.record(
                session,
                EventCreate(
                    event_type="factory.configuration.changed",
                    source_module="factory_configuration",
                    payload={"setting": "retention_days", "value": 30},
                ),
            )
        with database.session() as session:
            actual = service.get(session, created.event_id)
        assert actual is not None
        assert actual.event_id == created.event_id
        assert actual.event_type == "factory.configuration.changed"
        assert actual.recorded_at.tzinfo is not None
        assert actual.payload == {"setting": "retention_days", "value": 30}

        for payload in (
            {"api_key": "must-not-be-stored"},
            {"event_type": "factory.initialized"},
            {"number": float("nan")},
            {"blob": "x" * (64 * 1024)},
        ):
            with pytest.raises(ValidationError):
                EventCreate(
                    event_type="factory.configuration.changed",
                    source_module="factory_configuration",
                    payload=payload,
                )

        with database.session() as session:
            with pytest.raises(EventCausationError):
                service.record(
                    session,
                    EventCreate(
                        event_type="factory.initialized",
                        source_module="factory_identity",
                        causation_id=uuid4(),
                        payload={},
                    ),
                )
    finally:
        database.close()


def test_event_queries_filter_and_page_in_stable_chronological_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "event-filters.sqlite3", monkeypatch)
    service = EventService()
    correlation = uuid4()
    early = datetime.now(UTC) - timedelta(minutes=2)
    try:
        with database.session() as session:
            service.record(
                session,
                EventCreate(
                    event_type="factory.identity.updated",
                    source_module="factory_identity",
                    correlation_id=correlation,
                    occurred_at=early,
                    payload={"name": "Saturn Nexus"},
                ),
            )
            service.record(
                session,
                EventCreate(
                    event_type="factory.identity.created",
                    source_module="factory_identity",
                    correlation_id=correlation,
                    payload={"factory_id": str(uuid4())},
                ),
            )
            service.record(
                session,
                EventCreate(
                    event_type="factory.configuration.changed",
                    source_module="factory_configuration",
                    payload={"setting": "mode"},
                ),
            )

        with database.session() as session:
            page = service.query(
                session,
                EventFilter(
                    source_module="factory_identity",
                    correlation_id=correlation,
                    occurred_from=early - timedelta(seconds=1),
                    limit=1,
                ),
            )
            next_page = service.query(
                session,
                EventFilter(
                    source_module="factory_identity",
                    correlation_id=correlation,
                    limit=1,
                    offset=1,
                ),
            )
            typed_page = service.query(
                session,
                EventFilter(event_type="factory.identity.created", limit=10),
            )
        assert page.total == 2 and len(page.items) == 1
        assert next_page.items[0].occurred_at >= page.items[0].occurred_at
        assert page.items[0].source_module == "factory_identity"
        assert typed_page.total == 1
    finally:
        database.close()


def test_event_rows_are_immutable_and_repository_is_append_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "immutable.sqlite3", monkeypatch)
    service = EventService()
    try:
        with database.session() as session:
            event = service.record(
                session,
                EventCreate(
                    event_type="factory.configuration.changed",
                    source_module="factory_configuration",
                    payload={"setting": "immutable"},
                ),
            )
        with pytest.raises(IntegrityError):
            with database.session() as session:
                session.execute(
                    update(EventRecord)
                    .where(EventRecord.event_id == str(event.event_id))
                    .values(payload={"setting": "changed"})
                )
        with pytest.raises(IntegrityError):
            with database.session() as session:
                session.execute(
                    delete(EventRecord).where(EventRecord.event_id == str(event.event_id))
                )
        assert not hasattr(service._repository, "update")
        assert not hasattr(service._repository, "delete")
        assert len(_read_events(database)) == 1
    finally:
        database.close()


def test_identity_and_created_events_roll_back_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "atomicity.sqlite3", monkeypatch)

    class FailingEventService:
        def record(self, _session: object, _event: EventCreate) -> None:
            raise RuntimeError("injected event write failure")

    service = FactoryIdentityService(event_service=FailingEventService())
    try:
        with pytest.raises(RuntimeError, match="injected event write failure"):
            service.initialize(database)
        with database.session() as session:
            identities = SqlAlchemyFactoryIdentityRepository().list_all(session)
            events = session.scalars(select(EventRecord)).all()
        assert len(identities) == 0
        assert events == []
    finally:
        database.close()


def test_foundation_migration_up_down_is_reversible_on_temp_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "migration-1c.sqlite3"
    database = _migrated_database(path, monkeypatch)
    FactoryIdentityService().initialize(database)
    database.close()
    config = Config(str(ALEMBIC_INI))
    command.downgrade(config, "0002_factory_identity_events")

    with closing(sqlite3.connect(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"factory_identity", "event_records", "alembic_version"} <= tables
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0002_factory_identity_events",
        )
        indexes = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert {
            "ix_event_chronology",
            "ix_event_type_chronology",
            "ix_event_source_chronology",
            "ix_event_correlation_chronology",
        } <= indexes

    command.downgrade(config, "0001_initial")
    with closing(sqlite3.connect(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "factory_identity" not in tables and "event_records" not in tables
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0001_initial",
        )
    command.upgrade(config, "head")


def test_identity_events_api_and_health_do_not_create_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_path = tmp_path / "not-created.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(missing_path))
    get_settings.cache_clear()
    client = TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    )
    try:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/factory").status_code == 503
        assert client.get("/api/v1/events").status_code == 503
        assert not missing_path.exists()

        database_path = tmp_path / "api.sqlite3"
        database = _migrated_database(database_path, monkeypatch)
        app.dependency_overrides[get_existing_database] = lambda: database
        try:
            assert client.get("/api/v1/factory").status_code == 404
            assert client.get("/api/v1/events").json()["total"] == 0
            identity = FactoryIdentityService().initialize(database)
            factory_response = client.get("/api/v1/factory")
            event_response = client.get("/api/v1/events?limit=10")
            assert factory_response.status_code == 200
            assert factory_response.json()["factory_id"] == str(identity.factory_id)
            assert event_response.status_code == 200
            assert event_response.json()["total"] == 2
            assert client.get("/api/v1/events?limit=101").status_code == 422
            assert client.get("/api/v1/health").status_code == 200
        finally:
            app.dependency_overrides.pop(get_existing_database, None)
            database.close()
    finally:
        get_settings.cache_clear()
