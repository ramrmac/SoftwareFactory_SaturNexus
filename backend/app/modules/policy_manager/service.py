"""Policy checks for the first non-autonomous text-only execution flow."""

from uuid import UUID

from app.infrastructure.persistence.database import Database
from app.modules.execution_manager.exceptions import ExecutionPolicyError
from app.modules.execution_manager.contracts import MAX_INPUT_BYTES
from app.modules.project_manager.contracts import ProjectStatus
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import TaskStatus
from app.modules.task_manager.contracts import TaskResponse
from app.modules.task_manager.service import TaskManager


class PolicyManager:
    def __init__(
        self,
        *,
        task_manager: TaskManager | None = None,
        project_manager: ProjectManager | None = None,
    ) -> None:
        self._tasks = task_manager or TaskManager()
        self._projects = project_manager or ProjectManager()

    def authorize_text_execution(self, database: Database, task_id: UUID) -> TaskResponse:
        task = self._tasks.get_task(database, task_id)
        if task.status is not TaskStatus.READY:
            raise ExecutionPolicyError("Only READY tasks may be authorized")
        if not task.acceptance_criteria:
            raise ExecutionPolicyError("Task must define acceptance criteria")
        if (not task.description or not task.description.strip()
                or len(task.description.encode("utf-8")) > MAX_INPUT_BYTES):
            raise ExecutionPolicyError(
                f"Task must contain between 1 and {MAX_INPUT_BYTES} UTF-8 bytes of source text"
            )
        project = self._projects.get_project(database, task.global_project_id)
        if project.status is not ProjectStatus.ACTIVE:
            raise ExecutionPolicyError("Tasks in archived projects cannot be authorized")
        return task

    def authorize_workspace_read(
        self,
        database: Database,
        task_id: UUID,
        project_id: UUID,
    ) -> TaskResponse:
        """Authorize a bounded read only for a READY task in its active project."""
        task = self._tasks.get_task(database, task_id)
        if task.status is not TaskStatus.READY:
            raise ExecutionPolicyError("Workspace context can only be created for READY tasks")
        if task.global_project_id != project_id:
            raise ExecutionPolicyError("Workspace and task must belong to the same project")
        project = self._projects.get_project(database, project_id)
        if project.status is not ProjectStatus.ACTIVE:
            raise ExecutionPolicyError("Archived projects cannot read workspace files")
        return task
