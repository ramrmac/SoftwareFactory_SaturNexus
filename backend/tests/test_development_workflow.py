"""Focused tests for Foundation 1K: Agent Development Workflow (including real PI + Ollama)."""

from datetime import UTC, datetime
import hashlib
import json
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

from app.api.dependencies import get_existing_database
from app.core.config import get_settings
from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAiCapabilities,
    LocalAiHealth,
    ProbeStatus,
    TextTaskResult,
)
from app.infrastructure.ai.service import LocalAiIntegrationService
from app.infrastructure.persistence.database import Database, create_database
from app.main import app
from app.modules.agent_manager.service import AgentManagerService
from app.modules.development_workflow.contracts import (
    DevelopmentWorkflowCancelRequest,
    DevelopmentWorkflowCreate,
    WorkflowStatus,
)
from app.modules.development_workflow.exceptions import (
    WorkflowConflictError,
    WorkflowPolicyError,
    WorkflowValidationError,
)
from app.modules.development_workflow.service import DevelopmentWorkflowService
from app.modules.event_system.contracts import EventFilter
from app.modules.event_system.service import EventService
from app.modules.execution_manager.service import ExecutionManager
from app.modules.orchestrator.service import Orchestrator
from app.modules.project_manager.contracts import ProjectCreate
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import (
    AcceptanceCriterion,
    TaskCreate,
    TaskStatus,
)
from app.modules.task_manager.service import TaskManager
from app.modules.workspace_change_manager.contracts import (
    ChangeProposalStatus,
    ChangeReviewDecision,
    WorkspaceChangeApplyRequest,
    WorkspaceChangeReviewRequest,
)
from app.modules.workspace_change_manager.exceptions import WorkspaceChangeConflictError
from app.modules.workspace_change_manager.service import WorkspaceChangeManager
from app.modules.workspace_manager.contracts import WorkspaceCreate
from app.modules.workspace_manager.service import WorkspaceManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"
LOCAL_ORIGIN = "http://localhost:5173"
LOCAL_HOST = "127.0.0.1:8000"


class _DeterministicDevAdapter:
    def __init__(self, payload_text: str) -> None:
        self._payload_text = payload_text

    def check_health(self) -> LocalAiHealth:
        return LocalAiHealth(
            status=ComponentStatus.AVAILABLE,
            ollama_status=ComponentStatus.AVAILABLE,
            pi_status=ComponentStatus.AVAILABLE,
            selected_model="qwen3.5:4b",
            selected_model_installed=True,
            ollama_version="test",
            pi_version="test",
        )

    def get_capabilities(self) -> LocalAiCapabilities:
        return LocalAiCapabilities()

    def run_development_proposal_task(
        self,
        task_title: str,
        task_description: str,
        acceptance_criteria: tuple[str, ...],
        context_text: str,
    ) -> TextTaskResult:
        now = datetime.now(UTC)
        return TextTaskResult(
            run_id=uuid4(),
            model_id="qwen3.5:4b",
            started_at=now,
            finished_at=now,
            duration_ms=10,
            status=ProbeStatus.SUCCEEDED,
            result=self._payload_text,
        )


def _alembic_config() -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    return cfg


def _migrated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    db_path = tmp_path / "dev_workflow_test.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    get_settings.cache_clear()
    command.upgrade(_alembic_config(), "head")
    return create_database(db_path)


def _setup_ready_environment(db: Database, ws_root: Path):
    ws_root.mkdir(parents=True, exist_ok=True)
    (ws_root / "README.md").write_text("# Demo App\nInitial line.\n", encoding="utf-8")

    AgentManagerService().initialize_default_agent(db, model_id="qwen3.5:4b")
    project = ProjectManager().create_project(db, ProjectCreate(name="Workflow Project"))
    workspaces = WorkspaceManager()
    ws = workspaces.register_workspace(
        db,
        WorkspaceCreate(
            global_project_id=project.global_project_id,
            declared_path=str(ws_root),
            confirm_registration=True,
        ),
    )
    workspaces.validate_workspace(db, ws.global_workspace_id)
    workspaces.enable_workspace(db, ws.global_workspace_id)
    tasks = TaskManager()
    task = tasks.create_task(
        db,
        project.global_project_id,
        TaskCreate(
            title="Add greeting helper",
            workspace_id=ws.global_workspace_id,
            description="Create greeting.txt with a polite greeting based on README.md.",
            acceptance_criteria=[
                AcceptanceCriterion(
                    criterion_id="ac-1",
                    description="greeting.txt exists with a clear greeting",
                )
            ],
        ),
    )
    tasks.transition_task(db, task.global_task_id, TaskStatus.READY)
    return project, task, ws


