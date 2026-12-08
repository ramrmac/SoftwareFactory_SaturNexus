"""Focused tests for Foundation 1J: Workspace Change Manager (temporary SQLite & workspaces)."""

import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies import get_existing_database
from app.infrastructure.persistence.database import Database, create_database
from app.main import app
from app.modules.event_system.contracts import EventFilter
from app.modules.event_system.service import EventService
from app.modules.project_manager.contracts import ProjectCreate
from app.modules.project_manager.service import ProjectManager
from app.modules.workspace_change_manager.contracts import (
    ChangeOperationInput,
    ChangeOperationType,
    ChangeProposalStatus,
    ChangeReviewDecision,
    MAX_FILE_BYTES,
    MAX_FILES_PER_PROPOSAL,
    WorkspaceChangeApplyRequest,
    WorkspaceChangeProposalCreate,
    WorkspaceChangeReviewRequest,
)
from app.modules.workspace_change_manager.exceptions import (
    WorkspaceChangeAccessError,
    WorkspaceChangeConflictError,
    WorkspaceChangeError,
    WorkspaceChangeValidationError,
)
from app.modules.workspace_change_manager.filesystem import sha256_bytes
from app.modules.workspace_change_manager.service import WorkspaceChangeManager
from app.modules.workspace_manager.contracts import WorkspaceCreate
from app.modules.workspace_manager.service import WorkspaceManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"
LOCAL_ORIGIN = "http://localhost:5173"
LOCAL_HOST = "127.0.0.1:8000"


def _alembic_config() -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    return cfg


def _migrated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    db_path = tmp_path / "change_manager_test.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    command.upgrade(_alembic_config(), "head")
    return create_database(db_path)


def _setup_project_and_workspace(
    db: Database,
    root_dir: Path,
    *,
    name: str = "Change Project",
):
    root_dir.mkdir(parents=True, exist_ok=True)
    projects = ProjectManager()
    workspaces = WorkspaceManager()
    project = projects.create_project(db, ProjectCreate(name=name))
    ws = workspaces.register_workspace(
        db,
        WorkspaceCreate(
            global_project_id=project.global_project_id,
            declared_path=str(root_dir),
            confirm_registration=True,
        ),
    )
    workspaces.validate_workspace(db, ws.global_workspace_id)
    workspaces.enable_workspace(db, ws.global_workspace_id)
    return project, ws


def _api_client(database: Database, *, origin: str | None = LOCAL_ORIGIN) -> TestClient:
    app.dependency_overrides[get_existing_database] = lambda: database
    headers = {"Accept": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    return TestClient(
        app,
        base_url=f"http://{LOCAL_HOST}",
        headers=headers,
        client=("127.0.0.1", 49152),
    )


def test_importing_workspace_change_manager_does_not_create_db(tmp_path: Path) -> None:
    db_path = tmp_path / "must-not-exist.sqlite3"
    env = os.environ.copy()
    env["SATURN_DATABASE_PATH"] = str(db_path)
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.modules.workspace_change_manager; import app.api.routes.workspace_changes",
        ],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert not db_path.exists()


def test_migration_0009_upgrade_and_downgrade_are_reversible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "migration_0009.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = _alembic_config()
    command.upgrade(cfg, "0008_agent_execution_proposals")
    command.upgrade(cfg, "0009_workspace_change_manager")

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {
            "workspace_change_proposals",
            "workspace_change_operations",
            "workspace_change_reviews",
        } <= tables

    command.downgrade(cfg, "0008_agent_execution_proposals")
    with sqlite3.connect(db_path) as conn:
        tables_after = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "workspace_change_proposals" not in tables_after
        assert "workspace_change_operations" not in tables_after
        assert "workspace_change_reviews" not in tables_after


def test_propose_create_and_update_without_modifying_workspace_and_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_alpha"
    manager = WorkspaceChangeManager()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)
        existing = ws_root / "notes.md"
        existing.write_text("line 1\nline 2\n", encoding="utf-8")

        proposal = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Add readme and update notes",
                summary="Controlled UTF-8 update",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="README.md",
                        proposed_content="# Hello Saturn Nexus\n",
                    ),
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.UPDATE,
                        relative_path="notes.md",
                        proposed_content="line 1\nline 2 updated\n",
                    ),
                ),
            ),
        )
        assert proposal.status is ChangeProposalStatus.PENDING_REVIEW
        assert not (ws_root / "README.md").exists()
        assert existing.read_text(encoding="utf-8") == "line 1\nline 2\n"

        diff = manager.get_diff(db, proposal.global_change_id)
        assert len(diff.items) == 2
        assert "+# Hello Saturn Nexus" in diff.items[0].diff_text
        assert "-line 2" in diff.items[1].diff_text
        assert "+line 2 updated" in diff.items[1].diff_text
    finally:
        db.close()


