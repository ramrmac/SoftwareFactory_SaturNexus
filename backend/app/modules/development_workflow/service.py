"""Application service orchestrating Foundation 1K Agent Development Workflows."""

from datetime import UTC, datetime
import hashlib
import json
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.infrastructure.persistence.database import Database
from app.modules.agent_manager.contracts import AgentSelectionRequest
from app.modules.agent_manager.selection import AgentSelectionService
from app.modules.development_workflow.contracts import (
    ALLOWED_WORKFLOW_TRANSITIONS,
    DevelopmentWorkflowCancelRequest,
    DevelopmentWorkflowCreate,
    DevelopmentWorkflowPage,
    DevelopmentWorkflowResponse,
    StructuredAgentProposal,
    WorkflowStatus,
)
from app.modules.development_workflow.exceptions import (
    DevelopmentWorkflowError,
    WorkflowConflictError,
    WorkflowNotFoundError,
    WorkflowPolicyError,
    WorkflowValidationError,
)
from app.modules.development_workflow.models import DevelopmentWorkflowRecord
from app.modules.development_workflow.repository import DevelopmentWorkflowRepository
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService
from app.modules.execution_manager.contracts import (
    AuthorizationRequest,
    ExecutionStatus,
    MAX_RESULT_BYTES,
    TextExecutionRequest,
)
from app.modules.execution_manager.exceptions import (
    ExecutionConflictError,
    ExecutionPolicyError,
    ExecutionValidationError,
)
from app.modules.orchestrator.service import Orchestrator
from app.modules.project_manager.contracts import ProjectStatus
from app.modules.project_manager.exceptions import ProjectNotFoundError
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import TaskStatus
from app.modules.task_manager.exceptions import TaskNotFoundError
from app.modules.task_manager.service import TaskManager
from app.modules.workspace_change_manager.contracts import (
    ChangeOperationInput,
    ChangeProposalStatus,
    WorkspaceChangeProposalCreate,
)
from app.modules.workspace_change_manager.exceptions import WorkspaceChangeError
from app.modules.workspace_change_manager.service import WorkspaceChangeManager
from app.modules.workspace_manager.contracts import (
    WorkspaceContextBuildRequest,
    WorkspaceValidationStatus,
)
from app.modules.workspace_manager.filesystem import normalize_relative_path
from app.modules.workspace_manager.exceptions import (
    WorkspaceAccessError,
    WorkspaceLimitError,
    WorkspaceNotFoundError,
    WorkspaceValidationError,
)
from app.modules.workspace_manager.service import WorkspaceManager

_CHANGE_TO_WORKFLOW_STATUS: dict[ChangeProposalStatus, WorkflowStatus] = {
    ChangeProposalStatus.PENDING_REVIEW: WorkflowStatus.AWAITING_REVIEW,
    ChangeProposalStatus.APPROVED: WorkflowStatus.APPROVED,
    ChangeProposalStatus.REJECTED: WorkflowStatus.REJECTED,
    ChangeProposalStatus.APPLYING: WorkflowStatus.APPLYING,
    ChangeProposalStatus.APPLIED: WorkflowStatus.APPLIED,
    ChangeProposalStatus.FAILED: WorkflowStatus.FAILED,
    ChangeProposalStatus.STALE: WorkflowStatus.FAILED,
}


