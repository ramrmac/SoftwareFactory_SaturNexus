"""SQLAlchemy project registry model."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Enum, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime
from app.modules.project_manager.contracts import ProjectStatus


def _project_status_values(enum_type: type[ProjectStatus]) -> list[str]:
    return [status.value for status in enum_type]


class ProjectRecord(Base):
    """Canonical project row; integer key is internal and never leaves the module."""

    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("global_project_id", name="uq_projects_global_project_id"),
        UniqueConstraint("slug", name="uq_projects_slug"),
        CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name="ck_projects_status"),
        Index("ix_projects_created_chronology", "created_at", "global_project_id"),
        Index("ix_projects_status_created", "status", "created_at", "global_project_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    root_path: Mapped[str | None] = mapped_column(String(1_024), nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(
            ProjectStatus,
            native_enum=False,
            create_constraint=False,
            validate_strings=True,
            values_callable=_project_status_values,
            length=16,
        ),
        nullable=False,
        default=ProjectStatus.ACTIVE,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
