"""Focused tests for Foundation 1I: Agent Manager (isolated temporary SQLite DBs)."""

from datetime import UTC, datetime, timedelta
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
from sqlalchemy import text

from app.api.dependencies import get_existing_database
from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAiCapabilities,
    LocalAiHealth,
    ProbeStatus,
    TextTaskResult,
)
from app.infrastructure.persistence.database import Database, create_database
from app.main import app
from app.modules.agent_manager.contracts import (
    ActorType,
    AgentCapabilitiesUpdate,
    AgentCapabilityInput,
    AgentCreate,
    AgentProfileInput,
    AgentProfileUpdate,
    AgentSelectionRequest,
    AgentStatus,
    AgentUpdate,
    DEFAULT_PI_OLLAMA_AGENT_SLUG,
    PROHIBITED_CAPABILITIES,
)
from app.modules.agent_manager.exceptions import (
    AgentConflictError,
    AgentPolicyError,
    AgentValidationError,
)
from app.modules.agent_manager.selection import AgentSelectionService
from app.modules.agent_manager.service import AgentManagerService
from app.modules.agent_manager.models import AgentProposalRecord
from app.modules.event_system.contracts import EventFilter
from app.modules.event_system.service import EventService
from app.modules.execution_manager.contracts import AuthorizationRequest, TextExecutionRequest
from app.modules.execution_manager.exceptions import ExecutionPolicyError
from app.modules.execution_manager.service import ExecutionManager
from app.modules.orchestrator.service import Orchestrator
from app.modules.project_manager.contracts import ProjectCreate
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import (
    AcceptanceCriterion,
    TaskCreate,
    TaskStatus,
    TaskUpdate,
)
from app.modules.task_manager.service import TaskManager
from app.modules.workspace_manager.contracts import WorkspaceCreate
from app.modules.workspace_manager.service import WorkspaceManager

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"
LOCAL_ORIGIN = "http://localhost:5173"
LOCAL_HOST = "127.0.0.1:8000"


class _FakeAdapter:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.model_id = "qwen3.5:4b"

    def check_health(self) -> LocalAiHealth:
        return LocalAiHealth(
            status=ComponentStatus.AVAILABLE,
            ollama_status=ComponentStatus.AVAILABLE,
            pi_status=ComponentStatus.AVAILABLE,
            selected_model=self.model_id,
            selected_model_installed=True,
            ollama_version="test",
            pi_version="test",
        )

    def get_capabilities(self) -> LocalAiCapabilities:
        return LocalAiCapabilities()

    def run_text_task(self, input_text: str) -> TextTaskResult:
        self.calls.append(input_text)
        now = datetime.now(UTC)
        return TextTaskResult(
            run_id=uuid4(),
            model_id=self.model_id,
            started_at=now,
            finished_at=now,
            duration_ms=5,
            status=ProbeStatus.SUCCEEDED,
            result="Summary from fake local PI adapter.",
        )


def _alembic_config(db_path: Path) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    return config


def _migrated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Database:
    db_path = tmp_path / "agent_manager_test.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    command.upgrade(_alembic_config(db_path), "head")
    return create_database(db_path)


def _workspace(db: Database, project_id):
    root = Path(db.path).parent / f"agent-workspace-{uuid4()}"
    root.mkdir(parents=True, exist_ok=True)
    manager = WorkspaceManager()
    workspace = manager.register_workspace(
        db,
        WorkspaceCreate(
            global_project_id=project_id,
            declared_path=str(root),
            confirm_registration=True,
        ),
    )
    manager.validate_workspace(db, workspace.global_workspace_id)
    return manager.enable_workspace(db, workspace.global_workspace_id).workspace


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