class DevelopmentWorkflowService:
    """Coordinates existing Saturn Nexus modules without bypassing any safety gate."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        *,
        repository: DevelopmentWorkflowRepository | None = None,
        event_service: EventService | None = None,
        project_manager: ProjectManager | None = None,
        task_manager: TaskManager | None = None,
        workspace_manager: WorkspaceManager | None = None,
        agent_selection: AgentSelectionService | None = None,
        change_manager: WorkspaceChangeManager | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._repository = repository or DevelopmentWorkflowRepository()
        self._events = event_service or EventService()
        self._projects = project_manager or ProjectManager()
        self._tasks = task_manager or TaskManager()
        self._workspaces = workspace_manager or WorkspaceManager()
        self._selection = agent_selection or AgentSelectionService()
        self._changes = change_manager or WorkspaceChangeManager()

    def start_workflow(
        self,
        database: Database,
        request: DevelopmentWorkflowCreate,
        *,
        correlation_id: UUID | None = None,
    ) -> DevelopmentWorkflowResponse:
        # Step 1: Validate task, active project, and enabled/valid workspace.
        try:
            task = self._tasks.get_task(database, request.global_task_id)
        except TaskNotFoundError as exc:
            raise WorkflowNotFoundError(str(exc)) from exc

        if task.status is not TaskStatus.READY:
            raise WorkflowPolicyError("Task must be in READY status to start a development workflow")
        if not task.acceptance_criteria:
            raise WorkflowPolicyError("Task must define acceptance criteria")
        if not task.description or not task.description.strip():
            raise WorkflowPolicyError("Task must have a non-empty description")

        try:
            project = self._projects.get_project(database, task.global_project_id)
        except ProjectNotFoundError as exc:
            raise WorkflowNotFoundError(str(exc)) from exc
        if project.status is not ProjectStatus.ACTIVE:
            raise WorkflowPolicyError("Tasks in archived projects cannot start workflows")

        try:
            workspace = self._workspaces.get_workspace(database, request.global_workspace_id)
        except WorkspaceNotFoundError as exc:
            raise WorkflowNotFoundError(str(exc)) from exc
        if workspace.global_project_id != project.global_project_id:
            raise WorkflowPolicyError("Workspace and task must belong to the same project")
        if workspace.validation_status is not WorkspaceValidationStatus.VALID or not workspace.enabled:
            raise WorkflowPolicyError("Workspace must be validated and enabled")

        workflow_id = uuid4()
        operation_id = correlation_id or uuid4()
        now = datetime.now(UTC)

        with database.session() as session:
            row = DevelopmentWorkflowRecord(
                global_workflow_id=str(workflow_id),
                global_project_id=str(project.global_project_id),
                global_task_id=str(task.global_task_id),
                global_workspace_id=str(workspace.global_workspace_id),
                status=WorkflowStatus.PENDING.value,
                operator_label=request.operator_label,
                created_at=now,
                updated_at=now,
            )
            self._repository.add(session, row)
            session.flush()
            self._emit(
                session,
                "development.workflow.created",
                operation_id,
                {
                    "global_workflow_id": str(workflow_id),
                    "global_project_id": str(project.global_project_id),
                    "global_task_id": str(task.global_task_id),
                    "global_workspace_id": str(workspace.global_workspace_id),
                },
            )

        # Step 2: Deterministic agent selection.
        try:
            selection = self._selection.select_agent(
                database,
                AgentSelectionRequest(
                    task_type="TEXT_ONLY",
                    required_capabilities=("TEXT_ONLY",),
                    allowed_provider="ollama",
                    execution_mode="TEXT_ONLY",
                    task_id=task.global_task_id,
                ),
            )
            if not selection.selected or selection.agent_id is None or selection.proposal_id is None:
                raise WorkflowPolicyError(selection.selection_reason)
            self._transition(
                database,
                workflow_id,
                WorkflowStatus.AGENT_SELECTED,
                operation_id=operation_id,
                event_type="development.workflow.agent_selected",
                updates={
                    "global_agent_id": str(selection.agent_id),
                    "global_agent_proposal_id": str(selection.proposal_id),
                },
                payload={
                    "global_workflow_id": str(workflow_id),
                    "global_agent_id": str(selection.agent_id),
                    "agent_proposal_id": str(selection.proposal_id),
                },
            )
        except Exception as exc:
            self._fail_workflow(database, workflow_id, operation_id, str(exc))
            if isinstance(exc, DevelopmentWorkflowError):
                raise
            raise WorkflowPolicyError(str(exc)) from exc

        # Step 3: Authorize execution & build bounded workspace context.
        try:
            auth = self._orchestrator.authorize(
                database,
                task.global_task_id,
                AuthorizationRequest(
                    confirmed=True,
                    scope="TEXT_ONLY",
                    operator_label=request.operator_label,
                    proposal_id=selection.proposal_id,
                    agent_id=selection.agent_id,
                ),
                correlation_id=operation_id,
            )
            context = self._orchestrator.create_workspace_context(
                database,
                workspace.global_workspace_id,
                WorkspaceContextBuildRequest(
                    task_id=task.global_task_id,
                    execution_id=auth.execution_id,
                    relative_paths=request.context_relative_paths,
                    confirm_read=True,
                ),
                correlation_id=operation_id,
            )
            self._transition(
                database,
                workflow_id,
                WorkflowStatus.CONTEXT_READY,
                operation_id=operation_id,
                event_type="development.workflow.context_prepared",
                updates={
                    "global_execution_id": str(auth.execution_id),
                    "global_context_id": str(context.global_context_id),
                    "context_sha256": context.context_sha256,
                },
                payload={
                    "global_workflow_id": str(workflow_id),
                    "global_execution_id": str(auth.execution_id),
                    "global_context_id": str(context.global_context_id),
                    "context_sha256": context.context_sha256,
                },
            )
        except (
            ExecutionPolicyError,
            ExecutionConflictError,
            ExecutionValidationError,
            WorkspaceAccessError,
            WorkspaceValidationError,
            WorkspaceLimitError,
            WorkspaceNotFoundError,
        ) as exc:
            self._fail_workflow(database, workflow_id, operation_id, str(exc))
            raise WorkflowPolicyError(str(exc)) from exc
        except Exception as exc:
            self._fail_workflow(database, workflow_id, operation_id, str(exc))
            raise DevelopmentWorkflowError(str(exc)) from exc

        # Step 4: Execute local PI + Ollama with fixed Saturn Nexus prompt.
        try:
            self._transition(
                database,
                workflow_id,
                WorkflowStatus.RUNNING,
                operation_id=operation_id,
                event_type="development.workflow.started",
                payload={
                    "global_workflow_id": str(workflow_id),
                    "global_execution_id": str(auth.execution_id),
                },
            )
            criteria_tuple = tuple(c.description for c in task.acceptance_criteria)
            exec_result = self._orchestrator.execute(
                database,
                auth.execution_id,
                TextExecutionRequest(
                    confirm_task_text=True,
                    workspace_context_id=context.global_context_id,
                ),
                development_criteria=criteria_tuple,
            )
            if (
                exec_result.status is not ExecutionStatus.AWAITING_REVIEW
                or not exec_result.result
            ):
                raise DevelopmentWorkflowError(
                    f"Execution did not produce a valid result (status={exec_result.status.value}, error={exec_result.error_code})"
                )

            # Step 5: Strictly parse and validate structured JSON output.
            structured = self._parse_structured_output(exec_result.result)
            result_sha256 = hashlib.sha256(exec_result.result.encode("utf-8")).hexdigest()

            # Step 6: Create proposal in Workspace Change Manager (no direct workspace write).
            change_proposal = self._changes.propose_changes(
                database,
                WorkspaceChangeProposalCreate(
                    global_project_id=project.global_project_id,
                    global_workspace_id=workspace.global_workspace_id,
                    title=f"[Workflow] {task.title}"[:160],
                    summary=structured.solution_summary,
                    operations=tuple(
                        ChangeOperationInput(
                            operation_type=op.operation_type,
                            relative_path=op.relative_path,
                            proposed_content=op.proposed_content,
                        )
                        for op in structured.operations
                    ),
                ),
                correlation_id=operation_id,
            )

            self._transition(
                database,
                workflow_id,
                WorkflowStatus.PROPOSAL_CREATED,
                operation_id=operation_id,
                event_type="development.workflow.proposal_created",
                updates={
                    "global_change_id": str(change_proposal.global_change_id),
                    "result_sha256": result_sha256,
                    "structured_summary": structured.solution_summary,
                    "unresolved_limitations_json": list(structured.unresolved_limitations),
                },
                payload={
                    "global_workflow_id": str(workflow_id),
                    "global_change_id": str(change_proposal.global_change_id),
                    "proposal_sha256": change_proposal.proposal_sha256,
                },
            )
            return self._transition(
                database,
                workflow_id,
                WorkflowStatus.AWAITING_REVIEW,
                operation_id=operation_id,
            )
        except (WorkflowValidationError, WorkspaceChangeError) as exc:
            self._fail_workflow(database, workflow_id, operation_id, str(exc))
            raise WorkflowValidationError(str(exc)) from exc
        except Exception as exc:
            self._fail_workflow(database, workflow_id, operation_id, str(exc))
            if isinstance(exc, DevelopmentWorkflowError):
                raise
            raise DevelopmentWorkflowError(str(exc)) from exc

    def get_workflow(self, database: Database, workflow_id: UUID) -> DevelopmentWorkflowResponse:
        with database.session() as session:
            row = self._repository.get(session, workflow_id)
            if row is None:
                raise WorkflowNotFoundError(f"Development workflow '{workflow_id}' not found")
            response = self._to_response(row)
        return self._sync_with_change_proposal(database, response)

    def list_project_workflows(
        self,
        database: Database,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> DevelopmentWorkflowPage:
        with database.session() as session:
            rows, total = self._repository.list_by_project(
                session, project_id, limit=limit, offset=offset
            )
            items = [self._to_response(row) for row in rows]
        synced = tuple(self._sync_with_change_proposal(database, item) for item in items)
        return DevelopmentWorkflowPage(items=synced, total=total, limit=limit, offset=offset)

    def cancel_workflow(
        self,
        database: Database,
        workflow_id: UUID,
        request: DevelopmentWorkflowCancelRequest,
        *,
        correlation_id: UUID | None = None,
    ) -> DevelopmentWorkflowResponse:
        operation_id = correlation_id or uuid4()
        with database.session() as session:
            row = self._repository.get(session, workflow_id)
            if row is None:
                raise WorkflowNotFoundError(f"Development workflow '{workflow_id}' not found")
            current = WorkflowStatus(row.status)
            if WorkflowStatus.CANCELLED not in ALLOWED_WORKFLOW_TRANSITIONS[current]:
                raise WorkflowConflictError(
                    f"Workflow in status '{current.value}' cannot be cancelled"
                )
            now = datetime.now(UTC)
            row.status = WorkflowStatus.CANCELLED.value
            row.error_detail = f"Cancelled by operator: {request.reason}"
            row.updated_at = now
            row.completed_at = now
            session.flush()
            self._emit(
                session,
                "development.workflow.cancelled",
                operation_id,
                {
                    "global_workflow_id": row.global_workflow_id,
                    "reason": request.reason,
                },
            )
            return self._to_response(row)

    def _sync_with_change_proposal(
        self,
        database: Database,
        workflow: DevelopmentWorkflowResponse,
    ) -> DevelopmentWorkflowResponse:
        if workflow.global_change_id is None:
            return workflow
        if workflow.status not in {
            WorkflowStatus.AWAITING_REVIEW,
            WorkflowStatus.APPROVED,
            WorkflowStatus.APPLYING,
        }:
            return workflow

        proposal = self._changes.get_proposal(database, workflow.global_change_id)
        mapped = _CHANGE_TO_WORKFLOW_STATUS.get(proposal.status)
        if mapped is None or mapped is workflow.status:
            return workflow

        with database.session() as session:
            row = self._repository.get(session, workflow.global_workflow_id)
            assert row is not None
            row.status = mapped.value
            row.updated_at = datetime.now(UTC)
            if mapped in {WorkflowStatus.APPLIED, WorkflowStatus.REJECTED, WorkflowStatus.FAILED}:
                row.completed_at = row.updated_at
                if mapped is WorkflowStatus.FAILED and proposal.error_detail:
                    row.error_detail = proposal.error_detail
            session.flush()
            return self._to_response(row)

    @staticmethod
    def _parse_structured_output(raw_text: str) -> StructuredAgentProposal:
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise WorkflowValidationError("Agent output must be non-empty text")
        if len(raw_text.encode("utf-8")) > MAX_RESULT_BYTES:
            raise WorkflowValidationError(
                f"Agent output exceeds the {MAX_RESULT_BYTES}-byte limit"
            )

        candidate = raw_text.strip()
        if candidate.startswith("```"):
            lines = candidate.splitlines()
            if (
                len(lines) < 3
                or lines[0] != "```json"
                or lines[-1] != "```"
            ):
                raise WorkflowValidationError(
                    "Agent output must be one complete ```json``` block"
                )
            candidate = "\n".join(lines[1:-1])

        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise WorkflowValidationError(
                f"Agent output is not valid JSON: {exc.msg}"
            ) from exc
        if not isinstance(parsed, dict):
            raise WorkflowValidationError("Agent output must be a JSON object")
        try:
            proposal = StructuredAgentProposal.model_validate(parsed)
        except ValidationError as exc:
            raise WorkflowValidationError(f"Agent structured output validation failed: {exc}") from exc

        seen_paths: set[str] = set()
        for operation in proposal.operations:
            try:
                normalized_path = "/".join(normalize_relative_path(operation.relative_path))
            except WorkspaceValidationError as exc:
                raise WorkflowValidationError(
                    f"Agent operation path is invalid: {operation.relative_path}"
                ) from exc
            if normalized_path in seen_paths:
                raise WorkflowValidationError(
                    f"Agent output contains duplicate operation path: {normalized_path}"
                )
            seen_paths.add(normalized_path)
        return proposal

    def _transition(
        self,
        database: Database,
        workflow_id: UUID,
        next_status: WorkflowStatus,
        *,
        operation_id: UUID,
        event_type: str | None = None,
        updates: dict | None = None,
        payload: dict | None = None,
    ) -> DevelopmentWorkflowResponse:
        with database.session() as session:
            row = self._repository.get(session, workflow_id)
            assert row is not None
            current = WorkflowStatus(row.status)
            if next_status not in ALLOWED_WORKFLOW_TRANSITIONS[current]:
                raise WorkflowConflictError(
                    f"Invalid workflow transition {current.value} -> {next_status.value}"
                )
            row.status = next_status.value
            row.updated_at = datetime.now(UTC)
            if updates:
                for key, value in updates.items():
                    setattr(row, key, value)
            session.flush()
            if event_type is not None:
                self._emit(session, event_type, operation_id, payload or {})
            return self._to_response(row)

    def _fail_workflow(
        self,
        database: Database,
        workflow_id: UUID,
        operation_id: UUID,
        detail: str,
    ) -> None:
        now = datetime.now(UTC)
        with database.session() as session:
            row = self._repository.get(session, workflow_id)
            if row is None:
                return
            row.status = WorkflowStatus.FAILED.value
            row.error_detail = detail
            row.updated_at = now
            row.completed_at = now
            session.flush()
            self._emit(
                session,
                "development.workflow.failed",
                operation_id,
                {"global_workflow_id": row.global_workflow_id, "error": detail[:300]},
            )

    @staticmethod
    def _to_response(row: DevelopmentWorkflowRecord) -> DevelopmentWorkflowResponse:
        return DevelopmentWorkflowResponse(
            global_workflow_id=UUID(row.global_workflow_id),
            global_project_id=UUID(row.global_project_id),
            global_task_id=UUID(row.global_task_id),
            global_workspace_id=UUID(row.global_workspace_id),
            global_agent_id=UUID(row.global_agent_id) if row.global_agent_id else None,
            global_agent_proposal_id=(
                UUID(row.global_agent_proposal_id) if row.global_agent_proposal_id else None
            ),
            global_context_id=UUID(row.global_context_id) if row.global_context_id else None,
            global_execution_id=UUID(row.global_execution_id) if row.global_execution_id else None,
            global_change_id=UUID(row.global_change_id) if row.global_change_id else None,
            status=WorkflowStatus(row.status),
            operator_label=row.operator_label,
            context_sha256=row.context_sha256,
            result_sha256=row.result_sha256,
            structured_summary=row.structured_summary,
            unresolved_limitations=tuple(row.unresolved_limitations_json),
            error_detail=row.error_detail,
            created_at=row.created_at,
            updated_at=row.updated_at,
            completed_at=row.completed_at,
        )

    def _emit(
        self,
        session: Session,
        event_type: str,
        correlation_id: UUID,
        payload: dict,
    ) -> None:
        self._events.record(
            session,
            EventCreate(
                event_type=event_type,
                source_module="development_workflow",
                correlation_id=correlation_id,
                payload=payload,
            ),
        )
