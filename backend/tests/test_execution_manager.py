"""Execution circuit tests use temporary SQLite files and a deterministic adapter double."""

from datetime import UTC, datetime, timedelta
import hashlib
from pathlib import Path
import subprocess
import sys
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, text

from app.api.dependencies import get_existing_database
from app.api.routes import executions as execution_routes
from app.api.routes.executions import require_loopback_client
from app.core.config import get_settings
from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAiCapabilities,
    LocalAiHealth,
    ProbeStatus,
    TextTaskResult,
)
from app.infrastructure.ai.service import (
    _acquire_machine_inference_lock,
    _release_machine_inference_lock,
)
from app.infrastructure.persistence.database import Database, create_database
from app.main import app
from app.modules.event_system.contracts import EventFilter
from app.modules.event_system.service import EventService
from app.modules.agent_manager.contracts import AgentSelectionRequest
from app.modules.agent_manager.selection import AgentSelectionService
from app.modules.agent_manager.service import AgentManagerService
from app.modules.execution_manager.contracts import (
    AuthorizationRequest,
    ExecutionStatus,
    HumanReviewRequest,
    ReviewDecision,
    TextExecutionRequest,
)
from app.modules.execution_manager.exceptions import (
    ExecutionConflictError,
    ExecutionNotFoundError,
    ExecutionPolicyError,
    ExecutionValidationError,
)
from app.modules.execution_manager.models import ExecutionRecord, EvidenceRecord
from app.modules.execution_manager.service import ExecutionManager
from app.modules.orchestrator.service import Orchestrator
from app.modules.project_manager.contracts import ProjectCreate
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import AcceptanceCriterion, TaskCreate, TaskStatus, TaskUpdate
from app.modules.task_manager.service import TaskManager
from app.modules.workspace_manager.contracts import WorkspaceCreate
from app.modules.workspace_manager.service import WorkspaceManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class FakeAdapter:
    def __init__(self, *, results=None):
        self.results = list(results or ["A concise summary of the supplied material."])
        self.calls: list[str] = []

    def get_capabilities(self):
        return LocalAiCapabilities()

    def check_health(self):
        return LocalAiHealth(
            status=ComponentStatus.AVAILABLE,
            ollama_status=ComponentStatus.AVAILABLE,
            pi_status=ComponentStatus.AVAILABLE,
            selected_model="qwen3.5:4b",
            selected_model_installed=True,
            ollama_version="test",
            pi_version="test",
        )

    def list_available_models(self):
        raise NotImplementedError

    def run_read_only_probe(self):
        raise NotImplementedError

    def run_text_task(self, input_text: str):
        self.calls.append(input_text)
        now = datetime.now(UTC)
        if isinstance(self.results[0], Exception):
            raise self.results.pop(0)
        result = self.results.pop(0)
        if result is None:
            return TextTaskResult(
                run_id=uuid4(), model_id="qwen3.5:4b", started_at=now, finished_at=now,
                duration_ms=2, status=ProbeStatus.FAILED, error_code="invalid_response",
            )
        return TextTaskResult(
            run_id=uuid4(), model_id="qwen3.5:4b", started_at=now,
            finished_at=now + timedelta(milliseconds=2), duration_ms=2,
            status=ProbeStatus.SUCCEEDED, result=result,
        )


def _database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    path = tmp_path / "execution-tests.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    command.upgrade(Config(str(BACKEND_ROOT / "alembic.ini")), "head")
    get_settings.cache_clear()
    return create_database(path)


def _task(database: Database):
    project = ProjectManager().create_project(database, ProjectCreate(name="Execution Test"))
    root = Path(database.path).parent / f"execution-workspace-{uuid4()}"
    root.mkdir(parents=True, exist_ok=True)
    workspaces = WorkspaceManager()
    workspace = workspaces.register_workspace(
        database,
        WorkspaceCreate(
            global_project_id=project.global_project_id,
            declared_path=str(root),
            confirm_registration=True,
        ),
    )
    workspaces.validate_workspace(database, workspace.global_workspace_id)
    workspace = workspaces.enable_workspace(database, workspace.global_workspace_id).workspace
    tasks = TaskManager()
    task = tasks.create_task(
        database,
        project.global_project_id,
        TaskCreate(
            title="Summarize provided text",
            workspace_id=workspace.global_workspace_id,
            description="Explicit task source text for a concise summary.",
            acceptance_criteria=[
                AcceptanceCriterion(criterion_id="summary", description="A concise summary is produced")
            ],
        ),
    )
    tasks.transition_task(database, task.global_task_id, TaskStatus.READY)
    return tasks, task


