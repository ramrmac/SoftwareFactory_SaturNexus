"""Add explicitly registered workspaces and bounded read evidence."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_workspace_context"
down_revision: Union[str, None] = "0005_execution_evidence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_workspace_id", sa.String(length=36), nullable=False),
        sa.Column("global_project_id", sa.String(length=36), nullable=False),
        sa.Column("declared_path", sa.String(length=1024), nullable=False),
        sa.Column("validated_path", sa.String(length=1024), nullable=True),
        sa.Column("validation_status", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("additional_excluded_names", sa.JSON(), nullable=False),
        sa.Column("max_depth", sa.Integer(), nullable=False),
        sa.Column("max_inventory_files", sa.Integer(), nullable=False),
        sa.Column("max_file_bytes", sa.Integer(), nullable=False),
        sa.Column("max_context_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "validation_status IN ('UNVALIDATED', 'VALID', 'INVALID')",
            name="ck_workspaces_validation_status",
        ),
        sa.CheckConstraint("enabled IN (0, 1)", name="ck_workspaces_enabled"),
        sa.CheckConstraint("max_depth BETWEEN 1 AND 8", name="ck_workspaces_max_depth"),
        sa.CheckConstraint(
            "max_inventory_files BETWEEN 1 AND 500",
            name="ck_workspaces_max_inventory_files",
        ),
        sa.CheckConstraint(
            "max_file_bytes BETWEEN 1 AND 262144",
            name="ck_workspaces_max_file_bytes",
        ),
        sa.CheckConstraint(
            "max_context_bytes BETWEEN 1 AND 16384",
            name="ck_workspaces_max_context_bytes",
        ),
        sa.ForeignKeyConstraint(
            ["global_project_id"],
            ["projects.global_project_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_workspace_id", name="uq_workspaces_global_workspace_id"),
    )
    op.create_index(
        "ix_workspaces_project_enabled",
        "workspaces",
        ["global_project_id", "enabled", "created_at"],
    )
    op.create_table(
        "workspace_contexts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_context_id", sa.String(length=36), nullable=False),
        sa.Column("global_workspace_id", sa.String(length=36), nullable=False),
        sa.Column("global_project_id", sa.String(length=36), nullable=False),
        sa.Column("global_task_id", sa.String(length=36), nullable=False),
        sa.Column("global_execution_id", sa.String(length=36), nullable=True),
        sa.Column("context_sha256", sa.String(length=64), nullable=False),
        sa.Column("total_bytes", sa.Integer(), nullable=False),
        sa.Column("files_json", sa.JSON(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("limits_json", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "total_bytes BETWEEN 0 AND 16384",
            name="ck_workspace_contexts_total_bytes",
        ),
        sa.ForeignKeyConstraint(
            ["global_workspace_id"],
            ["workspaces.global_workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_project_id"],
            ["projects.global_project_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_task_id"],
            ["tasks.global_task_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_execution_id"],
            ["executions.global_execution_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_context_id", name="uq_workspace_contexts_global_context_id"),
    )
    op.create_index(
        "ix_workspace_contexts_task_generated",
        "workspace_contexts",
        ["global_task_id", "generated_at", "global_context_id"],
    )
    op.create_index(
        "ix_workspace_contexts_execution",
        "workspace_contexts",
        ["global_execution_id", "generated_at"],
    )
    with op.batch_alter_table("execution_evidence") as batch_op:
        batch_op.add_column(sa.Column("workspace_context_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("workspace_context_sha256", sa.String(length=64), nullable=True))
        batch_op.create_check_constraint(
            "ck_execution_evidence_workspace_context_pair",
            "(workspace_context_id IS NULL AND workspace_context_sha256 IS NULL) OR "
            "(workspace_context_id IS NOT NULL AND workspace_context_sha256 IS NOT NULL "
            "AND length(workspace_context_sha256) = 64)",
        )
        batch_op.create_foreign_key(
            "fk_execution_evidence_workspace_context_id_workspace_contexts",
            "workspace_contexts",
            ["workspace_context_id"],
            ["global_context_id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    with op.batch_alter_table("execution_evidence") as batch_op:
        batch_op.drop_constraint(
            "fk_execution_evidence_workspace_context_id_workspace_contexts",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "ck_execution_evidence_workspace_context_pair",
            type_="check",
        )
        batch_op.drop_column("workspace_context_sha256")
        batch_op.drop_column("workspace_context_id")
    op.drop_index("ix_workspace_contexts_execution", table_name="workspace_contexts")
    op.drop_index("ix_workspace_contexts_task_generated", table_name="workspace_contexts")
    op.drop_table("workspace_contexts")
    op.drop_index("ix_workspaces_project_enabled", table_name="workspaces")
    op.drop_table("workspaces")
