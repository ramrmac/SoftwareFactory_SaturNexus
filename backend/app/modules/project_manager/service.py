"""Project lifecycle services, independent of the HTTP/API layer."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.infrastructure.persistence.database import Database
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService
from app.modules.project_manager.contracts import (
    ProjectCreate,
    ProjectFilters,
    ProjectPage,
    ProjectResponse,
    ProjectStatus,
    ProjectUpdate,
    normalize_slug,
)
from app.modules.project_manager.exceptions import (
    ProjectArchivedError,
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectValidationError,
)
from app.modules.project_manager.models import ProjectRecord
from app.modules.project_manager.repository import ProjectRepository, SqlAlchemyProjectRepository


class ProjectManager:
    """Canonical service for project registration, metadata, and lifecycle."""

    def __init__(
        self,
        repository: ProjectRepository | None = None,
        event_service: EventService | None = None,
    ) -> None:
        self._repository = repository or SqlAlchemyProjectRepository()
        self._event_service = event_service or EventService()

    def create_project(
        self,
        database: Database,
        project: ProjectCreate,
        *,
        correlation_id: UUID | None = None,
    ) -> ProjectResponse:
        try:
            slug = project.slug or normalize_slug(project.name)
        except ValueError as exc:
            raise ProjectValidationError(str(exc)) from exc

        try:
            with database.session() as session:
                if self._repository.slug_exists(session, slug):
                    raise ProjectConflictError("A project with this slug already exists")
                now = datetime.now(UTC)
                record = ProjectRecord(
                    global_project_id=str(uuid4()),
                    name=project.name,
                    slug=slug,
                    description=project.description,
                    root_path=project.root_path,
                    status=ProjectStatus.ACTIVE,
                    created_at=now,
                    updated_at=now,
                    archived_at=None,
                )
                self._repository.add(session, record)
                self._emit(
                    session,
                    "project.created",
                    record,
                    {"global_project_id": record.global_project_id, "slug": record.slug},
                    correlation_id=correlation_id,
                )
                return ProjectResponse.model_validate(record)
        except IntegrityError as exc:
            with database.session() as session:
                if self._repository.get_by_slug(session, slug) is not None:
                    raise ProjectConflictError("A project with this slug already exists") from exc
            raise

    def get_project(self, database: Database, global_project_id: UUID) -> ProjectResponse:
        with database.session() as session:
            record = self._repository.get(session, global_project_id)
            if record is None:
                raise ProjectNotFoundError("Project was not found")
            return ProjectResponse.model_validate(record)

    def list_projects(self, database: Database, filters: ProjectFilters) -> ProjectPage:
        with database.session() as session:
            records, total = self._repository.list(session, filters)
            return ProjectPage(
                items=tuple(ProjectResponse.model_validate(record) for record in records),
                total=total,
                limit=filters.limit,
                offset=filters.offset,
            )

    def update_project(
        self,
        database: Database,
        global_project_id: UUID,
        updates: ProjectUpdate,
        *,
        correlation_id: UUID | None = None,
    ) -> ProjectResponse:
        try:
            with database.session() as session:
                record = self._get_required(session, global_project_id)
                if record.status is ProjectStatus.ARCHIVED:
                    raise ProjectArchivedError("Archived projects cannot be updated")

                changes = updates.model_dump(exclude_unset=True)
                changed_fields = [key for key, value in changes.items() if getattr(record, key) != value]
                if not changed_fields:
                    return ProjectResponse.model_validate(record)

                if "slug" in changes and self._repository.slug_exists(
                    session,
                    changes["slug"],
                    exclude_global_project_id=global_project_id,
                ):
                    raise ProjectConflictError("A project with this slug already exists")
                for key in changed_fields:
                    setattr(record, key, changes[key])
                record.updated_at = datetime.now(UTC)
                session.flush()
                self._emit(
                    session,
                    "project.updated",
                    record,
                    {
                        "global_project_id": record.global_project_id,
                        "changed_fields": sorted(changed_fields),
                    },
                    correlation_id=correlation_id,
                )
                return ProjectResponse.model_validate(record)
        except IntegrityError as exc:
            with database.session() as session:
                if updates.slug is not None and self._repository.slug_exists(
                    session,
                    updates.slug,
                    exclude_global_project_id=global_project_id,
                ):
                    raise ProjectConflictError("A project with this slug already exists") from exc
            raise

    def archive_project(
        self,
        database: Database,
        global_project_id: UUID,
        *,
        correlation_id: UUID | None = None,
    ) -> ProjectResponse:
        with database.session() as session:
            record = self._get_required(session, global_project_id)
            if record.status is ProjectStatus.ARCHIVED:
                raise ProjectConflictError("Project is already archived")
            now = datetime.now(UTC)
            record.status = ProjectStatus.ARCHIVED
            record.archived_at = now
            record.updated_at = now
            session.flush()
            self._emit(
                session,
                "project.archived",
                record,
                {"global_project_id": record.global_project_id, "slug": record.slug},
                correlation_id=correlation_id,
            )
            return ProjectResponse.model_validate(record)

    def restore_project(
        self,
        database: Database,
        global_project_id: UUID,
        *,
        correlation_id: UUID | None = None,
    ) -> ProjectResponse:
        with database.session() as session:
            record = self._get_required(session, global_project_id)
            if record.status is ProjectStatus.ACTIVE:
                raise ProjectConflictError("Project is already active")
            record.status = ProjectStatus.ACTIVE
            record.archived_at = None
            record.updated_at = datetime.now(UTC)
            session.flush()
            self._emit(
                session,
                "project.restored",
                record,
                {"global_project_id": record.global_project_id, "slug": record.slug},
                correlation_id=correlation_id,
            )
            return ProjectResponse.model_validate(record)

    def _get_required(self, session: Session, global_project_id: UUID) -> ProjectRecord:
        record = self._repository.get(session, global_project_id)
        if record is None:
            raise ProjectNotFoundError("Project was not found")
        return record

    def _emit(
        self,
        session: Session,
        event_type: str,
        project: ProjectRecord,
        payload: dict[str, object],
        *,
        correlation_id: UUID | None,
    ) -> None:
        self._event_service.record(
            session,
            EventCreate(
                event_type=event_type,
                source_module="project_manager",
                correlation_id=correlation_id or uuid4(),
                payload=payload,
            ),
        )