def _auth(manager, db, task):
    agents = AgentManagerService()
    agents.initialize_default_agent(db)
    proposal = AgentSelectionService().select_agent(
        db, AgentSelectionRequest(task_id=task.global_task_id)
    )
    proposal_id = proposal.proposal_id or uuid4()
    return manager.authorize(
        db,
        task.global_task_id,
        AuthorizationRequest(
            confirmed=True, scope="TEXT_ONLY", operator_label="local requester",
            proposal_id=proposal_id,
        ),
    )


def _events(database: Database, event_type: str | None = None):
    with database.session() as session:
        return EventService().query(session, EventFilter(event_type=event_type, limit=100)).items


def test_authorization_is_explicit_task_scoped_and_creation_does_not_execute(
    tmp_path, monkeypatch
):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        # A task must already be READY; creating it alone never authorizes or executes it.
        tasks.transition_task(db, task.global_task_id, TaskStatus.BLOCKED)
        pending_task = tasks.create_task(
            db,
            task.global_project_id,
            TaskCreate(
                title="Not yet ready",
                workspace_id=task.global_workspace_id,
                acceptance_criteria=[
                    AcceptanceCriterion(criterion_id="ready", description="Ready")
                ],
            ),
        )
        adapter = FakeAdapter()
        manager = ExecutionManager(adapter)
        assert adapter.calls == []
        with pytest.raises(ValidationError):
            AuthorizationRequest(confirmed=False, scope="TEXT_ONLY", operator_label="operator")
        with pytest.raises(ExecutionPolicyError):
            manager.authorize(db, pending_task.global_task_id, AuthorizationRequest(
                confirmed=True, scope="TEXT_ONLY", operator_label="operator", proposal_id=uuid4()
            ))
        assert tasks.get_task(db, pending_task.global_task_id).status is TaskStatus.PENDING
        assert _events(db, "execution.authorized") == ()
    finally:
        db.close()


