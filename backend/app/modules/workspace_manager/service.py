"""Workspace lifecycle, explicit reads, and immutable context evidence."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.persistence.database import Database
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService
from app.modules.execution_manager.contracts import ExecutionResponse, ExecutionStatus
from app.modules.execution_manager.models import ExecutionRecord
from app.modules.policy_manager.service import PolicyManager
from app.modules.project_manager.contracts import ProjectStatus
from app.modules.project_manager.models import ProjectRecord
from app.modules.workspace_manager.contracts import (
    MAX_CONTEXT_FILES,
    MAX_CONTEXTS_PER_WORKSPACE,
    MAX_WORKSPACES_PER_PROJECT,
    WorkspaceContextBuildRequest,
    WorkspaceContextFile,
    WorkspaceContextPage,
    WorkspaceContextFileSummary,
    WorkspaceContextResponse,
    WorkspaceContextSummary,
    WorkspaceCreate,
    WorkspaceExcludedEntry,
    WorkspaceInventoryEntry,
    WorkspaceInventoryResponse,
    WorkspacePage,
    WorkspacePathValidationResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
    WorkspaceValidationStatus,
)
from app.modules.workspace_manager.exceptions import (
    WorkspaceAccessError,
    WorkspaceConflictError,
    WorkspaceLimitError,
    WorkspaceNotFoundError,
    WorkspaceValidationError,
)
from app.modules.workspace_manager.filesystem import (
    inventory_workspace,
    normalize_relative_path,
    read_workspace_file,
    validate_workspace_root,
)
from app.modules.workspace_manager.models import WorkspaceContextRecord, WorkspaceRecord
from app.modules.workspace_manager.repository import (
    SqlAlchemyWorkspaceRepository,
    WorkspaceRepository,
)
from app.modules.task_manager.service import TaskManager


class WorkspaceManager:
    """Canonical workspace service; filesystem access is read-only and bounded."""

    def __init__(
        self,
        repository: WorkspaceRepository | None = None,
        event_service: EventService | None = None,
        policy_manager: PolicyManager | None = None,
        task_manager: TaskManager | None = None,
    ) -> None:
        self._repository = repository or SqlAlchemyWorkspaceRepository()
        self._events = event_service or EventService()
        self._policy = policy_manager or PolicyManager()
        self._tasks = task_manager or TaskManager()

    def register_workspace(
        self,
        database: Database,
        request: WorkspaceCreate,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceResponse:
        with database.session() as session:
            project = session.scalar(
                select(ProjectRecord).where(
                    ProjectRecord.global_project_id == str(request.global_project_id)
                )
            )
            if project is None:
                raise WorkspaceNotFoundError("Project was not found")
            if project.status is not ProjectStatus.ACTIVE:
                raise WorkspaceConflictError("Archived projects cannot register a workspace")
            workspace_count = session.scalar(
                select(func.count()).select_from(WorkspaceRecord).where(
                    WorkspaceRecord.global_project_id == str(request.global_project_id)
                )
            ) or 0
            if workspace_count >= MAX_WORKSPACES_PER_PROJECT:
                raise WorkspaceLimitError("Project workspace registration limit reached")
            now = datetime.now(UTC)
            record = WorkspaceRecord(
                global_workspace_id=str(uuid4()),
                global_project_id=str(request.global_project_id),
                declared_path=request.declared_path,
                validated_path=None,
                validation_status=WorkspaceValidationStatus.UNVALIDATED.value,
                enabled=False,
                additional_excluded_names=list(request.additional_excluded_names),
                max_depth=request.max_depth,
                max_inventory_files=request.max_inventory_files,
                max_file_bytes=request.max_file_bytes,
                max_context_bytes=request.max_context_bytes,
                created_at=now,
                updated_at=now,
                validated_at=None,
            )
            self._repository.add_workspace(session, record)
            self._emit(
                session,
                "workspace.registered",
                {"global_workspace_id": record.global_workspace_id,
                 "global_project_id": record.global_project_id},
                correlation_id=correlation_id,
            )
            return WorkspaceResponse.model_validate(record)

    def get_workspace(self, database: Database, workspace_id: UUID) -> WorkspaceResponse:
        with database.session() as session:
            record = self._get_workspace(session, workspace_id)
            return WorkspaceResponse.model_validate(record)

    def list_workspaces(
        self,
        database: Database,
        project_id: UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> WorkspacePage:
        if limit < 1 or limit > 100 or offset < 0 or offset > 100_000:
            raise ValueError("pagination is outside the allowed range")
        with database.session() as session:
            project = session.scalar(
                select(ProjectRecord).where(
                    ProjectRecord.global_project_id == str(project_id)
                )
            )
            if project is None:
                raise WorkspaceNotFoundError("Project was not found")
            records, total = self._repository.list_workspaces(
                session, project_id, limit=limit, offset=offset
            )
            return WorkspacePage(
                items=tuple(WorkspaceResponse.model_validate(record) for record in records),
                total=total,
                limit=limit,
                offset=offset,
            )

    def update_workspace(
        self,
        database: Database,
        workspace_id: UUID,
        request: WorkspaceUpdate,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceResponse:
        with database.session() as session:
            record = self._get_workspace(session, workspace_id, for_update=True)
            changes = request.model_dump(exclude_unset=True)
            changed_fields = [
                key for key, value in changes.items()
                if getattr(record, key) != (list(value) if key == "additional_excluded_names" and value is not None else value)
            ]
            if not changed_fields:
                return WorkspaceResponse.model_validate(record)
            if "declared_path" in changes:
                record.declared_path = changes["declared_path"]
            if "additional_excluded_names" in changes:
                record.additional_excluded_names = list(changes["additional_excluded_names"])
            for name in ("max_depth", "max_inventory_files", "max_file_bytes", "max_context_bytes"):
                if name in changes:
                    setattr(record, name, changes[name])
            record.enabled = False
            record.validation_status = WorkspaceValidationStatus.UNVALIDATED.value
            record.validated_path = None
            record.validated_at = None
            record.updated_at = datetime.now(UTC)
            session.flush()
            self._emit(
                session,
                "workspace.updated",
                {
                    "global_workspace_id": record.global_workspace_id,
                    "global_project_id": record.global_project_id,
                    "changed_fields": sorted(changed_fields),
                    "enabled": False,
                },
                correlation_id=correlation_id,
            )
            return WorkspaceResponse.model_validate(record)

    def validate_workspace(
        self,
        database: Database,
        workspace_id: UUID,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspacePathValidationResponse:
        with database.session() as session:
            record = self._get_workspace(session, workspace_id, for_update=True)
            now = datetime.now(UTC)
            try:
                canonical_path = validate_workspace_root(record.declared_path)
            except (WorkspaceValidationError, WorkspaceAccessError) as exc:
                record.enabled = False
                record.validated_path = None
                record.validation_status = WorkspaceValidationStatus.INVALID.value
                record.validated_at = now
                record.updated_at = now
                session.flush()
                self._emit(
                    session,
                    "workspace.validated",
                    {
                        "global_workspace_id": record.global_workspace_id,
                        "global_project_id": record.global_project_id,
                        "valid": False,
                    },
                    correlation_id=correlation_id,
                )
                response = WorkspacePathValidationResponse(
                    workspace=WorkspaceResponse.model_validate(record),
                    valid=False,
                    message=str(exc),
                )
            else:
                record.enabled = False
                record.validated_path = canonical_path
                record.validation_status = WorkspaceValidationStatus.VALID.value
                record.validated_at = now
                record.updated_at = now
                session.flush()
                self._emit(
                    session,
                    "workspace.validated",
                    {
                        "global_workspace_id": record.global_workspace_id,
                        "global_project_id": record.global_project_id,
                        "valid": True,
                    },
                    correlation_id=correlation_id,
                )
                response = WorkspacePathValidationResponse(
                    workspace=WorkspaceResponse.model_validate(record),
                    valid=True,
                    message="Workspace directory validated; explicit activation is still required",
                )
            return response

    def enable_workspace(
        self,
        database: Database,
        workspace_id: UUID,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspacePathValidationResponse:
        with database.session() as session:
            record = self._get_workspace(session, workspace_id, for_update=True)
            if record.validation_status != WorkspaceValidationStatus.VALID.value or not record.validated_path:
                raise WorkspaceConflictError("Workspace must be validated before activation")
            now = datetime.now(UTC)
            try:
                current_path = validate_workspace_root(record.declared_path)
            except (WorkspaceValidationError, WorkspaceAccessError) as exc:
                current_path = None
                validation_message = str(exc)
            else:
                validation_message = "Workspace root changed after validation"
            if current_path != record.validated_path:
                record.enabled = False
                record.validated_path = None
                record.validation_status = WorkspaceValidationStatus.INVALID.value
                record.validated_at = now
                record.updated_at = now
                session.flush()
                self._emit(
                    session,
                    "workspace.validated",
                    {
                        "global_workspace_id": record.global_workspace_id,
                        "global_project_id": record.global_project_id,
                        "valid": False,
                    },
                    correlation_id=correlation_id,
                )
                return WorkspacePathValidationResponse(
                    workspace=WorkspaceResponse.model_validate(record),
                    valid=False,
                    message=validation_message,
                )
            record.enabled = True
            record.updated_at = now
            session.flush()
            self._emit(
                session,
                "workspace.enabled",
                {
                    "global_workspace_id": record.global_workspace_id,
                    "global_project_id": record.global_project_id,
                },
                correlation_id=correlation_id,
            )
            return WorkspacePathValidationResponse(
                workspace=WorkspaceResponse.model_validate(record),
                valid=True,
                message="Workspace activated for explicit, bounded reads",
            )

    def disable_workspace(
        self,
        database: Database,
        workspace_id: UUID,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceResponse:
        with database.session() as session:
            record = self._get_workspace(session, workspace_id, for_update=True)
            if record.enabled:
                record.enabled = False
                record.updated_at = datetime.now(UTC)
                session.flush()
                self._emit(
                    session,
                    "workspace.disabled",
                    {
                        "global_workspace_id": record.global_workspace_id,
                        "global_project_id": record.global_project_id,
                    },
                    correlation_id=correlation_id,
                )
            return WorkspaceResponse.model_validate(record)

    def inventory(
        self,
        database: Database,
        workspace_id: UUID,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceInventoryResponse:
        with database.session() as session:
            record = self._get_workspace(session, workspace_id, for_update=True)
            error = self._ensure_current_workspace(session, record, correlation_id)
            if error:
                response = None
            else:
                assert record.validated_path is not None
                inventory = inventory_workspace(
                    record.validated_path,
                    additional_excluded_names=tuple(record.additional_excluded_names),
                    max_depth=record.max_depth,
                    max_files=record.max_inventory_files,
                    max_file_size=record.max_file_bytes,
                )
                scanned_at = datetime.now(UTC)
                self._emit(
                    session,
                    "workspace.inventory_scanned",
                    {
                        "global_workspace_id": record.global_workspace_id,
                        "global_project_id": record.global_project_id,
                        "file_count": len(inventory.entries),
                        "excluded_count": len(inventory.excluded),
                        "truncated": inventory.truncated,
                    },
                    correlation_id=correlation_id,
                )
                response = WorkspaceInventoryResponse(
                    global_workspace_id=UUID(record.global_workspace_id),
                    scanned_at=scanned_at,
                    entries=tuple(
                        WorkspaceInventoryEntry(
                            relative_path=item.relative_path,
                            size_bytes=item.size_bytes,
                            modified_at=item.modified_at,
                        )
                        for item in inventory.entries
                    ),
                    excluded=tuple(
                        WorkspaceExcludedEntry(
                            relative_path=item.relative_path,
                            reason=item.reason,
                        )
                        for item in inventory.excluded
                    ),
                    truncated=inventory.truncated,
                    limits={
                        "max_depth": record.max_depth,
                        "max_inventory_files": record.max_inventory_files,
                        "max_file_bytes": record.max_file_bytes,
                        "max_context_bytes": record.max_context_bytes,
                    },
                    warnings=inventory.warnings,
                )
        if error:
            raise WorkspaceConflictError(error)
        assert response is not None
        return response

    def create_context(
        self,
        database: Database,
        workspace_id: UUID,
        request: WorkspaceContextBuildRequest,
        *,
        execution: ExecutionResponse | None = None,
        correlation_id: UUID | None = None,
    ) -> WorkspaceContextResponse:
        if request.execution_id is not None:
            if execution is None:
                raise WorkspaceConflictError("Execution authorization must be verified by the orchestrator")
            if (
                execution.execution_id != request.execution_id
                or execution.task_id != request.task_id
                or execution.status is not ExecutionStatus.AUTHORIZED
            ):
                raise WorkspaceConflictError("Workspace context must match an authorized task execution")
        elif execution is not None:
            raise WorkspaceConflictError("Unexpected execution context")

        with database.session() as session:
            record = self._get_workspace(session, workspace_id, for_update=True)
            error = self._ensure_current_workspace(session, record, correlation_id)
            if error:
                response = None
            else:
                if request.execution_id is not None:
                    execution_record = session.scalar(
                        select(ExecutionRecord)
                        .where(
                            ExecutionRecord.global_execution_id == str(request.execution_id)
                        )
                        .with_for_update()
                    )
                    if (
                        execution_record is None
                        or execution_record.status != ExecutionStatus.AUTHORIZED.value
                        or execution_record.authorization_consumed_at is not None
                        or execution_record.expires_at <= datetime.now(UTC)
                        or execution_record.global_task_id != str(request.task_id)
                    ):
                        raise WorkspaceConflictError(
                            "Workspace context requires an active authorization for the selected task"
                        )
                task = self._policy.authorize_workspace_read(
                    database,
                    request.task_id,
                    UUID(record.global_project_id),
                )
                if record.validated_path is None:
                    raise WorkspaceConflictError("Workspace has not been validated")
                context_count = session.scalar(
                    select(func.count()).select_from(WorkspaceContextRecord).where(
                        WorkspaceContextRecord.global_workspace_id == record.global_workspace_id
                    )
                ) or 0
                if context_count >= MAX_CONTEXTS_PER_WORKSPACE:
                    raise WorkspaceLimitError("Workspace context evidence limit reached")
                files, warnings, total_bytes = self._read_selected_files(record, request)
                if not files:
                    raise WorkspaceValidationError(
                        "No selected file could be included in the workspace context"
                    )
                context_id = uuid4()
                generated_at = datetime.now(UTC)
                context_manifest = {
                    "workspace_id": record.global_workspace_id,
                    "project_id": record.global_project_id,
                    "task_id": str(task.global_task_id),
                    "execution_id": str(request.execution_id) if request.execution_id else None,
                    "files": [item.model_dump(mode="json") for item in files],
                }
                context_sha256 = _sha256_json(context_manifest)
                limits = {
                    "max_context_bytes": record.max_context_bytes,
                    "max_file_bytes": record.max_file_bytes,
                    "max_files": MAX_CONTEXT_FILES,
                }
                context_record = WorkspaceContextRecord(
                    global_context_id=str(context_id),
                    global_workspace_id=record.global_workspace_id,
                    global_project_id=record.global_project_id,
                    global_task_id=str(task.global_task_id),
                    global_execution_id=str(request.execution_id) if request.execution_id else None,
                    context_sha256=context_sha256,
                    total_bytes=total_bytes,
                    files_json=[item.model_dump(mode="json") for item in files],
                    warnings_json=list(warnings),
                    limits_json=limits,
                    generated_at=generated_at,
                )
                self._repository.add_context(session, context_record)
                self._emit(
                    session,
                    "workspace.context_created",
                    {
                        "context_id": str(context_id),
                        "global_workspace_id": record.global_workspace_id,
                        "global_project_id": record.global_project_id,
                        "global_task_id": str(task.global_task_id),
                        "global_execution_id": str(request.execution_id) if request.execution_id else None,
                        "context_sha256": context_sha256,
                        "file_count": len(files),
                        "total_bytes": total_bytes,
                        "files": [
                            {
                                "relative_path": item.relative_path,
                                "sha256": item.sha256,
                                "size_bytes": item.size_bytes,
                            }
                            for item in files
                        ],
                    },
                    correlation_id=correlation_id,
                )
                response = WorkspaceContextResponse(
                    global_context_id=context_id,
                    global_workspace_id=UUID(record.global_workspace_id),
                    global_project_id=UUID(record.global_project_id),
                    global_task_id=task.global_task_id,
                    global_execution_id=request.execution_id,
                    generated_at=generated_at,
                    context_sha256=context_sha256,
                    total_bytes=total_bytes,
                    files=tuple(files),
                    warnings=tuple(warnings),
                    limits=limits,
                )
        if error:
            raise WorkspaceConflictError(error)
        assert response is not None
        return response

    def get_context(self, database: Database, context_id: UUID) -> WorkspaceContextResponse:
        with database.session() as session:
            record = self._repository.get_context(session, context_id)
            if record is None:
                raise WorkspaceNotFoundError("Workspace context was not found")
            return _context_response(record, verify_hash=True)

    def get_context_for_execution(
        self,
        database: Database,
        context_id: UUID,
        execution_id: UUID,
    ) -> WorkspaceContextResponse:
        response = self.get_context(database, context_id)
        if response.global_execution_id != execution_id:
            raise WorkspaceConflictError("Workspace context is not linked to this execution")
        return response

    def list_task_contexts(
        self,
        database: Database,
        task_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> WorkspaceContextPage:
        if limit < 1 or limit > 100 or offset < 0 or offset > 100_000:
            raise ValueError("pagination is outside the allowed range")
        self._tasks.get_task(database, task_id)
        with database.session() as session:
            statement = select(WorkspaceContextRecord).where(
                WorkspaceContextRecord.global_task_id == str(task_id)
            )
            total = session.scalar(
                select(func.count()).select_from(statement.subquery())
            ) or 0
            records = session.scalars(
                statement.order_by(
                    WorkspaceContextRecord.generated_at.desc(),
                    WorkspaceContextRecord.global_context_id.asc(),
                )
                .limit(limit)
                .offset(offset)
            ).all()
            return WorkspaceContextPage(
                items=tuple(_context_summary(record) for record in records),
                total=total,
                limit=limit,
                offset=offset,
            )

    def _read_selected_files(
        self,
        record: WorkspaceRecord,
        request: WorkspaceContextBuildRequest,
    ) -> tuple[list[WorkspaceContextFile], list[str], int]:
        assert record.validated_path is not None
        files: list[WorkspaceContextFile] = []
        warnings: list[str] = []
        total_bytes = 0
        prompt_entries: list[str] = []
        seen: set[str] = set()
        for requested_path in request.relative_paths:
            if len(files) >= MAX_CONTEXT_FILES:
                warnings.append("Maximum selected file count reached; remaining files were omitted")
                break
            try:
                normalized = "/".join(normalize_relative_path(requested_path))
            except WorkspaceValidationError as exc:
                warnings.append(f"File omitted ({requested_path}): {exc}")
                continue
            if normalized in seen:
                warnings.append(f"Duplicate file omitted: {normalized}")
                continue
            seen.add(normalized)
            separator_bytes = 2 if prompt_entries else 0
            file_prefix = f"FILE: {normalized}\n"
            prefix_bytes = len(file_prefix.encode("utf-8")) + separator_bytes
            remaining = record.max_context_bytes - total_bytes - prefix_bytes
            if remaining <= 0:
                warnings.append("Context byte limit reached; remaining files were omitted")
                break
            try:
                read = read_workspace_file(
                    record.validated_path,
                    normalized,
                    max_file_bytes=min(record.max_file_bytes, remaining),
                    additional_excluded_names=tuple(record.additional_excluded_names),
                )
            except (WorkspaceAccessError, WorkspaceLimitError, WorkspaceValidationError) as exc:
                warnings.append(f"File omitted ({normalized}): {exc}")
                continue
            size_bytes = len(read.raw_bytes)
            prompt_entry = f"FILE: {read.relative_path}\n{read.content}"
            candidate_prompt = "\n\n".join((*prompt_entries, prompt_entry))
            candidate_bytes = len(candidate_prompt.encode("utf-8"))
            if candidate_bytes > record.max_context_bytes:
                warnings.append(f"File omitted ({normalized}): context byte limit reached")
                continue
            files.append(
                WorkspaceContextFile(
                    relative_path=read.relative_path,
                    content=read.content,
                    sha256=hashlib.sha256(read.raw_bytes).hexdigest(),
                    size_bytes=size_bytes,
                    encoding=read.encoding,
                    read_at=datetime.now(UTC),
                )
            )
            prompt_entries.append(prompt_entry)
            total_bytes = candidate_bytes
        return files, warnings, total_bytes

    def _ensure_current_workspace(
        self,
        session: Session,
        record: WorkspaceRecord,
        correlation_id: UUID | None,
    ) -> str | None:
        if not record.enabled or record.validation_status != WorkspaceValidationStatus.VALID.value:
            return "Workspace must be valid and explicitly enabled"
        now = datetime.now(UTC)
        try:
            current_path = validate_workspace_root(record.declared_path)
        except (WorkspaceValidationError, WorkspaceAccessError) as exc:
            current_path = None
            message = str(exc)
        else:
            message = "Workspace root changed after validation"
        if current_path == record.validated_path:
            return None
        record.enabled = False
        record.validation_status = WorkspaceValidationStatus.INVALID.value
        record.validated_path = None
        record.validated_at = now
        record.updated_at = now
        session.flush()
        self._emit(
            session,
            "workspace.validated",
            {
                "global_workspace_id": record.global_workspace_id,
                "global_project_id": record.global_project_id,
                "valid": False,
            },
            correlation_id=correlation_id,
        )
        return message

    def _get_workspace(
        self,
        session: Session,
        workspace_id: UUID,
        *,
        for_update: bool = False,
    ) -> WorkspaceRecord:
        record = self._repository.get_workspace(session, workspace_id, for_update=for_update)
        if record is None:
            raise WorkspaceNotFoundError("Workspace was not found")
        return record

    def _emit(
        self,
        session: Session,
        event_type: str,
        payload: dict[str, object],
        *,
        correlation_id: UUID | None,
    ) -> None:
        self._events.record(
            session,
            EventCreate(
                event_type=event_type,
                source_module="workspace_manager",
                correlation_id=correlation_id or uuid4(),
                payload=payload,
            ),
        )


def _sha256_json(value: dict[str, Any]) -> str:
    serialized = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _context_response(
    record: WorkspaceContextRecord,
    *,
    verify_hash: bool,
) -> WorkspaceContextResponse:
    files = tuple(
        WorkspaceContextFile.model_validate(file_data)
        for file_data in record.files_json
    )
    if verify_hash:
        manifest = {
            "workspace_id": record.global_workspace_id,
            "project_id": record.global_project_id,
            "task_id": record.global_task_id,
            "execution_id": record.global_execution_id,
            "files": [item.model_dump(mode="json") for item in files],
        }
        if _sha256_json(manifest) != record.context_sha256:
            raise WorkspaceConflictError("Stored workspace context failed integrity verification")
    prompt_context = "\n\n".join(
        f"FILE: {item.relative_path}\n{item.content}" for item in files
    )
    if len(prompt_context.encode("utf-8")) != record.total_bytes:
        raise WorkspaceConflictError("Stored workspace context size failed integrity verification")
    return WorkspaceContextResponse(
        global_context_id=UUID(record.global_context_id),
        global_workspace_id=UUID(record.global_workspace_id),
        global_project_id=UUID(record.global_project_id),
        global_task_id=UUID(record.global_task_id),
        global_execution_id=UUID(record.global_execution_id) if record.global_execution_id else None,
        generated_at=record.generated_at,
        context_sha256=record.context_sha256,
        total_bytes=record.total_bytes,
        files=files,
        warnings=tuple(record.warnings_json),
        limits=dict(record.limits_json),
    )


def _context_summary(record: WorkspaceContextRecord) -> WorkspaceContextSummary:
    response = _context_response(record, verify_hash=True)
    return WorkspaceContextSummary(
        global_context_id=response.global_context_id,
        global_workspace_id=response.global_workspace_id,
        global_project_id=response.global_project_id,
        global_task_id=response.global_task_id,
        global_execution_id=response.global_execution_id,
        generated_at=response.generated_at,
        context_sha256=response.context_sha256,
        total_bytes=response.total_bytes,
        files=tuple(
            WorkspaceContextFileSummary(
                relative_path=item.relative_path,
                sha256=item.sha256,
                size_bytes=item.size_bytes,
                encoding=item.encoding,
                read_at=item.read_at,
            )
            for item in response.files
        ),
        warnings=response.warnings,
    )
