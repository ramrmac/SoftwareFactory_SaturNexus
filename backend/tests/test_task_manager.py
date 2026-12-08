"""Task Manager tests use only temporary SQLite databases."""

from contextlib import closing
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_existing_database
from app.core.config import get_settings
from app.infrastructure.persistence.database import Database, create_database, open_existing_database
from app.main import app
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.models import EventRecord
from app.modules.event_system.service import EventService
from app.modules.project_manager.contracts import ProjectCreate
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import (
    AcceptanceCriterion,
    TaskCompletion,
    TaskCreate,
    TaskFilters,
    TaskPriority,
    TaskResponse,
    TaskStatus,
    TaskTransition,
    TaskUpdate,
)
from app.modules.task_manager.exceptions import (
    TaskConflictError,
    TaskProjectNotFoundError,
    TaskValidationError,
)
from app.modules.task_manager.models import TaskRecord
from app.modules.task_manager.service import ALLOWED_TRANSITIONS, TaskManager
from app.modules.workspace_manager.contracts import WorkspaceCreate
from app.modules.workspace_manager.service import WorkspaceManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


def _database(path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    get_settings.cache_clear()
    return create_database(path)


def _project(database: Database, *, name: str = "Task Project"):
    return ProjectManager().create_project(database, ProjectCreate(name=name))


def _workspace(database: Database, project_id):
    root = Path(database.path).parent / f"task-workspace-{uuid4()}"
    root.mkdir(parents=True, exist_ok=True)
    manager = WorkspaceManager()
    workspace = manager.register_workspace(
        database,
        WorkspaceCreate(
            global_project_id=project_id,
            declared_path=str(root),
            confirm_registration=True,
        ),
    )
    manager.validate_workspace(database, workspace.global_workspace_id)
    return manager.enable_workspace(database, workspace.global_workspace_id).workspace


def _task(
    manager: TaskManager,
    database: Database,
    project_id,
    *,
    criteria: bool = True,
    title: str = "Task",
):
    acceptance_criteria = (
        [AcceptanceCriterion(criterion_id="done", description="Work is complete")]
        if criteria
        else []
    )
    workspace = _workspace(database, project_id)
    return manager.create_task(
        database,
        project_id,
        TaskCreate(
            title=title,
            workspace_id=workspace.global_workspace_id,
            acceptance_criteria=acceptance_criteria,
        ),
    )


def _events(database: Database, source: str = "task_manager") -> list[EventRecord]:
    with database.session() as session:
        return list(
            session.scalars(
                select(EventRecord)
                .where(EventRecord.source_module == source)
                .order_by(EventRecord.recorded_at, EventRecord.event_id)
            )
        )


def _reach_state(manager: TaskManager, database: Database, task_id, state: TaskStatus) -> None:
    paths = {
        TaskStatus.PENDING: [],
        TaskStatus.READY: [TaskStatus.READY],
        TaskStatus.IN_PROGRESS: [TaskStatus.READY, TaskStatus.IN_PROGRESS],
        TaskStatus.BLOCKED: [TaskStatus.READY, TaskStatus.BLOCKED],
    }
    for step in paths[state]:
        manager.transition_task(database, task_id, step)


def test_task_creation_assigns_stable_global_identity_and_emits_created_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "create-task.sqlite3", monkeypatch)
    try:
        project = _project(database)
        created = _task(TaskManager(), database, project.global_project_id)
        assert created.global_task_id
        assert created.global_project_id == project.global_project_id
        assert created.status is TaskStatus.PENDING
        assert created.priority is TaskPriority.P2
        assert "id" not in TaskResponse.model_fields
        event = _events(database)[0]
        assert event.event_type == "task.created"
        assert event.payload["global_task_id"] == str(created.global_task_id)
        assert event.payload["global_project_id"] == str(project.global_project_id)
    finally:
        database.close()


def test_global_task_uuid_survives_database_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "reopen-task.sqlite3"
    database = _database(path, monkeypatch)
    project = _project(database)
    created = _task(TaskManager(), database, project.global_project_id)
    database.close()
    reopened = open_existing_database(path)
    try:
        loaded = TaskManager().get_task(reopened, created.global_task_id)
        assert loaded.global_task_id == created.global_task_id
        assert loaded.global_project_id == project.global_project_id
    finally:
        reopened.close()