def test_success_persists_verifiable_evidence_and_waits_for_human_review(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        adapter = FakeAdapter()
        manager = ExecutionManager(adapter)
        authorized = _auth(manager, db, task)
        with pytest.raises(ExecutionNotFoundError):
            manager.execute(db, uuid4(), TextExecutionRequest(confirm_task_text=True))
        response = manager.execute(
            db, authorized.execution_id, TextExecutionRequest(confirm_task_text=True)
        )
        assert response.status is ExecutionStatus.AWAITING_REVIEW
        assert response.result == "A concise summary of the supplied material."
        assert response.evidence is not None and response.evidence.validation_passed
        assert response.evidence.result_sha256 == hashlib.sha256(response.result.encode()).hexdigest()
        assert adapter.calls == ["Explicit task source text for a concise summary."]
        assert tasks.get_task(db, task.global_task_id).status is TaskStatus.IN_PROGRESS
        assert response.review is None
        loaded = manager.get_execution(db, authorized.execution_id)
        assert loaded.evidence == response.evidence
        assert [e.event_type for e in _events(db) if e.event_type.startswith("execution.")] == [
            "execution.authorized", "execution.started", "execution.succeeded"
        ]
    finally:
        db.close()


def test_acceptance_is_explicit_and_completes_via_task_manager_atomically(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        manager = ExecutionManager(FakeAdapter())
        auth = _auth(manager, db, task)
        result = manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        with pytest.raises(ValidationError):
            HumanReviewRequest(decision="ACCEPT", reviewer_label="operator")
        accepted = manager.review(
            db,
            auth.execution_id,
            HumanReviewRequest(
                decision=ReviewDecision.ACCEPT,
                reviewer_label="operator at console",
                completion_summary="Reviewed summary and confirmed criteria.",
                acceptance_criteria_satisfied=True,
            ),
        )
        assert accepted.status is ExecutionStatus.ACCEPTED
        assert accepted.review and accepted.review.reviewer_identity_authenticated is False
        assert tasks.get_task(db, task.global_task_id).status is TaskStatus.COMPLETED
        assert manager.get_execution(db, auth.execution_id).result == result.result
        assert {"execution.reviewed", "execution.accepted", "task.completed"}.issubset(
            {event.event_type for event in _events(db)}
        )
    finally:
        db.close()


def test_human_rejection_preserves_evidence_and_does_not_complete_task(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        manager = ExecutionManager(FakeAdapter())
        auth = _auth(manager, db, task)
        result = manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        rejected = manager.review(
            db,
            auth.execution_id,
            HumanReviewRequest(decision="REJECT", reviewer_label="operator", note="Needs changes"),
        )
        assert rejected.status is ExecutionStatus.REJECTED
        assert rejected.result == result.result and rejected.evidence is not None
        assert tasks.get_task(db, task.global_task_id).status is TaskStatus.BLOCKED
        assert "execution.rejected" in {event.event_type for event in _events(db)}
    finally:
        db.close()


def test_one_use_authorization_duplicate_guard_and_single_retry_limit(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        adapter = FakeAdapter(results=[None, "retry summary", "third attempt"])
        manager = ExecutionManager(adapter)
        first = _auth(manager, db, task)
        with pytest.raises(ExecutionConflictError):
            _auth(manager, db, task)
        failed = manager.execute(db, first.execution_id, TextExecutionRequest(confirm_task_text=True))
        assert failed.status is ExecutionStatus.FAILED
        assert failed.result is None and failed.evidence is None
        tasks.transition_task(db, task.global_task_id, TaskStatus.BLOCKED)
        tasks.transition_task(db, task.global_task_id, TaskStatus.READY)
        retry = _auth(manager, db, task)
        succeeded = manager.execute(db, retry.execution_id, TextExecutionRequest(confirm_task_text=True))
        assert succeeded.status is ExecutionStatus.AWAITING_REVIEW
        assert manager.list_task_executions(db, task.global_task_id).total == 2
        manager.review(
            db,
            retry.execution_id,
            HumanReviewRequest(decision="REJECT", reviewer_label="operator"),
        )
        tasks.transition_task(db, task.global_task_id, TaskStatus.READY)
        with pytest.raises(ExecutionPolicyError):
            manager.authorize(db, task.global_task_id, AuthorizationRequest(
                confirmed=True, scope="TEXT_ONLY", operator_label="operator", proposal_id=uuid4()
            ))
    finally:
        db.close()


def test_unexpected_adapter_exception_is_recorded_as_failure(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        adapter = FakeAdapter(results=[RuntimeError("private adapter details")])
        manager = ExecutionManager(adapter)
        auth = _auth(manager, db, task)
        failed = manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        assert failed.status is ExecutionStatus.FAILED
        assert failed.error_code == "pi_execution_error"
        assert failed.result is None and failed.evidence is None
        assert "private adapter details" not in str(failed.model_dump())
    finally:
        db.close()


def test_expired_and_nonlocal_execution_access_are_rejected(tmp_path, monkeypatch):
    from starlette.requests import Request

    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        manager = ExecutionManager(FakeAdapter())
        auth = _auth(manager, db, task)
        with db.session() as session:
            record = session.scalar(select(ExecutionRecord).where(
                ExecutionRecord.global_execution_id == str(auth.execution_id)
            ))
            record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with pytest.raises(ExecutionConflictError):
            manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        request = Request({"type": "http", "client": ("192.0.2.9", 1234)})
        with pytest.raises(HTTPException) as raised:
            require_loopback_client(request)
        assert raised.value.status_code == 403
    finally:
        db.close()


def test_authorization_binds_exact_task_text_and_rejects_changed_content(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        adapter = FakeAdapter()
        manager = ExecutionManager(adapter)
        auth = _auth(manager, db, task)
        tasks.update_task(db, task.global_task_id, TaskUpdate(description="Changed after authorization"))
        with pytest.raises(ExecutionConflictError, match="changed after authorization"):
            manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        assert adapter.calls == []
        assert manager.get_execution(db, auth.execution_id).error_code == "authorized_task_content_changed"
    finally:
        db.close()


def test_policy_requires_user_text_in_task_description(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        project = ProjectManager().create_project(db, ProjectCreate(name="No text"))
        tasks = TaskManager()
        workspace_root = tmp_path / "no-text-workspace"
        workspace_root.mkdir(parents=True, exist_ok=True)
        workspaces = WorkspaceManager()
        workspace = workspaces.register_workspace(
            db,
            WorkspaceCreate(
                global_project_id=project.global_project_id,
                declared_path=str(workspace_root),
                confirm_registration=True,
            ),
        )
        workspaces.validate_workspace(db, workspace.global_workspace_id)
        workspace = workspaces.enable_workspace(db, workspace.global_workspace_id).workspace
        task = tasks.create_task(db, project.global_project_id, TaskCreate(
            title="Missing source",
            workspace_id=workspace.global_workspace_id,
            acceptance_criteria=[AcceptanceCriterion(criterion_id="done", description="Done")],
        ))
        tasks.transition_task(db, task.global_task_id, TaskStatus.READY)
        manager = ExecutionManager(FakeAdapter())
        with pytest.raises(ExecutionPolicyError, match="source text"):
            _auth(manager, db, task)
    finally:
        db.close()


def test_result_hash_tampering_is_detected(tmp_path, monkeypatch):
    db = _database(tmp_path, monkeypatch)
    try:
        _, task = _task(db)
        manager = ExecutionManager(FakeAdapter())
        auth = _auth(manager, db, task)
        manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        with db.session() as session:
            evidence = session.scalar(select(EvidenceRecord))
            evidence.result_sha256 = "0" * 64
        with pytest.raises(ExecutionValidationError):
            manager.get_execution(db, auth.execution_id)
    finally:
        db.close()


def test_evidence_and_success_event_persist_atomically(tmp_path, monkeypatch):
    class FailSuccessEvent(EventService):
        def record(self, session, event):
            if event.event_type == "execution.succeeded":
                raise RuntimeError("injected success-event write failure")
            return super().record(session, event)

    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        events = FailSuccessEvent()
        manager = ExecutionManager(FakeAdapter(), event_service=events, task_manager=tasks)
        auth = _auth(manager, db, task)
        failed = manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        assert failed.status is ExecutionStatus.FAILED
        assert failed.error_code == "evidence_persistence_error"
        assert failed.evidence is None and failed.result is None
        with db.session() as session:
            assert session.scalar(select(EvidenceRecord)) is None
        assert "execution.succeeded" not in {event.event_type for event in _events(db)}
        assert "execution.failed" in {event.event_type for event in _events(db)}
    finally:
        db.close()


def test_human_acceptance_and_task_completion_roll_back_together(tmp_path, monkeypatch):
    class FailAcceptedEvent(EventService):
        def record(self, session, event):
            if event.event_type == "execution.accepted":
                raise RuntimeError("injected acceptance-event write failure")
            return super().record(session, event)

    db = _database(tmp_path, monkeypatch)
    try:
        tasks, task = _task(db)
        events = FailAcceptedEvent()
        manager = ExecutionManager(FakeAdapter(), event_service=events, task_manager=tasks)
        auth = _auth(manager, db, task)
        manager.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        with pytest.raises(RuntimeError, match="injected"):
            manager.review(
                db,
                auth.execution_id,
                HumanReviewRequest(
                    decision="ACCEPT",
                    reviewer_label="operator",
                    completion_summary="Reviewed and accepted",
                    acceptance_criteria_satisfied=True,
                ),
            )
        assert manager.get_execution(db, auth.execution_id).status is ExecutionStatus.AWAITING_REVIEW
        assert manager.get_execution(db, auth.execution_id).review is None
        assert tasks.get_task(db, task.global_task_id).status is TaskStatus.IN_PROGRESS
        assert "task.completed" not in {event.event_type for event in _events(db)}
        assert "execution.reviewed" not in {event.event_type for event in _events(db)}
    finally:
        db.close()


def test_text_input_and_review_rules_are_bounded():
    with pytest.raises(ValidationError):
        TextExecutionRequest(confirm_task_text="yes")
    with pytest.raises(ValidationError):
        TextExecutionRequest(confirm_task_text=True, extra="untrusted prompt")


def test_inference_os_lock_excludes_another_process(tmp_path):
    lock = _acquire_machine_inference_lock(tmp_path)
    assert lock is not None
    code = (
        "import sys; from pathlib import Path; "
        "from app.infrastructure.ai.service import _acquire_machine_inference_lock; "
        "print('busy' if _acquire_machine_inference_lock(Path(sys.argv[1])) is None else 'acquired')"
    )
    try:
        other = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)],
            cwd=BACKEND_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        assert other.stdout.strip() == "busy"
    finally:
        _release_machine_inference_lock(lock)
    with pytest.raises(ValidationError):
        HumanReviewRequest(decision="REJECT", reviewer_label="reviewer", acceptance_criteria_satisfied=True)


def test_migration_upgrade_and_downgrade_only_touch_temporary_database(tmp_path, monkeypatch):
    path = tmp_path / "migration.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(path))
    get_settings.cache_clear()
    alembic = Config(str(BACKEND_ROOT / "alembic.ini"))
    command.upgrade(alembic, "head")
    import sqlite3
    with sqlite3.connect(path) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert {"executions", "execution_evidence", "execution_reviews"}.issubset(tables)
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)
        assert connection.execute("PRAGMA foreign_key_list(executions)").fetchall()
    command.downgrade(alembic, "0004_task_registry")
    with sqlite3.connect(path) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert not {"executions", "execution_evidence", "execution_reviews"}.intersection(tables)
    get_settings.cache_clear()


def test_api_exposes_only_scoped_flow_and_uses_temporary_database(tmp_path, monkeypatch):
    from app.api.routes.executions import require_loopback_client

    db = _database(tmp_path, monkeypatch)
    try:
        _, task = _task(db)
        manager = ExecutionManager(FakeAdapter())
        monkeypatch.setattr(execution_routes, "_orchestrator", Orchestrator(manager))
        app.dependency_overrides[get_existing_database] = lambda: db
        app.dependency_overrides[require_loopback_client] = lambda: None
        with TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            headers={"Origin": "http://localhost:5173"},
            client=("127.0.0.1", 49152),
        ) as client:
            missing_proposal = client.post(
                f"/api/v1/tasks/{task.global_task_id}/authorize-execution",
                json={"confirmed": True, "scope": "TEXT_ONLY", "operator_label": "operator"},
            )
            assert missing_proposal.status_code == 422
            initialized = client.post("/api/v1/agents/initialize-default")
            assert initialized.status_code == 200
            proposal = client.post(
                "/api/v1/agents/select",
                json={
                    "task_id": str(task.global_task_id),
                    "task_type": "TEXT_ONLY",
                    "required_capabilities": ["TEXT_ONLY"],
                    "execution_mode": "TEXT_ONLY",
                },
            )
            assert proposal.status_code == 200
            proposal_id = proposal.json()["proposal_id"]
            unauthorized = client.post(
                f"/api/v1/executions/{uuid4()}/run", json={"confirm_task_text": True}
            )
            assert unauthorized.status_code == 404
            auth = client.post(
                f"/api/v1/tasks/{task.global_task_id}/authorize-execution",
                json={
                    "confirmed": True,
                    "scope": "TEXT_ONLY",
                    "operator_label": "operator",
                    "proposal_id": proposal_id,
                },
            )
            assert auth.status_code == 201
            execution_id = auth.json()["execution_id"]
            run = client.post(
                f"/api/v1/executions/{execution_id}/run", json={"confirm_task_text": True}
            )
            assert run.status_code == 200 and run.json()["status"] == "AWAITING_REVIEW"
            assert client.post("/api/v1/local-ai/probe", json={"prompt": "anything"}).status_code == 404
    finally:
        app.dependency_overrides.clear()
        db.close()
