"""Application-level coordinator for the first controlled execution circuit."""

from uuid import UUID

from app.infrastructure.persistence.database import Database
from app.modules.execution_manager.contracts import (
    AuthorizationRequest,
    AuthorizationResponse,
    ExecutionPage,
    ExecutionResponse,
    HumanReviewRequest,
    TextExecutionRequest,
)
from app.modules.execution_manager.service import ExecutionManager


class Orchestrator:
    def __init__(self, execution_manager: ExecutionManager) -> None:
        self._executions = execution_manager

    def authorize(
        self, database: Database, task_id: UUID, request: AuthorizationRequest, *, correlation_id=None
    ):
        return self._executions.authorize(
            database, task_id, request, correlation_id=correlation_id
        )

    def execute(self, database: Database, execution_id: UUID, request: TextExecutionRequest):
        return self._executions.execute(database, execution_id, request)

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
