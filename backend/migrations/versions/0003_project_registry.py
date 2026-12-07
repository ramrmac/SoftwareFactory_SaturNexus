"""Add canonical project registry and lifecycle metadata."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_project_registry"
down_revision: Union[str, None] = "0002_factory_identity_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_project_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("root_path", sa.String(length=1024), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name="ck_projects_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_project_id", name="uq_projects_global_project_id"),
        sa.UniqueConstraint("slug", name="uq_projects_slug"),
    )
    op.create_index(
        "ix_projects_created_chronology",
        "projects",
        ["created_at", "global_project_id"],
    )
    op.create_index(
        "ix_projects_status_created",
        "projects",
        ["status", "created_at", "global_project_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_projects_status_created", table_name="projects")
    op.drop_index("ix_projects_created_chronology", table_name="projects")
    op.drop_table("projects")
