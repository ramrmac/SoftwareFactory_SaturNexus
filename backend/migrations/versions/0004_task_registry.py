"""Add project-scoped task registry and completion declarations."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_task_registry"
down_revision: Union[str, None] = "0003_project_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_task_id", sa.String(length=36), nullable=False),
        sa.Column("global_project_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("priority", sa.String(length=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acceptance_criteria", sa.JSON(), nullable=False),
        sa.Column("completion_summary", sa.Text(), nullable=True),
        sa.Column("completion_declaration", sa.JSON(), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'READY', 'IN_PROGRESS', 'BLOCKED', 'COMPLETED', 'CANCELLED')",
            name="ck_tasks_status",
        ),
        sa.CheckConstraint("priority IN ('P0', 'P1', 'P2', 'P3')", name="ck_tasks_priority"),
        sa.CheckConstraint(
            "status != 'COMPLETED' OR "
            "(completed_at IS NOT NULL AND length(trim(completion_summary)) > 0 "
            "AND completion_declaration IS NOT NULL)",
            name="ck_tasks_completion_requirements",
        ),
        sa.CheckConstraint(
            "status != 'CANCELLED' OR cancelled_at IS NOT NULL",
            name="ck_tasks_cancelled_timestamp",
        ),
        sa.ForeignKeyConstraint(
            ["global_project_id"],
            ["projects.global_project_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_task_id", name="uq_tasks_global_task_id"),
    )
    op.create_index(
        "ix_tasks_project_created",
        "tasks",
        ["global_project_id", "created_at", "global_task_id"],
    )
    op.create_index(
        "ix_tasks_project_status_priority_created",
        "tasks",
        ["global_project_id", "status", "priority", "created_at", "global_task_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_project_status_priority_created", table_name="tasks")
    op.drop_index("ix_tasks_project_created", table_name="tasks")
    op.drop_table("tasks")