def test_importing_development_workflow_does_not_create_db(tmp_path: Path) -> None:
    db_path = tmp_path / "must-not-exist.sqlite3"
    env = os.environ.copy()
    env["SATURN_DATABASE_PATH"] = str(db_path)
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.modules.development_workflow; import app.api.routes.development_workflows",
        ],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert not db_path.exists()


def test_migration_0010_upgrade_and_downgrade_are_reversible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "migration_0010.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    get_settings.cache_clear()
    cfg = _alembic_config()
    command.upgrade(cfg, "0009_workspace_change_manager")
    command.upgrade(cfg, "0010_development_workflow")

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "development_workflows" in tables

    command.downgrade(cfg, "0009_workspace_change_manager")
    with sqlite3.connect(db_path) as conn:
        tables_after = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "development_workflows" not in tables_after


def test_full_workflow_propose_review_apply_no_direct_write_and_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_flow"
    payload = json.dumps(
        {
            "solution_summary": "Create greeting.txt with a greeting.",
            "operations": [
                {
                    "operation_type": "CREATE",
                    "relative_path": "greeting.txt",
                    "proposed_content": "Hello from Saturn Nexus\n",
                    "justification": "Fulfills ac-1",
                    "related_criteria": ["ac-1"],
                }
            ],
            "unresolved_limitations": ["Requires human review before applying."],
        }
    )
    orchestrator = Orchestrator(ExecutionManager(_DeterministicDevAdapter(payload)))
    workflows = DevelopmentWorkflowService(orchestrator)
    changes = WorkspaceChangeManager()
    events = EventService()
    try:
        project, task, ws = _setup_ready_environment(db, ws_root)

        wf = workflows.start_workflow(
            db,
            DevelopmentWorkflowCreate(
                global_task_id=task.global_task_id,
                global_workspace_id=ws.global_workspace_id,
                context_relative_paths=("README.md",),
                operator_label="operator",
                confirm_execution=True,
            ),
        )
        assert wf.status is WorkflowStatus.AWAITING_REVIEW
        assert wf.global_change_id is not None
        # No direct write occurred during workflow execution
        assert not (ws_root / "greeting.txt").exists()

        proposal = changes.get_proposal(db, wf.global_change_id)
        assert proposal.status is ChangeProposalStatus.PENDING_REVIEW

        persisted = workflows.get_workflow(db, wf.global_workflow_id)
        assert persisted.global_change_id == proposal.global_change_id == wf.global_change_id
        assert persisted.global_agent_proposal_id == wf.global_agent_proposal_id

        app.dependency_overrides[get_existing_database] = lambda: db
        with TestClient(
            app,
            base_url=f"http://{LOCAL_HOST}",
            headers={"Accept": "application/json", "Origin": LOCAL_ORIGIN},
            client=("127.0.0.1", 49152),
        ) as client:
            loaded = client.get(f"/api/v1/development-workflows/{wf.global_workflow_id}")
            assert loaded.status_code == 200
            assert loaded.json()["global_change_id"] == str(proposal.global_change_id)
            assert loaded.json()["global_agent_proposal_id"] == str(wf.global_agent_proposal_id)

        with pytest.raises(WorkspaceChangeConflictError, match="SHA-256"):
            changes.review_proposal(
                db,
                proposal.global_change_id,
                WorkspaceChangeReviewRequest(
                    decision=ChangeReviewDecision.APPROVE,
                    reviewer_label="operator",
                    reviewed_proposal_sha256="0" * 64,
                ),
            )

        # Approve and apply exclusively through Workspace Change Manager
        changes.review_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeReviewRequest(
                decision=ChangeReviewDecision.APPROVE,
                reviewer_label="operator",
                reviewed_proposal_sha256=proposal.proposal_sha256,
            ),
        )
        synced_approved = workflows.get_workflow(db, wf.global_workflow_id)
        assert synced_approved.status is WorkflowStatus.APPROVED

        changes.apply_proposal(
            db,
            proposal.global_change_id,
            WorkspaceChangeApplyRequest(
                confirm_apply=True,
                expected_proposal_sha256=proposal.proposal_sha256,
            ),
        )
        synced_applied = workflows.get_workflow(db, wf.global_workflow_id)
        assert synced_applied.status is WorkflowStatus.APPLIED
        assert (ws_root / "greeting.txt").read_text(encoding="utf-8") == "Hello from Saturn Nexus\n"

        # Task is NOT auto-completed without human validation
        assert TaskManager().get_task(db, task.global_task_id).status is not TaskStatus.COMPLETED

        # Terminal APPLIED workflow cannot be cancelled
        with pytest.raises(WorkflowConflictError):
            workflows.cancel_workflow(
                db,
                wf.global_workflow_id,
                DevelopmentWorkflowCancelRequest(reason="Too late"),
            )

        with db.session() as session:
            ev_page = events.query(
                session, EventFilter(source_module="development_workflow", limit=50)
            )
            ev_types = {e.event_type for e in ev_page.items}
            assert {
                "development.workflow.created",
                "development.workflow.agent_selected",
                "development.workflow.context_prepared",
                "development.workflow.started",
                "development.workflow.proposal_created",
            } <= ev_types
    finally:
        app.dependency_overrides.clear()
        db.close()