def test_create_nested_directories_is_proposed_reviewed_and_applied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_nested"
    manager = WorkspaceChangeManager()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)
        proposal = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Create nested source file",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="src/modules/example/hello.py",
                        proposed_content="def hello() -> str:\n    return 'hello'\n",
                    ),
                ),
            ),
        )

        assert proposal.status is ChangeProposalStatus.PENDING_REVIEW
        assert not (ws_root / "src").exists()
        diff = manager.get_diff(db, proposal.global_change_id)
        assert diff.items[0].relative_path == "src/modules/example/hello.py"
        assert "+def hello() -> str:" in diff.items[0].diff_text

        reviewed = manager.review_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="human-reviewer",
                reviewed_proposal_sha256=proposal.proposal_sha256,
            ),
        )
        assert reviewed.status is ChangeProposalStatus.APPROVED

        applied = manager.apply_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeApplyRequest(
                confirm_apply=True,
                expected_proposal_sha256=proposal.proposal_sha256,
            ),
        )
        assert applied.status is ChangeProposalStatus.APPLIED
        assert (ws_root / "src/modules/example/hello.py").read_text(encoding="utf-8") == (
            "def hello() -> str:\n    return 'hello'\n"
        )
    finally:
        db.close()


def test_create_failure_rolls_back_new_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_nested_rollback"
    manager = WorkspaceChangeManager()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)
        proposal = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Rollback nested files",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="src/first.txt",
                        proposed_content="first\n",
                    ),
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="src/second.txt",
                        proposed_content="second\n",
                    ),
                ),
            ),
        )
        manager.review_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="human-reviewer",
                reviewed_proposal_sha256=proposal.proposal_sha256,
            ),
        )

        from app.modules.workspace_change_manager import service as change_service_mod

        real_write = change_service_mod.write_bytes_same_volume
        calls = 0

        def fail_second_write(target_path: Path, payload: bytes) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated nested write failure")
            real_write(target_path, payload)

        monkeypatch.setattr(change_service_mod, "write_bytes_same_volume", fail_second_write)
        with pytest.raises(WorkspaceChangeError):
            manager.apply_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=proposal.proposal_sha256,
                ),
            )

        failed = manager.get_proposal(db, proposal.global_change_id)
        assert failed.status is ChangeProposalStatus.FAILED
        assert failed.recovery_status == "RESTORED_VERIFIED"
        assert not (ws_root / "src").exists()
    finally:
        db.close()


def test_create_and_update_path_rules_remain_strict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_path_rules"
    outside = tmp_path / "outside"
    outside.mkdir()
    manager = WorkspaceChangeManager()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)

        with pytest.raises(WorkspaceChangeValidationError):
            manager.propose_changes(
                db,
                WorkspaceChangeProposalCreate(
                    global_project_id=project.global_project_id,
                    global_workspace_id=ws.global_workspace_id,
                    title="Missing update",
                    operations=(
                        ChangeOperationInput(
                            operation_type=ChangeOperationType.UPDATE,
                            relative_path="src/missing.ts",
                            proposed_content="nope",
                        ),
                    ),
                ),
            )

        for bad_path in ("../outside.txt", str(ws_root / "absolute.txt"), "src/../../escape.txt"):
            with pytest.raises(WorkspaceChangeValidationError):
                manager.propose_changes(
                    db,
                    WorkspaceChangeProposalCreate(
                        global_project_id=project.global_project_id,
                        global_workspace_id=ws.global_workspace_id,
                        title="Unsafe path",
                        operations=(
                            ChangeOperationInput(
                                operation_type=ChangeOperationType.CREATE,
                                relative_path=bad_path,
                                proposed_content="blocked",
                            ),
                        ),
                    ),
                )

        link = ws_root / "linked"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            link = None
        if link is not None:
            with pytest.raises((WorkspaceChangeAccessError, WorkspaceChangeValidationError)):
                manager.propose_changes(
                    db,
                    WorkspaceChangeProposalCreate(
                        global_project_id=project.global_project_id,
                        global_workspace_id=ws.global_workspace_id,
                        title="Symlink escape",
                        operations=(
                            ChangeOperationInput(
                                operation_type=ChangeOperationType.CREATE,
                                relative_path="linked/escape.txt",
                                proposed_content="blocked",
                            ),
                        ),
                    ),
                )

        for unsupported in ("DELETE", "RENAME"):
            with pytest.raises(ValidationError):
                ChangeOperationInput(
                    operation_type=unsupported,
                    relative_path="blocked.txt",
                    proposed_content="blocked",
                )
    finally:
        db.close()


