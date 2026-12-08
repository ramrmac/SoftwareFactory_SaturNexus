"""Focused tests for the explicit Task Manager workspace association."""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError

from app.core.config import get_settings
from app.infrastructure.persistence.database import Database, create_database
from app.modules.project_manager.contracts import ProjectCreate
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import TaskCreate
from app.modules.task_manager.exceptions import TaskValidationError
from app.modules.task_manager.service import TaskManager
from app.modules.workspace_manager.contracts import WorkspaceCreate
from app.modules.workspace_manager.service import WorkspaceManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    path = tmp_path / "task_workspace.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    command.upgrade(config, "head")
    return create_database(path)


def _workspace(database: Database, project_id, root: Path, *, enable: bool = True):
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
    if enable:
        workspace = manager.enable_workspace(database, workspace.global_workspace_id).workspace
    return workspace


def _task(workspace_id) -> TaskCreate:
    return TaskCreate(
        title="TaxCalculator task",
        workspace_id=workspace_id,
        description="Read the initial workspace context.",
    )


def test_task_creation_persists_valid_workspace_association(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path, monkeypatch)
    try:
        project = ProjectManager().create_project(database, ProjectCreate(name="TaxCalculator"))
        workspace = _workspace(database, project.global_project_id, tmp_path / "workspace")

        created = TaskManager().create_task(
            database, project.global_project_id, _task(workspace.global_workspace_id)
        )

        assert created.global_workspace_id == workspace.global_workspace_id
        assert TaskManager().get_task(database, created.global_task_id).global_workspace_id == workspace.global_workspace_id
    finally:
        database.close()


def test_task_creation_rejects_missing_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path, monkeypatch)
    try:
        project = ProjectManager().create_project(database, ProjectCreate(name="TaxCalculator"))
        with pytest.raises(TaskValidationError, match="Workspace was not found"):
            TaskManager().create_task(database, project.global_project_id, _task(uuid4()))
    finally:
        database.close()


def test_task_creation_rejects_workspace_from_another_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path, monkeypatch)
    try:
        projects = ProjectManager()
        owner = projects.create_project(database, ProjectCreate(name="Owner"))
        other = projects.create_project(database, ProjectCreate(name="Other"))
        workspace = _workspace(database, other.global_project_id, tmp_path / "other-workspace")

        with pytest.raises(TaskValidationError, match="belong to the task project"):
            TaskManager().create_task(database, owner.global_project_id, _task(workspace.global_workspace_id))
    finally:
        database.close()


def test_task_create_requires_workspace_id() -> None:
    with pytest.raises(ValidationError):
        TaskCreate(title="Missing workspace")


def test_task_creation_rejects_workspace_not_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = _database(tmp_path, monkeypatch)
    try:
        project = ProjectManager().create_project(database, ProjectCreate(name="TaxCalculator"))
        workspace = _workspace(
            database, project.global_project_id, tmp_path / "disabled-workspace", enable=False
        )
        with pytest.raises(TaskValidationError, match="validated and enabled"):
            TaskManager().create_task(database, project.global_project_id, _task(workspace.global_workspace_id))
    finally:
        database.close()