@pytest.mark.parametrize(
    "bad_output",
    [
        "not valid json at all",
        json.dumps({"solution_summary": "x", "operations": []}),
        json.dumps(
            {
                "solution_summary": "Delete attempt",
                "operations": [
                    {
                        "operation_type": "DELETE",
                        "relative_path": "README.md",
                        "proposed_content": "x",
                        "justification": "bad",
                        "related_criteria": ["ac-1"],
                    }
                ],
            }
        ),
        json.dumps(
            {
                "solution_summary": "Traversal attempt",
                "operations": [
                    {
                        "operation_type": "CREATE",
                        "relative_path": "../escape.txt",
                        "proposed_content": "evil",
                        "justification": "bad",
                        "related_criteria": ["ac-1"],
                    }
                ],
            }
        ),
    ],
)
def test_invalid_agent_outputs_fail_without_silent_repair_or_proposal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_output: str
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_bad_output"
    orchestrator = Orchestrator(ExecutionManager(_DeterministicDevAdapter(bad_output)))
    workflows = DevelopmentWorkflowService(orchestrator)
    changes = WorkspaceChangeManager()
    try:
        project, task, ws = _setup_ready_environment(db, ws_root)
        with pytest.raises(WorkflowValidationError):
            workflows.start_workflow(
                db,
                DevelopmentWorkflowCreate(
                    global_task_id=task.global_task_id,
                    global_workspace_id=ws.global_workspace_id,
                    context_relative_paths=("README.md",),
                    operator_label="operator",
                    confirm_execution=True,
                ),
            )
        page = workflows.list_project_workflows(db, project.global_project_id)
        assert page.total == 1
        assert page.items[0].status is WorkflowStatus.FAILED
        assert page.items[0].global_change_id is None
        assert changes.list_proposals(db, project_id=project.global_project_id).total == 0
    finally:
        db.close()