def test_tasks_reject_missing_or_archived_projects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "project-validity.sqlite3", monkeypatch)
    manager = TaskManager()
    try:
        with pytest.raises(TaskProjectNotFoundError):
            manager.create_task(
                database, uuid4(), TaskCreate(title="Orphan", workspace_id=uuid4())
            )
        project = _project(database)
        workspace = _workspace(database, project.global_project_id)
        ProjectManager().archive_project(database, project.global_project_id)
        with pytest.raises(TaskConflictError, match="archived"):
            manager.create_task(
                database,
                project.global_project_id,
                TaskCreate(title="Rejected", workspace_id=workspace.global_workspace_id),
            )
    finally:
        database.close()


def test_project_task_listing_is_scoped_to_one_global_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "project-scope.sqlite3", monkeypatch)
    manager = TaskManager()
    try:
        first = _project(database, name="First")
        second = _project(database, name="Second")
        _task(manager, database, first.global_project_id, title="First task")
        _task(manager, database, second.global_project_id, title="Second task")
        page = manager.list_project_tasks(database, first.global_project_id, TaskFilters())
        assert page.total == 1
        assert page.items[0].title == "First task"
        assert page.items[0].global_project_id == first.global_project_id
    finally:
        database.close()


def test_task_title_priority_and_contract_validation() -> None:
    for payload in (
        {"title": "   "},
        {"title": "x" * 201},
        {"title": "Valid", "priority": "P4"},
        {"title": "Valid", "status": "COMPLETED"},
        {"title": "Valid", "acceptance_criteria": [{"criterion_id": "dup", "description": "a"}, {"criterion_id": "DUP", "description": "b"}]},
    ):
        with pytest.raises(ValidationError):
            TaskCreate.model_validate(payload)
    with pytest.raises(ValidationError):
        TaskUpdate.model_validate({"global_project_id": str(uuid4())})
    with pytest.raises(ValidationError):
        TaskTransition(status=TaskStatus.COMPLETED)


def test_every_allowed_non_completion_transition_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "allowed-transitions.sqlite3", monkeypatch)
    manager = TaskManager()
    project = _project(database)
    try:
        for current, destinations in ALLOWED_TRANSITIONS.items():
            for destination in destinations:
                if destination is TaskStatus.COMPLETED:
                    continue
                task = _task(manager, database, project.global_project_id, title=f"{current}-{destination}")
                _reach_state(manager, database, task.global_task_id, current)
                transitioned = manager.transition_task(database, task.global_task_id, destination)
                assert transitioned.status is destination
    finally:
        database.close()


def test_invalid_transitions_and_terminal_states_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "invalid-transitions.sqlite3", monkeypatch)
    manager = TaskManager()
    project = _project(database)
    try:
        pending = _task(manager, database, project.global_project_id, title="Pending")
        with pytest.raises(TaskConflictError):
            manager.transition_task(database, pending.global_task_id, TaskStatus.IN_PROGRESS)
        with pytest.raises(TaskConflictError):
            manager.transition_task(database, pending.global_task_id, TaskStatus.PENDING)

        cancelled = manager.cancel_task(database, pending.global_task_id)
        assert cancelled.status is TaskStatus.CANCELLED
        with pytest.raises(TaskConflictError):
            manager.transition_task(database, pending.global_task_id, TaskStatus.READY)
    finally:
        database.close()


def test_completion_requires_nonempty_summary() -> None:
    with pytest.raises(ValidationError):
        TaskCompletion(completion_summary="  ", acceptance_criteria_satisfied=True)
    with pytest.raises(ValidationError):
        TaskCompletion.model_validate({"acceptance_criteria_satisfied": True})


def test_completion_requires_explicit_positive_criteria_confirmation() -> None:
    with pytest.raises(ValidationError):
        TaskCompletion(completion_summary="Result", acceptance_criteria_satisfied=False)
    with pytest.raises(ValidationError):
        TaskCompletion.model_validate({"completion_summary": "Result"})


def test_completion_requires_stored_acceptance_criteria(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "criteria-required.sqlite3", monkeypatch)
    manager = TaskManager()
    try:
        project = _project(database)
        task = _task(manager, database, project.global_project_id, criteria=False)
        manager.transition_task(database, task.global_task_id, TaskStatus.READY)
        manager.transition_task(database, task.global_task_id, TaskStatus.IN_PROGRESS)
        with pytest.raises(TaskValidationError, match="acceptance criteria"):
            manager.complete_task(
                database,
                task.global_task_id,
                TaskCompletion(completion_summary="Done", acceptance_criteria_satisfied=True),
            )
    finally:
        database.close()


