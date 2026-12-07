"""Project repository contract and SQLAlchemy implementation."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.project_manager.contracts import ProjectFilters
from app.modules.project_manager.models import ProjectRecord


class ProjectRepository(Protocol):
    """Canonical project operations; intentionally exposes no physical delete."""

    def add(self, session: Session, project: ProjectRecord) -> None:
        """Add a new project to the current transaction."""
        ...

    def get(self, session: Session, global_project_id: UUID) -> ProjectRecord | None:
        """Find by stable global identity."""
        ...

    def get_by_slug(self, session: Session, slug: str) -> ProjectRecord | None:
        """Find by canonical slug."""
        ...

    def slug_exists(
        self,
        session: Session,
        slug: str,
        *,
        exclude_global_project_id: UUID | None = None,
    ) -> bool:
        """Check canonical slug uniqueness."""
        ...

    def list(
        self,
        session: Session,
        filters: ProjectFilters,
    ) -> tuple[Sequence[ProjectRecord], int]:
        """Return a stable page and total count."""
        ...


class SqlAlchemyProjectRepository:
    """SQLAlchemy project repository participating in the caller's transaction."""

    def add(self, session: Session, project: ProjectRecord) -> None:
        session.add(project)
        session.flush()

    def get(self, session: Session, global_project_id: UUID) -> ProjectRecord | None:
        return session.scalar(
            select(ProjectRecord).where(ProjectRecord.global_project_id == str(global_project_id))
        )

    def get_by_slug(self, session: Session, slug: str) -> ProjectRecord | None:
        return session.scalar(select(ProjectRecord).where(ProjectRecord.slug == slug))

    def slug_exists(
        self,
        session: Session,
        slug: str,
        *,
        exclude_global_project_id: UUID | None = None,
    ) -> bool:
        statement = select(ProjectRecord.id).where(ProjectRecord.slug == slug)
        if exclude_global_project_id is not None:
            statement = statement.where(
                ProjectRecord.global_project_id != str(exclude_global_project_id)
            )
        return session.scalar(statement.limit(1)) is not None

    def list(
        self,
        session: Session,
        filters: ProjectFilters,
    ) -> tuple[Sequence[ProjectRecord], int]:
        statement = select(ProjectRecord)
        if filters.status is not None:
            statement = statement.where(ProjectRecord.status == filters.status)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        items = session.scalars(
            statement.order_by(
                ProjectRecord.created_at.desc(),
                ProjectRecord.global_project_id.asc(),
            )
            .limit(filters.limit)
            .offset(filters.offset)
        ).all()
        return tuple(items), total
