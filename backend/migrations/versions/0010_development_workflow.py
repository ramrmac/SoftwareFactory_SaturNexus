"""Add development_workflows table for Foundation 1K."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010_development_workflow"
down_revision: Union[str, None] = "0009_workspace_change_manager"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "development_workflows",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_workflow_id", sa.String(length=36), nullable=False),
        sa.Column("global_project_id", sa.String(length=36), nullable=False),
        sa.Column("global_task_id", sa.String(length=36), nullable=False),
        sa.Column("global_workspace_id", sa.String(length=36), nullable=False),
        sa.Column("global_agent_id", sa.String(length=36), nullable=True),
        sa.Column("global_agent_proposal_id", sa.String(length=36), nullable=True),
        sa.Column("global_context_id", sa.String(length=36), nullable=True),
        sa.Column("global_execution_id", sa.String(length=36), nullable=True),
        sa.Column("global_change_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("operator_label", sa.String(length=80), nullable=False),
        sa.Column("context_sha256", sa.String(length=64), nullable=True),
        sa.Column("result_sha256", sa.String(length=64), nullable=True),
        sa.Column("structured_summary", sa.Text(), nullable=True),
        sa.Column("unresolved_limitations_json", sa.JSON(), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING','AGENT_SELECTED','CONTEXT_READY','RUNNING',"
            "'PROPOSAL_CREATED','AWAITING_REVIEW','APPROVED','REJECTED',"
            "'APPLYING','APPLIED','FAILED','CANCELLED')",
            name="ck_development_workflows_status",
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
            ["global_workspace_id"],
            ["workspaces.global_workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_agent_id"],
            ["agents.global_agent_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_agent_proposal_id"],
            ["agent_proposals.global_proposal_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_context_id"],
            ["workspace_contexts.global_context_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_execution_id"],
            ["executions.global_execution_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_change_id"],
            ["workspace_change_proposals.global_change_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_workflow_id", name="uq_development_workflows_global_id"),
    )
    op.create_index(
        "ix_development_workflows_project_created",
        "development_workflows",
        ["global_project_id", "created_at"],
    )
    op.create_index(
        "ix_development_workflows_task_created",
        "development_workflows",
        ["global_task_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_development_workflows_task_created", table_name="development_workflows")
    op.drop_index("ix_development_workflows_project_created", table_name="development_workflows")
    op.drop_table("development_workflows")
