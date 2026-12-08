"""Task lifecycle service independent of FastAPI and HTTP request objects."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.infrastructure.persistence.database import Database
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.repository import EventCausationError
from app.modules.event_system.service import EventService
from app.modules.project_manager.contracts import ProjectResponse, ProjectStatus
from app.modules.project_manager.exceptions import ProjectNotFoundError
from app.modules.project_manager.service import ProjectManager
from app.modules.task_manager.contracts import (
    CompletionDeclaration,
    TaskCompletion,
    TaskCreate,
    TaskFilters,
    TaskPage,
    TaskPriority,
    TaskResponse,
    TaskStatus,
    TaskUpdate,
)
from app.modules.task_manager.exceptions import (
    TaskConflictError,
    TaskNotFoundError,
    TaskProjectNotFoundError,
    TaskValidationError,
)
from app.modules.task_manager.models import TaskRecord
from app.modules.task_manager.repository import SqlAlchemyTaskRepository, TaskRepository

ALLOWED_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({TaskStatus.READY, TaskStatus.CANCELLED}),
    TaskStatus.READY: frozenset(
        {TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED, TaskStatus.CANCELLED}
    ),
    TaskStatus.IN_PROGRESS: frozenset(
        {TaskStatus.BLOCKED, TaskStatus.COMPLETED, TaskStatus.CANCELLED}
    ),
    TaskStatus.BLOCKED: frozenset({TaskStatus.READY, TaskStatus.CANCELLED}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


class TaskManager:
    """Canonical task service; project ownership remains with Project Manager."""

    def __init__(
        self,
        repository: TaskRepository | None = None,
        event_service: EventService | None = None,
        project_manager: ProjectManager | None = None,
    ) -> None:
        self._repository = repository or SqlAlchemyTaskRepository()
        self._event_service = event_service or EventService()
        self._project_manager = project_manager or ProjectManager()

    def create_task(
        self,
        database: Database,
        global_project_id: UUID,
        task: TaskCreate,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        self._require_active_project(database, global_project_id)
        self._require_task_workspace(database, global_project_id, task.workspace_id)
        now = datetime.now(UTC)
        criteria = [criterion.model_dump(mode="json") for criterion in task.acceptance_criteria]
        record = TaskRecord(
            global_task_id=str(uuid4()),
            global_project_id=str(global_project_id),
            global_workspace_id=str(task.workspace_id),
            title=task.title,
            description=task.description,
            status=TaskStatus.PENDING,
            priority=task.priority,
            created_at=now,
            updated_at=now,
            due_at=task.due_at,
            started_at=None,
            completed_at=None,
            cancelled_at=None,
            acceptance_criteria=criteria,
            completion_summary=None,
            completion_declaration=None,
        )
        try:
            with database.session() as session:
                self._repository.add(session, record)
                self._emit(
                    session,
                    "task.created",
                    record,
                    {
                        "global_task_id": record.global_task_id,
                        "global_project_id": record.global_project_id,
                        "global_workspace_id": record.global_workspace_id,
                        "status": record.status.value,
                        "priority": record.priority.value,
                    },
                    correlation_id=correlation_id,
                    causation_id=causation_id,
                )
                return TaskResponse.model_validate(record)
        except IntegrityError as exc:
            raise TaskConflictError(
                "The owning project changed or the task could not satisfy storage constraints"
            ) from exc

    def get_task(self, database: Database, global_task_id: UUID) -> TaskResponse:
        with database.session() as session:
            return self.get_task_in_session(session, global_task_id)

    def get_task_in_session(self, session: Session, global_task_id: UUID) -> TaskResponse:
        """Read through Task Manager within a caller-owned transaction."""
        return TaskResponse.model_validate(self._get_required(session, global_task_id))

    def list_project_tasks(
        self,
        database: Database,
        global_project_id: UUID,
        filters: TaskFilters,
    ) -> TaskPage:
        self._require_project(database, global_project_id)
        with database.session() as session:
            records, total = self._repository.list_project_tasks(
                session, global_project_id, filters
            )
            return TaskPage(
                items=tuple(TaskResponse.model_validate(record) for record in records),
                total=total,
                limit=filters.limit,
                offset=filters.offset,
            )

    def update_task(
        self,
        database: Database,
        global_task_id: UUID,
        updates: TaskUpdate,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        with database.session() as session:
            record = self._get_required(session, global_task_id)
            self._reject_terminal_mutation(record)
            changes = updates.model_dump(exclude_unset=True)
            if "acceptance_criteria" in changes:
                changes["acceptance_criteria"] = [
                    criterion.model_dump(mode="json")
                    for criterion in updates.acceptance_criteria or []
                ]
            changed_fields = [
                name for name, value in changes.items() if getattr(record, name) != value
            ]
            if not changed_fields:
                return TaskResponse.model_validate(record)
            for name in changed_fields:
                setattr(record, name, changes[name])
            record.updated_at = datetime.now(UTC)
            session.flush()
            self._emit(
                session,
                "task.updated",
                record,
                {
                    "global_task_id": record.global_task_id,
                    "global_project_id": record.global_project_id,
                    "changed_fields": sorted(changed_fields),
                    "priority": record.priority.value,
                },
                correlation_id=correlation_id,
                causation_id=causation_id,
            )
            return TaskResponse.model_validate(record)

    def transition_task(
        self,
        database: Database,
        global_task_id: UUID,
        new_status: TaskStatus,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        if new_status is TaskStatus.COMPLETED:
            raise TaskConflictError("Use complete_task with a result summary and requester confirmation")
        operation_correlation_id = correlation_id or uuid4()
        with database.session() as session:
            return self.transition_task_in_session(
                session,
                global_task_id,
                new_status,
                correlation_id=operation_correlation_id,
                causation_id=causation_id,
            )

    def transition_task_in_session(
        self,
        session: Session,
        global_task_id: UUID,
        new_status: TaskStatus,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        """Apply a transition inside a caller-owned transaction for cross-module atomicity."""
        if new_status is TaskStatus.COMPLETED:
            raise TaskConflictError("Use complete_task with a result summary and requester confirmation")
        record = self._get_required(session, global_task_id)
        self._apply_transition(
            session,
            record,
            new_status,
            correlation_id=correlation_id or uuid4(),
            causation_id=causation_id,
        )
        return TaskResponse.model_validate(record)

    def complete_task(
        self,
        database: Database,
        global_task_id: UUID,
        completion: TaskCompletion,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        operation_correlation_id = correlation_id or uuid4()
        with database.session() as session:
            return self.complete_task_in_session(
                session,
                global_task_id,
                completion,
                correlation_id=operation_correlation_id,
                causation_id=causation_id,
            )

    def complete_task_in_session(
        self,
        session: Session,
        global_task_id: UUID,
        completion: TaskCompletion,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        """Complete using Task Manager rules in a transaction owned by a caller."""
        operation_correlation_id = correlation_id or uuid4()
        record = self._get_required(session, global_task_id)
        if record.status is not TaskStatus.IN_PROGRESS:
            raise TaskConflictError("Only an in-progress task can be completed")
        if not record.acceptance_criteria:
            raise TaskValidationError("Task has no acceptance criteria to confirm")
        if completion.acceptance_criteria_satisfied is not True:
            raise TaskValidationError("Requester must explicitly confirm acceptance criteria")

        now = datetime.now(UTC)
        previous_status = record.status
        record.status = TaskStatus.COMPLETED
        record.completion_summary = completion.completion_summary
        record.completion_declaration = CompletionDeclaration(
            declared_by="requester",
            acceptance_criteria_satisfied=True,
            declared_at=now,
        ).model_dump(mode="json")
        record.completed_at = now
        record.updated_at = now
        session.flush()
        payload = self._status_payload(record, previous_status)
        self._emit(
            session,
            "task.status_changed",
            record,
            payload,
            correlation_id=operation_correlation_id,
            causation_id=causation_id,
        )
        self._emit(
            session,
            "task.completed",
            record,
            {**payload, "completion_declaration": "requester_declaration"},
            correlation_id=operation_correlation_id,
            causation_id=causation_id,
        )
        return TaskResponse.model_validate(record)

    def cancel_task(
        self,
        database: Database,
        global_task_id: UUID,
        *,
        correlation_id: UUID | None = None,
        causation_id: UUID | None = None,
    ) -> TaskResponse:
        return self.transition_task(
            database,
            global_task_id,
            TaskStatus.CANCELLED,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )

    def _require_project(self, database: Database, global_project_id: UUID) -> ProjectResponse:
        try:
            return self._project_manager.get_project(database, global_project_id)
        except ProjectNotFoundError as exc:
            raise TaskProjectNotFoundError("Owning project was not found") from exc

    def _require_active_project(
        self, database: Database, global_project_id: UUID
    ) -> ProjectResponse:
        project = self._require_project(database, global_project_id)
        if project.status is ProjectStatus.ARCHIVED:
            raise TaskConflictError("Tasks cannot be created in an archived project")
        return project

    @staticmethod
    def _require_task_workspace(
        database: Database,
        global_project_id: UUID,
        workspace_id: UUID,
    ) -> None:
        # Import lazily because Workspace Manager uses Task Manager for context reads.
        from app.modules.workspace_manager.contracts import WorkspaceValidationStatus
        from app.modules.workspace_manager.exceptions import WorkspaceNotFoundError
        from app.modules.workspace_manager.service import WorkspaceManager

        try:
            workspace = WorkspaceManager().get_workspace(database, workspace_id)
        except WorkspaceNotFoundError as exc:
            raise TaskValidationError("Workspace was not found") from exc
        if workspace.global_project_id != global_project_id:
            raise TaskValidationError("Workspace must belong to the task project")
        if (
            workspace.validation_status is not WorkspaceValidationStatus.VALID
            or not workspace.enabled
        ):
            raise TaskValidationError("Workspace must be validated and enabled")

    def _get_required(self, session: Session, global_task_id: UUID) -> TaskRecord:
        record = self._repository.get(session, global_task_id)
        if record is None:
            raise TaskNotFoundError("Task was not found")
        return record

    @staticmethod
    def _reject_terminal_mutation(record: TaskRecord) -> None:
        if record.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
            raise TaskConflictError("Terminal tasks cannot be updated")

    def _apply_transition(
        self,
        session: Session,
        record: TaskRecord,
        new_status: TaskStatus,
        *,
        correlation_id: UUID | None,
        causation_id: UUID | None,
    ) -> None:
        self._reject_terminal_mutation(record)
        if new_status not in ALLOWED_TRANSITIONS[record.status]:
            raise TaskConflictError(
                f"Transition from {record.status.value} to {new_status.value} is not allowed"
            )

        now = datetime.now(UTC)
        previous_status = record.status
        record.status = new_status
        record.updated_at = now
        if new_status is TaskStatus.IN_PROGRESS and record.started_at is None:
            record.started_at = now
        if new_status is TaskStatus.CANCELLED:
            record.cancelled_at = now
        session.flush()
        payload = self._status_payload(record, previous_status)
        self._emit(
            session,
            "task.status_changed",
            record,
            payload,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
        if new_status is TaskStatus.CANCELLED:
            self._emit(
                session,
                "task.cancelled",
                record,
                payload,
                correlation_id=correlation_id,
                causation_id=causation_id,
            )

    @staticmethod
    def _status_payload(record: TaskRecord, previous_status: TaskStatus) -> dict[str, object]:
        return {
            "global_task_id": record.global_task_id,
            "global_project_id": record.global_project_id,
            "previous_status": previous_status.value,
            "new_status": record.status.value,
            "priority": record.priority.value,
        }

    def _emit(
        self,
        session: Session,
        event_type: str,
        task: TaskRecord,
        payload: dict[str, object],
        *,
        correlation_id: UUID | None,
        causation_id: UUID | None,
    ) -> None:
        try:
            self._event_service.record(
                session,
                EventCreate(
                    event_type=event_type,
                    source_module="task_manager",
                    correlation_id=correlation_id or uuid4(),
                    causation_id=causation_id,
                    payload=payload,
                ),
            )
        except EventCausationError as exc:
            raise TaskValidationError("causation_id must identify an existing event") from exc