def test_valid_completion_is_persisted_as_requester_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "completion.sqlite3", monkeypatch)
    manager = TaskManager()
    correlation_id = uuid4()
    try:
        project = _project(database)
        with database.session() as session:
            cause_event = session.scalar(
                select(EventRecord).where(EventRecord.source_module == "project_manager")
            )
        assert cause_event is not None
        causation_id = UUID(cause_event.event_id)
        task = _task(manager, database, project.global_project_id)
        manager.transition_task(database, task.global_task_id, TaskStatus.READY)
        manager.transition_task(database, task.global_task_id, TaskStatus.IN_PROGRESS)
        completed = manager.complete_task(
            database,
            task.global_task_id,
            TaskCompletion(
                completion_summary="Implemented and reviewed",
                acceptance_criteria_satisfied=True,
            ),
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
        assert completed.status is TaskStatus.COMPLETED
        assert completed.completed_at is not None
        assert completed.completion_summary == "Implemented and reviewed"
        assert completed.completion_declaration is not None
        assert completed.completion_declaration.declared_by == "requester"
        assert completed.completion_declaration.acceptance_criteria_satisfied is True
        completion_events = _events(database)
        completion_events = [
            event
            for event in completion_events
            if event.event_type in {"task.status_changed", "task.completed"}
            and event.correlation_id == str(correlation_id)
        ]
        assert [e.event_type for e in completion_events] == ["task.status_changed", "task.completed"]
        assert len({e.correlation_id for e in completion_events}) == 1
        assert all(e.causation_id == str(causation_id) for e in completion_events)
        assert completion_events[-1].payload["completion_declaration"] == "requester_declaration"
    finally:
        database.close()


def test_cancel_records_terminal_timestamp_and_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "cancel.sqlite3", monkeypatch)
    manager = TaskManager()
    try:
        project = _project(database)
        task = _task(manager, database, project.global_project_id)
        cancelled = manager.cancel_task(database, task.global_task_id)
        assert cancelled.status is TaskStatus.CANCELLED
        assert cancelled.cancelled_at is not None
        assert {event.event_type for event in _events(database)} == {
            "task.created",
            "task.status_changed",
            "task.cancelled",
        }
        with pytest.raises(TaskConflictError):
            manager.cancel_task(database, task.global_task_id)
    finally:
        database.close()


def test_task_events_are_atomic_and_failed_event_rolls_back_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "atomic-task.sqlite3", monkeypatch)
    project = _project(database)

    class FailingEventService:
        def record(self, _session: object, _event: EventCreate) -> None:
            raise RuntimeError("injected task event failure")

    try:
        with pytest.raises(RuntimeError, match="injected task event failure"):
            TaskManager(event_service=FailingEventService()).create_task(
                database,
                project.global_project_id,
                TaskCreate(
                    title="Creation rollback",
                    workspace_id=_workspace(database, project.global_project_id).global_workspace_id,
                ),
            )
        with database.session() as session:
            assert session.scalars(select(TaskRecord)).all() == []
        assert _events(database) == []

        manager = TaskManager()
        created = _task(manager, database, project.global_project_id, title="Transition rollback")

        class FailingSecondEventService:
            def __init__(self) -> None:
                self._calls = 0
                self._delegate = EventService()

            def record(self, session: object, event: EventCreate) -> None:
                self._calls += 1
                if self._calls == 2:
                    raise RuntimeError("injected second event failure")
                self._delegate.record(session, event)  # type: ignore[arg-type]

        failing_transition_manager = TaskManager(event_service=FailingSecondEventService())
        with pytest.raises(RuntimeError, match="injected second event failure"):
            failing_transition_manager.cancel_task(database, created.global_task_id)
        persisted = manager.get_task(database, created.global_task_id)
        assert persisted.status is TaskStatus.PENDING
        assert [event.event_type for event in _events(database)] == ["task.created"]
    finally:
        database.close()


def test_task_updates_emit_event_and_terminal_tasks_cannot_be_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "task-update.sqlite3", monkeypatch)
    manager = TaskManager()
    try:
        project = _project(database)
        task = _task(manager, database, project.global_project_id)
        updated = manager.update_task(
            database,
            task.global_task_id,
            TaskUpdate(title="Updated", priority=TaskPriority.P1),
        )
        assert updated.title == "Updated" and updated.priority is TaskPriority.P1
        assert _events(database)[-1].event_type == "task.updated"
        manager.cancel_task(database, task.global_task_id)
        with pytest.raises(TaskConflictError):
            manager.update_task(database, task.global_task_id, TaskUpdate(title="No longer editable"))
    finally:
        database.close()