def test_proposal_rejects_unsafe_paths_symlinks_binary_and_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_security"
    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("secret outside", encoding="utf-8")
    manager = WorkspaceChangeManager()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)

        for bad_path in (
            str(ws_root / "abs.txt"),
            "../outside.txt",
            "sub/../../outside.txt",
            "\\\\server\\share\\file.txt",
            "C:\\temp\\evil.txt",
        ):
            with pytest.raises(WorkspaceChangeValidationError):
                manager.propose_changes(
                    db,
                    WorkspaceChangeProposalCreate(
                        global_project_id=project.global_project_id,
                        global_workspace_id=ws.global_workspace_id,
                        title="Bad path",
                        operations=(
                            ChangeOperationInput(
                                operation_type=ChangeOperationType.CREATE,
                                relative_path=bad_path,
                                proposed_content="hello",
                            ),
                        ),
                    ),
                )

        # Binary / null-byte content rejected
        with pytest.raises(ValidationError):
            ChangeOperationInput(
                operation_type=ChangeOperationType.CREATE,
                relative_path="bin.txt",
                proposed_content="abc\x00def",
            )

        # Existing non-UTF8 file rejected on UPDATE
        bad_utf8 = ws_root / "invalid_utf8.txt"
        bad_utf8.write_bytes(b"\xff\xfe\x00\x01")
        with pytest.raises(WorkspaceChangeValidationError):
            manager.propose_changes(
                db,
                WorkspaceChangeProposalCreate(
                    global_project_id=project.global_project_id,
                    global_workspace_id=ws.global_workspace_id,
                    title="Invalid UTF-8",
                    operations=(
                        ChangeOperationInput(
                            operation_type=ChangeOperationType.UPDATE,
                            relative_path="invalid_utf8.txt",
                            proposed_content="valid",
                        ),
                    ),
                ),
            )

        # Exceeded file limit (>256 KiB) and file count (>20) rejected
        with pytest.raises(ValidationError):
            ChangeOperationInput(
                operation_type=ChangeOperationType.CREATE,
                relative_path="huge.txt",
                proposed_content="a" * (MAX_FILE_BYTES + 1),
            )

        with pytest.raises(ValidationError):
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Too many files",
                operations=tuple(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path=f"f{i}.txt",
                        proposed_content="ok",
                    )
                    for i in range(MAX_FILES_PER_PROPOSAL + 1)
                ),
            )

        # Symlink target rejected if OS permits creating symlinks
        link_path = ws_root / "escape_link.txt"
        try:
            link_path.symlink_to(outside_file)
        except OSError:
            pass
        else:
            with pytest.raises((WorkspaceChangeAccessError, WorkspaceChangeValidationError)):
                manager.propose_changes(
                    db,
                    WorkspaceChangeProposalCreate(
                        global_project_id=project.global_project_id,
                        global_workspace_id=ws.global_workspace_id,
                        title="Symlink escape",
                        operations=(
                            ChangeOperationInput(
                                operation_type=ChangeOperationType.UPDATE,
                                relative_path="escape_link.txt",
                                proposed_content="overwrite",
                            ),
                        ),
                    ),
                )
    finally:
        db.close()