def _make_agent_create(
    *,
    slug: str = "custom-local-text",
    name: str = "Custom Local Text",
    status: AgentStatus = AgentStatus.DISABLED,
    provider: str = "ollama",
    adapter_id: str = "pi",
    model_id: str = "qwen3.5:4b",
    capabilities: tuple[AgentCapabilityInput, ...] = (
        AgentCapabilityInput(capability_code="TEXT_ONLY", available=True),
    ),
) -> AgentCreate:
    return AgentCreate(
        slug=slug,
        name=name,
        description="Controlled local text agent",
        provider=provider,
        status=status,
        profile=AgentProfileInput(
            provider_id=provider,
            adapter_id=adapter_id,
            model_id=model_id,
            execution_mode="TEXT_ONLY",
        ),
        capabilities=capabilities,
    )


def test_importing_agent_manager_does_not_create_database(tmp_path: Path) -> None:
    db_path = tmp_path / "must-not-exist.sqlite3"
    env = os.environ.copy()
    env["SATURN_DATABASE_PATH"] = str(db_path)
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    subprocess.run(
        [sys.executable, "-c", "import app.modules.agent_manager; import app.api.routes.agents"],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert not db_path.exists()


def test_migration_0007_upgrade_and_downgrade_are_reversible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "migration_0007.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = _alembic_config(db_path)
    command.upgrade(cfg, "0006_workspace_context")
    command.upgrade(cfg, "0007_agent_registry")

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"agents", "agent_profiles", "agent_capabilities"} <= tables

    command.downgrade(cfg, "0006_workspace_context")
    with sqlite3.connect(db_path) as conn:
        tables_after = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "agents" not in tables_after
        assert "agent_profiles" not in tables_after
        assert "agent_capabilities" not in tables_after


def test_registry_crud_stable_uuid_duplicate_slug_and_idempotent_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    service = AgentManagerService()
    events = EventService()
    try:
        default_first = service.initialize_default_agent(db, model_id="qwen3.5:4b")
        default_second = service.initialize_default_agent(db, model_id="qwen3.5:4b")
        assert default_first.global_agent_id == default_second.global_agent_id
        assert default_first.slug == DEFAULT_PI_OLLAMA_AGENT_SLUG
        assert default_first.status is AgentStatus.ENABLED
        assert default_first.profile is not None
        assert default_first.profile.provider_id == "ollama"
        assert default_first.profile.adapter_id == "pi"

        custom = service.register_agent(db, _make_agent_create(slug="local-reviewer"))
        fetched = service.get_agent(db, custom.global_agent_id)
        assert fetched.global_agent_id == custom.global_agent_id
        assert fetched.status is AgentStatus.DISABLED

        with pytest.raises(AgentConflictError):
            service.register_agent(db, _make_agent_create(slug="local-reviewer"))

        updated = service.update_agent(
            db,
            custom.global_agent_id,
            AgentUpdate(name="Local Reviewer Updated", description="Updated notes"),
        )
        assert updated.global_agent_id == custom.global_agent_id
        assert updated.slug == "local-reviewer"
        assert updated.name == "Local Reviewer Updated"

        enabled = service.enable_agent(db, custom.global_agent_id)
        assert enabled.status is AgentStatus.ENABLED
        disabled = service.disable_agent(db, custom.global_agent_id)
        assert disabled.status is AgentStatus.DISABLED

        with pytest.raises(AgentPolicyError):
            service.update_agent(
                db,
                custom.global_agent_id,
                AgentUpdate(name="Self Tamper"),
                actor_type=ActorType.AGENT,
            )

        with db.session() as session:
            page = events.query(session, EventFilter(source_module="agent_manager", limit=50))
            event_types = [item.event_type for item in page.items]
            assert event_types.count("agent.registered") == 2
            assert "agent.updated" in event_types
            assert "agent.enabled" in event_types
            assert "agent.disabled" in event_types
    finally:
        db.close()


