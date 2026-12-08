"""Isolated persistence checks; every database is under pytest's tmp_path."""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core.config import PROJECT_ROOT
from app.infrastructure.persistence.backup import create_backup, restore_backup, verify_integrity
from app.infrastructure.persistence.database import create_database, open_existing_database
from app.infrastructure.persistence.engine import resolve_database_path
from app.infrastructure.persistence.exceptions import BackupError, DatabaseNotFoundError, RestoreError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


def test_absolute_database_path_is_preserved(tmp_path: Path) -> None:
    requested = tmp_path / "absolute" / "saturn.sqlite3"

    assert resolve_database_path(requested, project_root=PROJECT_ROOT) == requested.resolve()


def test_relative_path_is_rooted_at_project_not_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project-root"
    unrelated_cwd = tmp_path / "unrelated"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)

    resolved = resolve_database_path("data/database/test.sqlite3", project_root=project_root)

    assert resolved == (project_root / "data/database/test.sqlite3").resolve()
    assert unrelated_cwd not in resolved.parents


def test_importing_persistence_does_not_create_database(tmp_path: Path) -> None:
    database_path = tmp_path / "not-created.sqlite3"
    environment = os.environ.copy()
    environment["SATURN_DATABASE_PATH"] = str(database_path)
    environment["PYTHONPATH"] = str(BACKEND_ROOT)
    code = (
        "import app.main; "
        "import app.infrastructure.persistence.database; "
        "import app.infrastructure.persistence.engine"
    )

    subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    assert not database_path.exists()


def test_database_creation_and_connection_are_explicit(tmp_path: Path) -> None:
    database_path = tmp_path / "nested" / "saturn.sqlite3"
    assert not database_path.exists()

    database = create_database(database_path)
    try:
        assert database_path.is_file()
        with database.engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one() == 5_000
    finally:
        database.close()


def test_open_existing_database_rejects_missing_file_without_creating_it(tmp_path: Path) -> None:
    database_path = tmp_path / "missing.sqlite3"

    with pytest.raises(DatabaseNotFoundError):
        open_existing_database(database_path)

    assert not database_path.exists()


def test_session_scope_commits_rolls_back_and_closes(tmp_path: Path) -> None:
    database = create_database(tmp_path / "transactions.sqlite3")
    closed_connections = 0

    def record_close(_dbapi_connection: object, _connection_record: object) -> None:
        nonlocal closed_connections
        closed_connections += 1

    from sqlalchemy import event

    event.listen(database.engine, "close", record_close)
    try:
        with database.engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE transaction_probe (value TEXT NOT NULL)")

        with database.session() as session:
            session.execute(text("INSERT INTO transaction_probe(value) VALUES ('committed')"))

        with pytest.raises(RuntimeError, match="force rollback"):
            with database.session() as session:
                session.execute(text("INSERT INTO transaction_probe(value) VALUES ('rolled back')"))
                raise RuntimeError("force rollback")

        with database.session() as session:
            values = session.execute(
                text("SELECT value FROM transaction_probe ORDER BY rowid")
            ).scalars().all()
        assert values == ["committed"]
        assert closed_connections >= 2
    finally:
        database.close()


def test_memory_database_survives_session_boundaries() -> None:
    database = create_database(":memory:")
    try:
        with database.session() as session:
            session.execute(text("CREATE TABLE memory_probe (value INTEGER NOT NULL)"))
            session.execute(text("INSERT INTO memory_probe(value) VALUES (42)"))

        with database.session() as session:
            value = session.execute(text("SELECT value FROM memory_probe")).scalar_one()
        assert value == 42
    finally:
        database.close()


def test_initial_alembic_migration_up_and_down_use_temp_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "migrations.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(database_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        config = Config(str(ALEMBIC_INI))
        command.upgrade(config, "0001_initial")
        assert database_path.is_file()
        with closing(sqlite3.connect(database_path)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            assert tables == {"alembic_version"}
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
                "0001_initial",
            )

        command.downgrade(config, "base")
        with closing(sqlite3.connect(database_path)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
        assert tables == {"alembic_version"}
        with closing(sqlite3.connect(database_path)) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchall() == []
    finally:
        get_settings.cache_clear()


def test_alembic_head_is_task_workspace_association_on_temp_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "head.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(database_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    config = Config(str(ALEMBIC_INI))
    command.upgrade(config, "head")
    with closing(sqlite3.connect(database_path)) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0011_task_workspace_association",
        )
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        assert "global_workspace_id" in columns
    get_settings.cache_clear()


def test_integrity_check_accepts_sqlite_database_and_rejects_corruption(
    tmp_path: Path,
) -> None:
    valid_path = tmp_path / "valid.sqlite3"
    with closing(sqlite3.connect(valid_path)) as connection:
        connection.execute("CREATE TABLE integrity_probe (value INTEGER)")
    verify_integrity(valid_path)

    corrupt_path = tmp_path / "corrupt.sqlite3"
    corrupt_path.write_bytes(b"not a sqlite database")
    with pytest.raises(BackupError):
        verify_integrity(corrupt_path)


def test_online_backup_is_consistent_and_verified(tmp_path: Path) -> None:
    source_path = tmp_path / "source.sqlite3"
    backup_path = tmp_path / "backups" / "source-backup.sqlite3"
    database = create_database(source_path)
    try:
        with database.engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE backup_probe (value TEXT NOT NULL)")
            connection.exec_driver_sql("INSERT INTO backup_probe VALUES ('committed snapshot')")

        created_path = create_backup(source_path, backup_path)
        assert created_path == backup_path.resolve()
        verify_integrity(created_path)
        with closing(sqlite3.connect(created_path)) as connection:
            assert connection.execute("SELECT value FROM backup_probe").fetchone() == (
                "committed snapshot",
            )
        with pytest.raises(BackupError, match="already exists"):
            create_backup(source_path, backup_path)
    finally:
        database.close()


def test_restore_is_verified_and_refuses_active_or_implicit_overwrite(
    tmp_path: Path,
) -> None:
    active_path = tmp_path / "active.sqlite3"
    backup_path = tmp_path / "backup.sqlite3"
    destination_path = tmp_path / "restore" / "restored.sqlite3"
    active = create_database(active_path)
    try:
        with active.engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE restore_probe (value INTEGER NOT NULL)")
            connection.exec_driver_sql("INSERT INTO restore_probe VALUES (7)")
        create_backup(active_path, backup_path)

        with pytest.raises(RestoreError, match="active database"):
            restore_backup(backup_path, active_path, active_database_path=active_path)

        restored = restore_backup(
            backup_path,
            destination_path,
            active_database_path=active_path,
        )
        verify_integrity(restored)
        with closing(sqlite3.connect(restored)) as connection:
            assert connection.execute("SELECT value FROM restore_probe").fetchone() == (7,)

        with pytest.raises(RestoreError, match="overwrite is required"):
            restore_backup(backup_path, destination_path, active_database_path=active_path)

        restored_again = restore_backup(
            backup_path,
            destination_path,
            active_database_path=active_path,
            overwrite=True,
        )
        verify_integrity(restored_again)
    finally:
        active.close()