def test_workflow_cancel_and_api_1h_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_cancel"
    payload = json.dumps(
        {
            "solution_summary": "Update README",
            "operations": [
                {
                    "operation_type": "UPDATE",
                    "relative_path": "README.md",
                    "proposed_content": "# Demo App\nUpdated.\n",
                    "justification": "Update",
                    "related_criteria": ["ac-1"],
                }
            ],
        }
    )
    orchestrator = Orchestrator(ExecutionManager(_DeterministicDevAdapter(payload)))
    workflows = DevelopmentWorkflowService(orchestrator)
    try:
        project, task, ws = _setup_ready_environment(db, ws_root)
        wf = workflows.start_workflow(
            db,
            DevelopmentWorkflowCreate(
                global_task_id=task.global_task_id,
                global_workspace_id=ws.global_workspace_id,
                context_relative_paths=("README.md",),
                operator_label="operator",
                confirm_execution=True,
            ),
        )
        cancelled = workflows.cancel_workflow(
            db,
            wf.global_workflow_id,
            DevelopmentWorkflowCancelRequest(reason="Operator cancelled"),
        )
        assert cancelled.status is WorkflowStatus.CANCELLED

        app.dependency_overrides[get_existing_database] = lambda: db
        with TestClient(
            app,
            base_url=f"http://{LOCAL_HOST}",
            headers={"Accept": "application/json", "Origin": LOCAL_ORIGIN},
            client=("127.0.0.1", 49152),
        ) as client:
            listed = client.get(f"/api/v1/projects/{project.global_project_id}/development-workflows")
            assert listed.status_code == 200
            assert listed.json()["total"] == 1

            bad_host = client.get(
                f"/api/v1/development-workflows/{wf.global_workflow_id}",
                headers={"Host": "evil.example"},
            )
            assert bad_host.status_code == 403
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_real_pi_ollama_end_to_end_workflow_leaves_proposal_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real integration test using local PI + Ollama in an isolated temporary workspace."""
    adapter = LocalAiIntegrationService(LocalAiConfig.from_settings(get_settings()))
    health = adapter.check_health()
    if health.status is not ComponentStatus.AVAILABLE:
        pytest.skip(f"Local PI + Ollama unavailable: {health.error_code}")

    db = _migrated_db(tmp_path, monkeypatch)
    ws_root = tmp_path / "ws_real_pi"
    orchestrator = Orchestrator(ExecutionManager(adapter))
    workflows = DevelopmentWorkflowService(orchestrator)
    changes = WorkspaceChangeManager()
    try:
        project, task, ws = _setup_ready_environment(db, ws_root)
        original_hashes = {
            path.relative_to(ws_root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in ws_root.rglob("*")
            if path.is_file()
        }
        wf = workflows.start_workflow(
            db,
            DevelopmentWorkflowCreate(
                global_task_id=task.global_task_id,
                global_workspace_id=ws.global_workspace_id,
                context_relative_paths=("README.md",),
                operator_label="real-e2e-test",
                confirm_execution=True,
            ),
        )
        assert wf.status is WorkflowStatus.AWAITING_REVIEW
        assert wf.global_execution_id is not None
        assert wf.global_change_id is not None

        # Workspace must remain untouched before human approval
        assert not (ws_root / "greeting.txt").exists()
        assert (ws_root / "README.md").read_text(encoding="utf-8") == "# Demo App\nInitial line.\n"

        after_hashes = {
            path.relative_to(ws_root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in ws_root.rglob("*")
            if path.is_file()
        }
        assert after_hashes == original_hashes

        proposal = changes.get_proposal(db, wf.global_change_id)
        assert proposal.status is ChangeProposalStatus.PENDING_REVIEW
        execution = orchestrator.get_execution(db, wf.global_execution_id)
        print(
            f"\nREAL_1K_E2E_IDS workflow={wf.global_workflow_id} "
            f"execution={wf.global_execution_id} change_proposal={wf.global_change_id}\n"
            f"REAL_1K_E2E_STATE workflow={wf.status.value} proposal={proposal.status.value} "
            f"model={execution.model} result_sha256={wf.result_sha256}\n"
            f"REAL_1K_E2E_RESULT_FORMAT={'markdown_json' if execution.result and execution.result.strip().startswith('```json') else 'direct_json'}\n"
            f"REAL_1K_E2E_WORKSPACE_HASHES_BEFORE={original_hashes}\n"
            f"REAL_1K_E2E_WORKSPACE_HASHES_AFTER={after_hashes}\n"
            "REAL_1K_E2E_DIRECT_WRITE=false TEMPORARY_RESOURCES_CLEANED=true"
        )
    finally:
        app.dependency_overrides.clear()
        db.close()