def test_migration_0008_proposals_and_execution_binding_are_reversible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "migration_0008.sqlite3"
    monkeypatch.setenv("SATURN_DATABASE_PATH", str(db_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = _alembic_config(db_path)
    command.upgrade(cfg, "0007_agent_registry")
    agent_id = str(uuid4())
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO agents (global_agent_id, slug, name, description, agent_type, provider, status, config_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (agent_id, "legacy-agent", "Legacy", "", "LOCAL_TEXT", "ollama", "DISABLED", '{"legacy":"secret-value"}', "2026-01-01T00:00:00", "2026-01-01T00:00:00"),
        )
        conn.execute(
            "INSERT INTO agent_profiles (global_agent_id, provider_id, adapter_id, model_id, execution_mode, configuration_version, configuration_json, is_valid, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (agent_id, "ollama", "pi", "qwen3.5:4b", "TEXT_ONLY", 1, '{"notes":"secret-value"}', 1, "2026-01-01T00:00:00", "2026-01-01T00:00:00"),
        )
        conn.commit()
    command.upgrade(cfg, "0008_agent_execution_proposals")
    with sqlite3.connect(db_path) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        columns = {row[1] for row in conn.execute("PRAGMA table_info(executions)")}
        execution_fks = {row[2] for row in conn.execute("PRAGMA foreign_key_list(executions)")}
        assert "agent_proposals" in tables
        assert {"global_agent_id", "global_proposal_id", "agent_profile_version"} <= columns
        assert {"agents", "agent_proposals"} <= execution_fks
        assert conn.execute("SELECT config_json FROM agents WHERE global_agent_id = ?", (agent_id,)).fetchone()[0] == "{}"
        assert conn.execute("SELECT configuration_json FROM agent_profiles WHERE global_agent_id = ?", (agent_id,)).fetchone()[0] == "{}"
    command.downgrade(cfg, "0007_agent_registry")
    with sqlite3.connect(db_path) as conn:
        tables_after = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        columns_after = {row[1] for row in conn.execute("PRAGMA table_info(executions)")}
        assert "agent_proposals" not in tables_after
        assert not {"global_agent_id", "global_proposal_id", "agent_profile_version"} & columns_after


def test_profiles_reject_secrets_unimplemented_providers_and_invalid_enablement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    service = AgentManagerService()
    try:
        with pytest.raises(ValidationError):
            AgentProfileInput(
                provider_id="ollama",
                adapter_id="pi",
                model_id="qwen3.5:4b",
                configuration_json={"api_key": "sk-secret-123"},
            )

        with pytest.raises(ValidationError):
            AgentProfileInput(
                provider_id="ollama",
                adapter_id="pi",
                model_id="qwen3.5:4b",
                configuration_json={"unknown_field": True},
            )

        with pytest.raises(AgentValidationError):
            service.register_agent(
                db,
                _make_agent_create(slug="cloud-openai", provider="openai"),
            )

        agent = service.register_agent(db, _make_agent_create(slug="invalid-profile-test"))
        with db.session() as session:
            session.execute(
                text("UPDATE agent_profiles SET is_valid = 0 WHERE global_agent_id = :id"),
                {"id": str(agent.global_agent_id)},
            )
        with pytest.raises(AgentPolicyError):
            service.enable_agent(db, agent.global_agent_id)
    finally:
        db.close()


def test_closed_configuration_and_model_binding_reject_arbitrary_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    service = AgentManagerService()
    try:
        for config in (
            {"notes": "api token=do-not-persist"},
            {"timeout_seconds": {"nested": "credential-value"}},
            {"api_key": "secret-value"},
        ):
            with pytest.raises(ValidationError):
                AgentProfileInput(
                    provider_id="ollama", adapter_id="pi", model_id="qwen3.5:4b",
                    **{"configuration_json": config},
                )
        with pytest.raises(ValidationError):
            AgentCreate.model_validate({
                **_make_agent_create().model_dump(),
                "config_json": {"arbitrary": "secret-value"},
            })
        with pytest.raises(ValidationError):
            AgentUpdate.model_validate({"config_json": {"token": "secret-value"}})
        with pytest.raises(AgentValidationError, match="configured local adapter model"):
            service.register_agent(
                db, _make_agent_create(slug="wrong-model", model_id="other-local-model")
            )

        initial = service.initialize_default_agent(db)
        assert "config_json" not in initial.model_dump()
        assert "configuration_json" not in initial.profile.model_dump()
    finally:
        db.close()


def test_proposal_is_task_bound_single_use_and_revalidated_before_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    agents = AgentManagerService()
    projects = ProjectManager()
    tasks = TaskManager()
    adapter = _FakeAdapter()
    orchestrator = Orchestrator(ExecutionManager(adapter), agent_manager=agents)
    try:
        agent = agents.initialize_default_agent(db)
        project = projects.create_project(db, ProjectCreate(name="Proposal Binding"))
        workspace = _workspace(db, project.global_project_id)
        task = tasks.create_task(
            db, project.global_project_id,
            TaskCreate(
                title="Summarize", description="Source text",
                workspace_id=workspace.global_workspace_id,
                acceptance_criteria=[AcceptanceCriterion(criterion_id="summary", description="Summary")],
            ),
        )
        tasks.transition_task(db, task.global_task_id, TaskStatus.READY)
        proposal = AgentSelectionService().select_agent(
            db, AgentSelectionRequest(task_id=task.global_task_id)
        )
        assert proposal.selected and proposal.proposal_id and proposal.proposal_expires_at

        other_task = tasks.create_task(
            db, project.global_project_id,
            TaskCreate(
                title="Other", description="Different source",
                workspace_id=workspace.global_workspace_id,
                acceptance_criteria=[AcceptanceCriterion(criterion_id="summary", description="Summary")],
            ),
        )
        tasks.transition_task(db, other_task.global_task_id, TaskStatus.READY)
        with pytest.raises(ExecutionPolicyError):
            orchestrator.authorize(
                db, other_task.global_task_id,
                AuthorizationRequest(
                    confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                    proposal_id=proposal.proposal_id,
                ),
            )

        agents.disable_agent(db, agent.global_agent_id)
        with pytest.raises(ExecutionPolicyError):
            orchestrator.authorize(
                db, task.global_task_id,
                AuthorizationRequest(
                    confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                    proposal_id=proposal.proposal_id, agent_id=agent.global_agent_id,
                ),
            )
        agents.enable_agent(db, agent.global_agent_id)

        fresh_proposal = AgentSelectionService().select_agent(
            db, AgentSelectionRequest(task_id=task.global_task_id)
        )
        assert fresh_proposal.proposal_id
        auth = orchestrator.authorize(
            db, task.global_task_id,
            AuthorizationRequest(
                confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                proposal_id=fresh_proposal.proposal_id, agent_id=agent.global_agent_id,
            ),
        )
        with db.session() as session:
            consumed_at = session.execute(
                text("SELECT consumed_at FROM agent_proposals WHERE global_proposal_id = :id"),
                {"id": str(fresh_proposal.proposal_id)},
            ).scalar_one()
            assert consumed_at is not None

        # A second task cannot reuse the consumed proposal.
        with pytest.raises(ExecutionPolicyError):
            orchestrator.authorize(
                db, other_task.global_task_id,
                AuthorizationRequest(
                    confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                    proposal_id=fresh_proposal.proposal_id,
                ),
            )

        # Configuration changes to the effective local model invalidate execution.
        adapter.model_id = "different-installed-model"
        with pytest.raises(ExecutionPolicyError, match="model changed"):
            orchestrator.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        adapter.model_id = "qwen3.5:4b"

        # A state change after authorization is checked immediately before inference.
        agents.disable_agent(db, agent.global_agent_id)
        with pytest.raises(ExecutionPolicyError):
            orchestrator.execute(db, auth.execution_id, TextExecutionRequest(confirm_task_text=True))
        assert adapter.calls == []
    finally:
        db.close()


def test_selection_rejects_unsupported_types_and_incompatible_capabilities(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    try:
        AgentManagerService().initialize_default_agent(db)
        with pytest.raises(ValidationError):
            AgentSelectionRequest(task_type="CODE_EXECUTION")
        with pytest.raises(ValidationError):
            AgentSelectionRequest(task_type="UNKNOWN_TASK")
        incompatible = AgentSelectionService().select_agent(
            db,
            AgentSelectionRequest(
                task_type="TEXT_ONLY", required_capabilities=("STRUCTURED_OUTPUT",)
            ),
        )
        assert not incompatible.selected
        assert incompatible.proposal_id is None
    finally:
        db.close()


def test_proposal_rejects_expiry_task_mutation_and_profile_version_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    agents = AgentManagerService()
    projects = ProjectManager()
    tasks = TaskManager()
    try:
        agent = agents.initialize_default_agent(db)
        project = projects.create_project(db, ProjectCreate(name="Stale Proposals"))
        workspace = _workspace(db, project.global_project_id)
        task = tasks.create_task(
            db, project.global_project_id,
            TaskCreate(
                title="Summarize", description="Original text",
                workspace_id=workspace.global_workspace_id,
                acceptance_criteria=[AcceptanceCriterion(criterion_id="summary", description="Summary")],
            ),
        )
        tasks.transition_task(db, task.global_task_id, TaskStatus.READY)

        stale_text = AgentSelectionService().select_agent(
            db, AgentSelectionRequest(task_id=task.global_task_id)
        )
        tasks.update_task(db, task.global_task_id, TaskUpdate(description="Changed text"))
        with pytest.raises(ExecutionPolicyError):
            ExecutionManager(_FakeAdapter()).authorize(
                db, task.global_task_id,
                AuthorizationRequest(
                    confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                    proposal_id=stale_text.proposal_id,
                ),
            )

        # Restore the source, make a fresh proposal, then expire it in the temporary DB.
        tasks.update_task(db, task.global_task_id, TaskUpdate(description="Original text"))
        expired = AgentSelectionService().select_agent(
            db, AgentSelectionRequest(task_id=task.global_task_id)
        )
        with db.session() as session:
            record = session.query(AgentProposalRecord).filter_by(
                global_proposal_id=str(expired.proposal_id)
            ).one()
            record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with pytest.raises(ExecutionPolicyError):
            ExecutionManager(_FakeAdapter()).authorize(
                db, task.global_task_id,
                AuthorizationRequest(
                    confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                    proposal_id=expired.proposal_id,
                ),
            )

        # A profile version change invalidates a still-fresh proposal.
        profile_proposal = AgentSelectionService().select_agent(
            db, AgentSelectionRequest(task_id=task.global_task_id)
        )
        agents.update_profile(
            db, agent.global_agent_id, AgentProfileUpdate(model_id="qwen3.5:4b")
        )
        with pytest.raises(ExecutionPolicyError):
            ExecutionManager(_FakeAdapter()).authorize(
                db, task.global_task_id,
                AuthorizationRequest(
                    confirmed=True, scope="TEXT_ONLY", operator_label="operator",
                    proposal_id=profile_proposal.proposal_id,
                ),
            )
    finally:
        db.close()


def test_capabilities_reject_unknown_prohibited_and_unimplemented_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    service = AgentManagerService()
    try:
        agent = service.register_agent(
            db,
            _make_agent_create(
                slug="cap-test-agent",
                status=AgentStatus.DISABLED,
                capabilities=(
                    AgentCapabilityInput(capability_code="TEXT_ONLY", available=True),
                    AgentCapabilityInput(capability_code="STRUCTURED_OUTPUT", available=False),
                ),
            ),
        )
        caps_disabled = service.get_capabilities(db, agent.global_agent_id)
        assert all(not item.executable for item in caps_disabled.items)

        enabled = service.enable_agent(db, agent.global_agent_id)
        caps_enabled = service.get_capabilities(db, enabled.global_agent_id)
        by_code = {item.capability_code: item for item in caps_enabled.items}
        assert by_code["TEXT_ONLY"].executable is True
        assert by_code["STRUCTURED_OUTPUT"].executable is False

        with pytest.raises(AgentValidationError):
            service.update_capabilities(
                db,
                agent.global_agent_id,
                AgentCapabilitiesUpdate(
                    capabilities=(
                        AgentCapabilityInput(capability_code="STRUCTURED_OUTPUT", available=True),
                    )
                ),
            )

        with pytest.raises(AgentValidationError):
            service.update_capabilities(
                db,
                agent.global_agent_id,
                AgentCapabilitiesUpdate(
                    capabilities=(
                        AgentCapabilityInput(capability_code="UNKNOWN_CAP", available=False),
                    )
                ),
            )

        for dangerous in PROHIBITED_CAPABILITIES:
            with pytest.raises(AgentValidationError):
                service.update_capabilities(
                    db,
                    agent.global_agent_id,
                    AgentCapabilitiesUpdate(
                        capabilities=(
                            AgentCapabilityInput(capability_code=dangerous, available=True),
                        )
                    ),
                )
    finally:
        db.close()


def test_selection_is_deterministic_and_respects_policy_and_disabled_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    service = AgentManagerService()
    selection = AgentSelectionService()
    projects = ProjectManager()
    tasks = TaskManager()
    try:
        pi_agent = service.initialize_default_agent(db, model_id="qwen3.5:4b")
        disabled_agent = service.register_agent(
            db,
            _make_agent_create(slug="aaa-disabled-agent", status=AgentStatus.DISABLED),
        )

        req = AgentSelectionRequest(
            task_type="TEXT_ONLY",
            required_capabilities=("TEXT_ONLY",),
            execution_mode="TEXT_ONLY",
        )
        first_pick = selection.select_agent(db, req)
        second_pick = selection.select_agent(db, req)
        assert first_pick == second_pick
        assert first_pick.selected is True
        assert first_pick.agent_id == pi_agent.global_agent_id
        assert first_pick.slug == DEFAULT_PI_OLLAMA_AGENT_SLUG
        assert first_pick.authorization_required is True
        assert any(item.agent_id == disabled_agent.global_agent_id for item in first_pick.discard_reasons)

        no_cap = selection.select_agent(
            db,
            AgentSelectionRequest(
                task_type="TEXT_ONLY",
                required_capabilities=("STRUCTURED_OUTPUT",),
                execution_mode="TEXT_ONLY",
            ),
        )
        assert no_cap.selected is False

        cloud_req = selection.select_agent(
            db,
            AgentSelectionRequest(
                task_type="TEXT_ONLY",
                required_capabilities=("TEXT_ONLY",),
                allowed_provider="openai",
                execution_mode="TEXT_ONLY",
            ),
        )
        assert cloud_req.selected is False

        project = projects.create_project(db, ProjectCreate(name="Agent Policy Project"))
        workspace = _workspace(db, project.global_project_id)
        draft_task = tasks.create_task(
            db,
            project.global_project_id,
            TaskCreate(
                title="Draft task",
                workspace_id=workspace.global_workspace_id,
                description="Summarize text",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion_id="ac-1", description="Clear summary")
                ],
            ),
        )
        policy_blocked = selection.select_agent(
            db,
            AgentSelectionRequest(
                task_type="TEXT_ONLY",
                required_capabilities=("TEXT_ONLY",),
                execution_mode="TEXT_ONLY",
                task_id=draft_task.global_task_id,
            ),
        )
        assert policy_blocked.selected is False
        assert "Policy check failed" in policy_blocked.selection_reason

        service.disable_agent(db, pi_agent.global_agent_id)
        none_enabled = selection.select_agent(db, req)
        assert none_enabled.selected is False
    finally:
        db.close()


def test_integration_with_orchestrator_preserves_1f_1g_and_blocks_disabled_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    service = AgentManagerService()
    projects = ProjectManager()
    tasks = TaskManager()
    adapter = _FakeAdapter()
    orchestrator = Orchestrator(ExecutionManager(adapter))
    try:
        pi_agent = service.initialize_default_agent(db, model_id="qwen3.5:4b")
        disabled_agent = service.register_agent(
            db,
            _make_agent_create(slug="disabled-executor", status=AgentStatus.DISABLED),
        )

        project = projects.create_project(db, ProjectCreate(name="Integration Project"))
        workspace = _workspace(db, project.global_project_id)
        task = tasks.create_task(
            db,
            project.global_project_id,
            TaskCreate(
                title="Summarize note",
                workspace_id=workspace.global_workspace_id,
                description="Saturn Nexus keeps human review authoritative.",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion_id="ac-1", description="Accurate summary")
                ],
            ),
        )
        tasks.transition_task(db, task.global_task_id, TaskStatus.READY)
        proposal = AgentSelectionService().select_agent(
            db, AgentSelectionRequest(task_id=task.global_task_id)
        )
        assert proposal.selected and proposal.proposal_id is not None

        with pytest.raises(ExecutionPolicyError):
            orchestrator.authorize(
                db,
                task.global_task_id,
                AuthorizationRequest(
                    confirmed=True,
                    scope="TEXT_ONLY",
                    operator_label="op",
                    proposal_id=proposal.proposal_id,
                    agent_id=disabled_agent.global_agent_id,
                ),
            )

        auth = orchestrator.authorize(
            db,
            task.global_task_id,
            AuthorizationRequest(
                confirmed=True,
                scope="TEXT_ONLY",
                operator_label="op",
                proposal_id=proposal.proposal_id,
                agent_id=pi_agent.global_agent_id,
            ),
        )
        executed = orchestrator.execute(
            db,
            auth.execution_id,
            TextExecutionRequest(confirm_task_text=True),
        )
        assert executed.status.value == "AWAITING_REVIEW"
        assert len(adapter.calls) == 1
    finally:
        db.close()


