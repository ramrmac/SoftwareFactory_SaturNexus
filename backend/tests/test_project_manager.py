"""Project Manager tests; SQLite paths are always temporary or in-memory."""

from contextlib import closing
from pathlib import Path
import sqlite3
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from app.api.dependencies import get_existing_database
from app.core.config import get_settings
from app.infrastructure.persistence.database import Database, create_database, open_existing_database
from app.main import app
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.models import EventRecord
from app.modules.project_manager.contracts import (
    ProjectCreate,
    ProjectFilters,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
)
from app.modules.project_manager.exceptions import ProjectArchivedError, ProjectConflictError
from app.modules.project_manager.models import ProjectRecord
from app.modules.project_manager.service import ProjectManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


def _migrated_database(path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    get_settings.cache_clear()
    return create_database(path)


def _projects(database: Database) -> list[ProjectRecord]:
    with database.session() as session:
        return list(session.scalars(select(ProjectRecord)))


def _events(database: Database) -> list[EventRecord]:
    with database.session() as session:
        return list(session.scalars(select(EventRecord).order_by(EventRecord.recorded_at)))


def test_project_creation_assigns_global_uuid_and_normalizes_slug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "create.sqlite3", monkeypatch)
    manager = ProjectManager()
    try:
        created = manager.create_project(database, ProjectCreate(name="  Arbol / Platform Q2  "))
        assert created.global_project_id is not None
        assert created.slug == "arbol-platform-q2"
        assert created.name == "Arbol / Platform Q2"
        assert created.status is ProjectStatus.ACTIVE
        assert created.archived_at is None
        assert "id" not in ProjectResponse.model_fields
        event = _events(database)[0]
        assert event.event_type == "project.created"
        assert event.source_module == "project_manager"
        assert event.payload["global_project_id"] == str(created.global_project_id)
    finally:
        database.close()


def test_global_project_uuid_survives_reopening_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "persistent.sqlite3"
    database = _migrated_database(path, monkeypatch)
    created = ProjectManager().create_project(database, ProjectCreate(name="Persistent Project"))
    database.close()

    reopened = open_existing_database(path)
    try:
        loaded = ProjectManager().get_project(reopened, created.global_project_id)
        assert loaded.global_project_id == created.global_project_id
        assert loaded.slug == created.slug
    finally:
        reopened.close()


def test_slug_collisions_are_rejected_after_deterministic_normalization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "slug.sqlite3", monkeypatch)
    manager = ProjectManager()
    try:
        manager.create_project(database, ProjectCreate(name="Signal Graph"))
        with pytest.raises(ProjectConflictError, match="slug"):
            manager.create_project(database, ProjectCreate(name="Another", slug="SIGNAL---GRAPH"))
        assert len(_projects(database)) == 1
    finally:
        database.close()


def test_invalid_project_inputs_and_immutable_identity_field_are_rejected() -> None:
    invalid_inputs = (
        {"name": "   "},
        {"name": "Valid", "slug": "!!!"},
        {"name": "Valid", "root_path": "relative/project"},
        {"name": "Valid", "description": "x" * 4_001},
        {"name": "Valid", "root_path": "x" * 1_025},
    )
    for values in invalid_inputs:
        with pytest.raises(ValidationError):
            ProjectCreate(**values)

    with pytest.raises(ValidationError):
        ProjectUpdate.model_validate({"global_project_id": str(uuid4())})
    with pytest.raises(ValidationError):
        ProjectUpdate.model_validate({"name": None})


def test_metadata_update_preserves_global_uuid_and_emits_changed_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "update.sqlite3", monkeypatch)
    manager = ProjectManager()
    root_path = str(tmp_path / "metadata-only-root")
    try:
        created = manager.create_project(database, ProjectCreate(name="  Arbol / Platform Q2  "))
        updated = manager.update_project(
            database,
            created.global_project_id,
            ProjectUpdate(
                name="After",
                slug="After---Name",
                description="  description  ",
                root_path=root_path,
            ),
        )
        assert updated.global_project_id == created.global_project_id
        assert updated.slug == "after-name"
        assert updated.description == "description"
        assert updated.root_path == root_path
        assert updated.updated_at >= created.updated_at
        assert not Path(root_path).exists()
        event = _events(database)[-1]
        assert event.event_type == "project.updated"
        assert set(event.payload["changed_fields"]) == {"name", "slug", "description", "root_path"}
        assert "root_path" not in event.payload
    finally:
        database.close()


def test_archive_restore_keeps_same_identity_and_emits_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "lifecycle.sqlite3", monkeypatch)
    manager = ProjectManager()
    correlation_id = uuid4()
    try:
        created = manager.create_project(
            database,
            ProjectCreate(name="Lifecycle"),
            correlation_id=correlation_id,
        )
        archived = manager.archive_project(
            database,
            created.global_project_id,
            correlation_id=correlation_id,
        )
        restored = manager.restore_project(
            database,
            created.global_project_id,
            correlation_id=correlation_id,
        )
        assert archived.status is ProjectStatus.ARCHIVED
        assert archived.archived_at is not None
        assert restored.status is ProjectStatus.ACTIVE
        assert restored.archived_at is None
        assert restored.global_project_id == created.global_project_id
        emitted = _events(database)
        assert [event.event_type for event in emitted] == [
            "project.created",
            "project.archived",
            "project.restored",
        ]
        assert all(event.correlation_id == str(correlation_id) for event in emitted)
    finally:
        database.close()