def test_review_binding_approval_apply_and_double_apply_prevention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_review"
    manager = WorkspaceChangeManager()
    events = EventService()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)
        target = ws_root / "app.txt"
        target.write_text("v1\n", encoding="utf-8")

        proposal = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Update app.txt",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.UPDATE,
                        relative_path="app.txt",
                        proposed_content="v2\n",
                    ),
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="new.txt",
                        proposed_content="created\n",
                    ),
                ),
            ),
        )

        # Pending proposal cannot be applied
        with pytest.raises(WorkspaceChangeConflictError):
            manager.apply_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=proposal.proposal_sha256,
                ),
            )

        # Agent cannot approve its own proposal
        with pytest.raises(WorkspaceChangeAccessError):
            manager.review_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeReviewRequest(
                    decision=ChangeReviewDecision.APPROVE,
                    reviewer_label="agent-1",
                    reviewed_proposal_sha256=proposal.proposal_sha256,
                    actor_type="agent",
                ),
            )

        # Wrong hash cannot approve
        with pytest.raises(WorkspaceChangeConflictError):
            manager.review_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeReviewRequest(
                    decision=ChangeReviewDecision.APPROVE,
                    reviewer_label="op",
                    reviewed_proposal_sha256="0" * 64,
                ),
            )

        approved = manager.review_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="human-reviewer",
                reviewed_proposal_sha256=proposal.proposal_sha256,
                note="Looks clean",
            ),
        )
        assert approved.status is ChangeProposalStatus.APPROVED

        # Applying with mismatched expected hash fails
        with pytest.raises(WorkspaceChangeConflictError):
            manager.apply_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256="f" * 64,
                ),
            )

        applied = manager.apply_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeApplyRequest(
                confirm_apply=True,
                expected_proposal_sha256=proposal.proposal_sha256,
            ),
        )
        assert applied.status is ChangeProposalStatus.APPLIED
        assert target.read_text(encoding="utf-8") == "v2\n"
        assert (ws_root / "new.txt").read_text(encoding="utf-8") == "created\n"
        assert applied.operations[0].applied_sha256 == sha256_bytes(b"v2\n")

        # Double apply prevented
        with pytest.raises(WorkspaceChangeConflictError):
            manager.apply_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=proposal.proposal_sha256,
                ),
            )

        # Rejected proposal cannot be applied
        rejected_prop = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Will reject",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="rejected.txt",
                        proposed_content="nope",
                    ),
                ),
            ),
        )
        manager.review_proposal(
            db,
            rejected_prop.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.REJECT,
                reviewer_label="human-reviewer",
                reviewed_proposal_sha256=rejected_prop.proposal_sha256,
            ),
        )
        with pytest.raises(WorkspaceChangeConflictError):
            manager.apply_proposal(
                db,
                rejected_prop.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=rejected_prop.proposal_sha256,
                ),
            )

        with db.session() as session:
            ev_page = events.query(
                session, EventFilter(source_module="workspace_change_manager", limit=50)
            )
            ev_types = {e.event_type for e in ev_page.items}
            assert {
                "workspace.change.proposed",
                "workspace.change.approved",
                "workspace.change.rejected",
                "workspace.change.applying",
                "workspace.change.applied",
            } <= ev_types
    finally:
        db.close()


def test_stale_detection_and_partial_failure_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_integrity"
    manager = WorkspaceChangeManager()
    try:
        project, ws = _setup_project_and_workspace(db, ws_root)
        file_a = ws_root / "a.txt"
        file_b = ws_root / "b.txt"
        file_a.write_text("original A\n", encoding="utf-8")
        file_b.write_text("original B\n", encoding="utf-8")

        # 1. Stale on UPDATE hash mismatch
        p_stale_update = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Stale update",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.UPDATE,
                        relative_path="a.txt",
                        proposed_content="new A\n",
                    ),
                ),
            ),
        )
        manager.review_proposal(
            db,
            p_stale_update.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="op",
                reviewed_proposal_sha256=p_stale_update.proposal_sha256,
            ),
        )
        file_a.write_text("concurrently modified A\n", encoding="utf-8")
        with pytest.raises(WorkspaceChangeConflictError):
            manager.apply_proposal(
                db,
                p_stale_update.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=p_stale_update.proposal_sha256,
                ),
            )
        assert manager.get_proposal(db, p_stale_update.global_change_id).status is ChangeProposalStatus.STALE

        # 2. Stale on CREATE collision
        p_stale_create = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Stale create",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.CREATE,
                        relative_path="collide.txt",
                        proposed_content="mine\n",
                    ),
                ),
            ),
        )
        manager.review_proposal(
            db,
            p_stale_create.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="op",
                reviewed_proposal_sha256=p_stale_create.proposal_sha256,
            ),
        )
        (ws_root / "collide.txt").write_text("created elsewhere\n", encoding="utf-8")
        with pytest.raises(WorkspaceChangeConflictError):
            manager.apply_proposal(
                db,
                p_stale_create.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=p_stale_create.proposal_sha256,
                ),
            )
        assert manager.get_proposal(db, p_stale_create.global_change_id).status is ChangeProposalStatus.STALE

        # 3. Simulated failure on 2nd operation -> rollback restores 1st file and marks FAILED
        file_a.write_text("original A\n", encoding="utf-8")
        p_fail = manager.propose_changes(
            db,
            WorkspaceChangeProposalCreate(
                global_project_id=project.global_project_id,
                global_workspace_id=ws.global_workspace_id,
                title="Partial fail recovery",
                operations=(
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.UPDATE,
                        relative_path="a.txt",
                        proposed_content="updated A\n",
                    ),
                    ChangeOperationInput(
                        operation_type=ChangeOperationType.UPDATE,
                        relative_path="b.txt",
                        proposed_content="updated B\n",
                    ),
                ),
            ),
        )
        manager.review_proposal(
            db,
            p_fail.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="op",
                reviewed_proposal_sha256=p_fail.proposal_sha256,
            ),
        )

        from app.modules.workspace_change_manager import service as change_service_mod

        real_write = change_service_mod.write_bytes_same_volume
        call_count = 0

        def flaky_write(target_path: Path, payload: bytes) -> None:
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise OSError("Simulated disk write failure")
            real_write(target_path, payload)

        monkeypatch.setattr(change_service_mod, "write_bytes_same_volume", flaky_write)
        with pytest.raises(WorkspaceChangeError):
            manager.apply_proposal(
                db,
                p_fail.global_change_id,
                WorkspaceChangeApplyRequest(
                    confirm_apply=True,
                    expected_proposal_sha256=p_fail.proposal_sha256,
                ),
            )
        monkeypatch.setattr(change_service_mod, "write_bytes_same_volume", real_write)

        failed_state = manager.get_proposal(db, p_fail.global_change_id)
        assert failed_state.status is ChangeProposalStatus.FAILED
        assert failed_state.recovery_status == "RESTORED_VERIFIED"
        assert file_a.read_text(encoding="utf-8") == "original A\n"
        assert file_b.read_text(encoding="utf-8") == "original B\n"
    finally:
        db.close()