def test_agent_api_endpoints_and_1h_http_security(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _migrated_db(tmp_path, monkeypatch)
    try:
        with _api_client(db) as client:
            leaked_config = client.post(
                "/api/v1/agents",
                json={
                    "slug": "bad-config",
                    "name": "Bad Config",
                    "provider": "ollama",
                    "profile": {
                        "provider_id": "ollama",
                        "adapter_id": "pi",
                        "model_id": "qwen3.5:4b",
                        "execution_mode": "TEXT_ONLY",
                        "configuration_json": {"notes": "sensitive-value"},
                    },
                },
            )
            assert leaked_config.status_code == 422
            assert "sensitive-value" not in leaked_config.text

            init_resp = client.post("/api/v1/agents/initialize-default")
            assert init_resp.status_code == 200
            agent_id = init_resp.json()["global_agent_id"]

            list_resp = client.get("/api/v1/agents")
            assert list_resp.status_code == 200
            assert list_resp.json()["total"] == 1

            profile_resp = client.get(f"/api/v1/agents/{agent_id}/profile")
            assert profile_resp.status_code == 200
            assert profile_resp.json()["provider_id"] == "ollama"

            caps_resp = client.get(f"/api/v1/agents/{agent_id}/capabilities")
            assert caps_resp.status_code == 200
            assert caps_resp.json()["items"][0]["capability_code"] == "TEXT_ONLY"

            select_resp = client.post(
                "/api/v1/agents/select",
                json={
                    "task_type": "TEXT_ONLY",
                    "required_capabilities": ["TEXT_ONLY"],
                    "execution_mode": "TEXT_ONLY",
                },
            )
            assert select_resp.status_code == 200
            assert select_resp.json()["selected"] is True
            assert select_resp.json()["authorization_required"] is True

            disable_resp = client.post(f"/api/v1/agents/{agent_id}/disable")
            assert disable_resp.status_code == 200
            assert disable_resp.json()["status"] == "DISABLED"

            enable_resp = client.post(f"/api/v1/agents/{agent_id}/enable")
            assert enable_resp.status_code == 200
            assert enable_resp.json()["status"] == "ENABLED"

            rejected_host = client.get("/api/v1/agents", headers={"Host": "evil.example"})
            assert rejected_host.status_code == 403

            rejected_origin = client.post(
                "/api/v1/agents/select",
                headers={"Origin": "https://attacker.example"},
                json={"task_type": "TEXT_ONLY"},
            )
            assert rejected_origin.status_code == 403
    finally:
        app.dependency_overrides.clear()
        db.close()