def test_archived_projects_reject_update_and_invalid_lifecycle_repeats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "archived.sqlite3", monkeypatch)
    manager = ProjectManager()
    try:
        created = manager.create_project(database, ProjectCreate(name="  Arbol / Platform Q2  "))
        manager.archive_project(database, created.global_project_id)
        with pytest.raises(ProjectArchivedError):
            manager.update_project(
                database,
                created.global_project_id,
                ProjectUpdate(name="Cannot change"),
            )
        with pytest.raises(ProjectConflictError):
            manager.archive_project(database, created.global_project_id)
        manager.restore_project(database, created.global_project_id)
        with pytest.raises(ProjectConflictError):
            manager.restore_project(database, created.global_project_id)
    finally:
        database.close()


def test_projects_emit_domain_events_through_existing_event_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "events.sqlite3", monkeypatch)
    manager = ProjectManager()
    try:
        record = manager.create_project(database, ProjectCreate(name="Events"))
        manager.update_project(database, record.global_project_id, ProjectUpdate(description="updated"))
        manager.archive_project(database, record.global_project_id)
        manager.restore_project(database, record.global_project_id)
        events = _events(database)
        assert [event.event_type for event in events] == [
            "project.created",
            "project.updated",
            "project.archived",
            "project.restored",
        ]
        assert all(event.payload["global_project_id"] == str(record.global_project_id) for event in events)
    finally:
        database.close()


def test_project_and_event_insert_rollback_as_one_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "atomic.sqlite3", monkeypatch)

    class FailingEventService:
        def record(self, _session: object, _event: EventCreate) -> None:
            raise RuntimeError("injected event failure")

    manager = ProjectManager(event_service=FailingEventService())
    try:
        with pytest.raises(RuntimeError, match="injected event failure"):
            manager.create_project(database, ProjectCreate(name="Must rollback"))
        assert _projects(database) == []
        assert _events(database) == []
    finally:
        database.close()


def test_project_queries_filter_status_and_paginate_stably(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "query.sqlite3", monkeypatch)
    manager = ProjectManager()
    try:
        one = manager.create_project(database, ProjectCreate(name="One"))
        manager.create_project(database, ProjectCreate(name="Two"))
        manager.create_project(database, ProjectCreate(name="Three"))
        manager.archive_project(database, one.global_project_id)

        active = manager.list_projects(database, ProjectFilters(status=ProjectStatus.ACTIVE, limit=1))
        next_active = manager.list_projects(
            database,
            ProjectFilters(status=ProjectStatus.ACTIVE, limit=1, offset=1),
        )
        archived = manager.list_projects(database, ProjectFilters(status=ProjectStatus.ARCHIVED))
        assert active.total == 2 and len(active.items) == 1
        assert next_active.items[0].global_project_id != active.items[0].global_project_id
        assert archived.total == 1 and archived.items[0].global_project_id == one.global_project_id
    finally:
        database.close()


def test_project_migration_upgrade_and_downgrade_use_temp_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "project-migration.sqlite3"
    database = _migrated_database(path, monkeypatch)
    database.close()
    config = Config(str(ALEMBIC_INI))
    command.downgrade(config, "0003_project_registry")
    with closing(sqlite3.connect(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"alembic_version", "factory_identity", "event_records", "projects"} <= tables
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0003_project_registry",
        )

    command.downgrade(config, "0002_factory_identity_events")
    with closing(sqlite3.connect(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "projects" not in tables
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0002_factory_identity_events",
        )
    command.upgrade(config, "head")


def test_projects_api_lifecycle_and_foundation_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "api-projects.sqlite3", monkeypatch)
    app.dependency_overrides[get_existing_database] = lambda: database
    client = TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    )
    try:
        created_response = client.post(
            "/api/v1/projects",
            json={"name": "API Project"},
            headers={"X-Correlation-ID": str(uuid4())},
        )
        assert created_response.status_code == 201
        created = created_response.json()
        project_id = created["global_project_id"]
        assert client.get(f"/api/v1/projects/{project_id}").status_code == 200
        assert client.patch(
            f"/api/v1/projects/{project_id}",
            json={"description": "Changed"},
        ).status_code == 200
        assert client.get("/api/v1/projects?status=ACTIVE&limit=10").json()["total"] == 1
        assert client.post("/api/v1/projects", json={"name": "Duplicate", "slug": "api-project"}).status_code == 409
        assert client.post(f"/api/v1/projects/{project_id}/archive").status_code == 200
        assert client.patch(f"/api/v1/projects/{project_id}", json={"name": "Archived"}).status_code == 409
        assert client.post(f"/api/v1/projects/{project_id}/restore").status_code == 200
        assert client.get("/api/v1/projects/not-a-uuid").status_code == 422

        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/factory").status_code == 404
        assert client.get("/api/v1/events").status_code == 200
        preflight = client.options(
            "/api/v1/projects",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-correlation-id",
            },
        )
        assert preflight.status_code == 200
    finally:
        app.dependency_overrides.pop(get_existing_database, None)
        database.close()


def test_root_path_is_only_metadata_and_never_touches_external_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _migrated_database(tmp_path / "root-metadata.sqlite3", monkeypatch)
    external_path = tmp_path / "external" / "not-created"
    try:
        project = ProjectManager().create_project(
            database,
            ProjectCreate(name="External metadata", root_path=str(external_path)),
        )
        assert project.root_path == str(external_path)
        assert not external_path.exists()
    finally:
        database.close()


def test_project_queries_do_not_create_missing_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_database = tmp_path / "must-not-exist.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(missing_database))
    get_settings.cache_clear()
    client = TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    )
    try:
        assert client.get("/api/v1/projects").status_code == 503
        assert client.get(f"/api/v1/projects/{uuid4()}").status_code == 503
        assert client.get("/api/v1/health").status_code == 503
        assert not missing_database.exists()
    finally:
        get_settings.cache_clear()