def test_cross_workspace_isolation_and_1h_http_security(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    try:
        p1, ws1 = _setup_project_and_workspace(db, tmp_path / "ws1", name="P1")
        p2, ws2 = _setup_project_and_workspace(db, tmp_path / "ws2", name="P2")

        with _api_client(db) as client:
            # Cross-project/workspace mismatch rejected
            mismatch = client.post(
                f"/api/v1/workspaces/{ws1.global_workspace_id}/change-proposals",
                json={
                    "global_project_id": str(p2.global_project_id),
                    "global_workspace_id": str(ws1.global_workspace_id),
                    "title": "Cross project",
                    "operations": [
                        {
                            "operation_type": "CREATE",
                            "relative_path": "x.txt",
                            "proposed_content": "hi",
                        }
                    ],
                },
            )
            assert mismatch.status_code == 403

            # Untrusted Host / Origin rejected (1H)
            bad_host = client.get(
                f"/api/v1/workspaces/{ws1.global_workspace_id}/change-proposals",
                headers={"Host": "evil.example"},
            )
            assert bad_host.status_code == 403

            bad_origin = client.post(
                f"/api/v1/workspaces/{ws1.global_workspace_id}/change-proposals",
                headers={"Origin": "https://attacker.example"},
                json={},
            )
            assert bad_origin.status_code == 403

            # Valid API flow
            created = client.post(
                f"/api/v1/workspaces/{ws1.global_workspace_id}/change-proposals",
                json={
                    "global_project_id": str(p1.global_project_id),
                    "global_workspace_id": str(ws1.global_workspace_id),
                    "title": "API proposal",
                    "operations": [
                        {
                            "operation_type": "CREATE",
                            "relative_path": "api.txt",
                            "proposed_content": "via api\n",
                        }
                    ],
                },
            )
            assert created.status_code == 201
            change_id = created.json()["global_change_id"]
            prop_sha = created.json()["proposal_sha256"]

            rev = client.post(
                f"/api/v1/change-proposals/{change_id}/review",
                json={
                    "decision": "APPROVE",
                    "reviewer_label": "operator",
                    "reviewed_proposal_sha256": prop_sha,
                },
            )
            assert rev.status_code == 200
            assert rev.json()["status"] == "APPROVED"

            applied = client.post(
                f"/api/v1/change-proposals/{change_id}/apply",
                json={
                    "confirm_apply": True,
                    "expected_proposal_sha256": prop_sha,
                },
            )
            assert applied.status_code == 200
            assert applied.json()["status"] == "APPLIED"
    finally:
        app.dependency_overrides.clear()
        db.close()
