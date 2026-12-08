"""Application-level coordinator for the first controlled execution circuit."""

from uuid import UUID

from app.infrastructure.persistence.database import Database
from app.modules.agent_manager.contracts import AgentSelectionRequest, AgentSelectionResponse
from app.modules.agent_manager.selection import AgentSelectionService
from app.modules.agent_manager.service import AgentManagerService
from app.modules.execution_manager.contracts import (
    AuthorizationRequest,
    AuthorizationResponse,
    ExecutionPage,
    ExecutionResponse,
    HumanReviewRequest,
    TextExecutionRequest,
)
from app.modules.execution_manager.service import ExecutionManager
from app.modules.workspace_manager.contracts import (
    WorkspaceContextBuildRequest,
    WorkspaceContextPage,
    WorkspaceContextResponse,
)
from app.modules.workspace_manager.service import WorkspaceManager


class Orchestrator:
    def __init__(
        self,
        execution_manager: ExecutionManager,
        workspace_manager: WorkspaceManager | None = None,
        agent_manager: AgentManagerService | None = None,
        agent_selection: AgentSelectionService | None = None,
    ) -> None:
        self._executions = execution_manager
        self._workspaces = workspace_manager or WorkspaceManager()
        self._agents = agent_manager or AgentManagerService()
        self._agent_selection = agent_selection or AgentSelectionService()

    def propose_agent_for_task(
        self,
        database: Database,
        request: AgentSelectionRequest,
    ) -> AgentSelectionResponse:
        """Deterministically propose a candidate agent without authorizing execution."""
        return self._agent_selection.select_agent(database, request)

    def authorize(
        self, database: Database, task_id: UUID, request: AuthorizationRequest, *, correlation_id=None
    ):
        return self._executions.authorize(
            database, task_id, request, correlation_id=correlation_id
        )

    def execute(
        self,
        database: Database,
        execution_id: UUID,
        request: TextExecutionRequest,
        *,
        development_criteria: tuple[str, ...] | None = None,
    ):
        if request.workspace_context_id is None:
            return self._executions.execute(
                database,
                execution_id,
                request,
                development_criteria=development_criteria,
            )
        context = self._workspaces.get_context_for_execution(
            database,
            request.workspace_context_id,
            execution_id,
        )
        return self._executions.execute(
            database,
            execution_id,
            request,
            workspace_context=context,
            development_criteria=development_criteria,
        )

    def create_workspace_context(
        self,
        database: Database,
        workspace_id: UUID,
        request: WorkspaceContextBuildRequest,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceContextResponse:
        execution = None
        if request.execution_id is not None:
            execution = self._executions.verify_workspace_authorization(
                database,
                request.execution_id,
                request.task_id,
            )
        return self._workspaces.create_context(
            database,
            workspace_id,
            request,
            execution=execution,
            correlation_id=correlation_id,
        )

    def get_workspace_context(
        self,
        database: Database,
        context_id: UUID,
    ) -> WorkspaceContextResponse:
        return self._workspaces.get_context(database, context_id)

    def list_task_workspace_contexts(
        self,
        database: Database,
        task_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> WorkspaceContextPage:
        return self._workspaces.list_task_contexts(
            database, task_id, limit=limit, offset=offset
        )

    def review(self, database: Database, execution_id: UUID, request: HumanReviewRequest):
        return self._executions.review(database, execution_id, request)

    def get_execution(self, database: Database, execution_id: UUID) -> ExecutionResponse:
        return self._executions.get_execution(database, execution_id)

    def list_task_executions(
        self, database: Database, task_id: UUID, *, limit: int, offset: int
    ) -> ExecutionPage:
        return self._executions.list_task_executions(
            database, task_id, limit=limit, offset=offset
        )