def test_queries_filter_by_status_priority_and_paginate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "task-query.sqlite3", monkeypatch)
    manager = TaskManager()
    try:
        project = _project(database)
        first = _task(manager, database, project.global_project_id, title="First")
        second = manager.create_task(
            database,
            project.global_project_id,
            TaskCreate(
                title="Second",
                priority=TaskPriority.P0,
                workspace_id=_workspace(database, project.global_project_id).global_workspace_id,
            ),
        )
        manager.transition_task(database, first.global_task_id, TaskStatus.READY)
        page = manager.list_project_tasks(
            database,
            project.global_project_id,
            TaskFilters(status=TaskStatus.PENDING, priority=TaskPriority.P0),
        )
        assert page.total == 1
        assert page.items[0].global_task_id == second.global_task_id
        assert manager.list_project_tasks(
            database,
            project.global_project_id,
            TaskFilters(limit=1, offset=1),
        ).total == 2
    finally:
        database.close()


def test_sqlite_foreign_key_rejects_orphan_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "task-fk.sqlite3", monkeypatch)
    record = TaskRecord(
        global_task_id=str(uuid4()),
        global_project_id=str(uuid4()),
        title="Orphan",
        description=None,
        status=TaskStatus.PENDING,
        priority=TaskPriority.P2,
        created_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
        updated_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
        acceptance_criteria=[],
        completion_summary=None,
        completion_declaration=None,
    )
    try:
        with pytest.raises(IntegrityError):
            with database.session() as session:
                session.add(record)
                session.flush()
    finally:
        database.close()


def test_task_migration_upgrade_and_downgrade_are_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "task-migration.sqlite3"
    database = _database(path, monkeypatch)
    database.close()
    with closing(sqlite3.connect(path)) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"projects", "tasks", "event_records", "alembic_version"} <= tables
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0011_task_workspace_association",
        )
        task_fk = connection.execute("PRAGMA foreign_key_list(tasks)").fetchall()
        assert any(row[2] == "projects" and row[3] == "global_project_id" for row in task_fk)
        assert any(row[2] == "workspaces" and row[3] == "global_workspace_id" for row in task_fk)

    config = Config(str(ALEMBIC_INI))
    command.downgrade(config, "0003_project_registry")
    with closing(sqlite3.connect(path)) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "tasks" not in tables
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0003_project_registry",
        )
    command.upgrade(config, "head")


def test_task_api_lifecycle_and_previous_foundation_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path / "task-api.sqlite3", monkeypatch)
    project = _project(database)
    workspace = _workspace(database, project.global_project_id)
    app.dependency_overrides[get_existing_database] = lambda: database
    client = TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        headers={"Origin": "http://localhost:5173"},
        client=("127.0.0.1", 49152),
    )
    try:
        created = client.post(
            f"/api/v1/projects/{project.global_project_id}/tasks",
            json={
                "title": "API task",
                "workspace_id": str(workspace.global_workspace_id),
                "acceptance_criteria": [{"criterion_id": "done", "description": "Done"}],
            },
        )
        assert created.status_code == 201
        task_id = created.json()["global_task_id"]
        invalid_causation = client.post(
            f"/api/v1/projects/{project.global_project_id}/tasks",
            json={"title": "Bad causation"},
            headers={"X-Causation-ID": str(uuid4())},
        )
        assert invalid_causation.status_code == 422
        assert client.get(f"/api/v1/tasks/{task_id}").status_code == 200
        assert client.patch(f"/api/v1/tasks/{task_id}", json={"status": "READY"}).status_code == 422
        assert client.post(f"/api/v1/tasks/{task_id}/transition", json={"status": "READY"}).status_code == 200
        assert client.post(f"/api/v1/tasks/{task_id}/transition", json={"status": "IN_PROGRESS"}).status_code == 200
        assert client.post(
            f"/api/v1/tasks/{task_id}/complete",
            json={"completion_summary": "Done", "acceptance_criteria_satisfied": True},
        ).status_code == 200
        listing = client.get(
            f"/api/v1/projects/{project.global_project_id}/tasks?status=COMPLETED&priority=P2"
        )
        assert listing.status_code == 200 and listing.json()["total"] == 1
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/events").status_code == 200
        assert client.get("/api/v1/factory").status_code == 404
    finally:
        app.dependency_overrides.pop(get_existing_database, None)
        database.close()
