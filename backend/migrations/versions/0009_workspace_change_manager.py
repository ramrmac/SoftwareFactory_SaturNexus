"""Add workspace change proposals, operations, and human review tables."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_workspace_change_manager"
down_revision: Union[str, None] = "0008_agent_execution_proposals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspace_change_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_change_id", sa.String(length=36), nullable=False),
        sa.Column("global_project_id", sa.String(length=36), nullable=False),
        sa.Column("global_workspace_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("proposal_sha256", sa.String(length=64), nullable=False),
        sa.Column("total_files", sa.Integer(), nullable=False),
        sa.Column("total_proposed_bytes", sa.Integer(), nullable=False),
        sa.Column("evidence_dir", sa.String(length=512), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("recovery_status", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING_REVIEW','APPROVED','REJECTED','APPLYING','APPLIED','FAILED','STALE')",
            name="ck_workspace_change_proposals_status",
        ),
        sa.CheckConstraint("total_files BETWEEN 1 AND 20", name="ck_workspace_change_proposals_files"),
        sa.CheckConstraint(
            "total_proposed_bytes BETWEEN 0 AND 1048576",
            name="ck_workspace_change_proposals_bytes",
        ),
        sa.CheckConstraint(
            "length(proposal_sha256) = 64",
            name="ck_workspace_change_proposals_sha_len",
        ),
        sa.ForeignKeyConstraint(
            ["global_project_id"],
            ["projects.global_project_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["global_workspace_id"],
            ["workspaces.global_workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_change_id", name="uq_workspace_change_proposals_global_id"),
    )
    op.create_index(
        "ix_workspace_change_proposals_workspace_created",
        "workspace_change_proposals",
        ["global_workspace_id", "created_at"],
    )
    op.create_index(
        "ix_workspace_change_proposals_project_created",
        "workspace_change_proposals",
        ["global_project_id", "created_at"],
    )

    op.create_table(
        "workspace_change_operations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_change_id", sa.String(length=36), nullable=False),
        sa.Column("operation_order", sa.Integer(), nullable=False),
        sa.Column("operation_type", sa.String(length=16), nullable=False),
        sa.Column("relative_path", sa.String(length=1024), nullable=False),
        sa.Column("original_sha256", sa.String(length=64), nullable=True),
        sa.Column("proposed_sha256", sa.String(length=64), nullable=False),
        sa.Column("applied_sha256", sa.String(length=64), nullable=True),
        sa.Column("original_size_bytes", sa.Integer(), nullable=True),
        sa.Column("proposed_size_bytes", sa.Integer(), nullable=False),
        sa.Column("diff_artifact_path", sa.String(length=512), nullable=False),
        sa.Column("original_artifact_path", sa.String(length=512), nullable=True),
        sa.Column("proposed_artifact_path", sa.String(length=512), nullable=False),
        sa.CheckConstraint(
            "operation_type IN ('CREATE', 'UPDATE')",
            name="ck_workspace_change_operations_type",
        ),
        sa.CheckConstraint(
            "proposed_size_bytes BETWEEN 0 AND 262144",
            name="ck_workspace_change_operations_size",
        ),
        sa.CheckConstraint(
            "length(proposed_sha256) = 64",
            name="ck_workspace_change_operations_proposed_sha",
        ),
        sa.ForeignKeyConstraint(
            ["global_change_id"],
            ["workspace_change_proposals.global_change_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "global_change_id",
            "relative_path",
            name="uq_workspace_change_operations_path",
        ),
    )
    op.create_index(
        "ix_workspace_change_operations_change_order",
        "workspace_change_operations",
        ["global_change_id", "operation_order"],
    )

    op.create_table(
        "workspace_change_reviews",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_change_id", sa.String(length=36), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("reviewer_label", sa.String(length=80), nullable=False),
        sa.Column("reviewed_proposal_sha256", sa.String(length=64), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('APPROVE', 'REJECT')",
            name="ck_workspace_change_reviews_decision",
        ),
        sa.CheckConstraint(
            "length(reviewed_proposal_sha256) = 64",
            name="ck_workspace_change_reviews_sha",
        ),
        sa.ForeignKeyConstraint(
            ["global_change_id"],
            ["workspace_change_proposals.global_change_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_change_id", name="uq_workspace_change_reviews_change_id"),
    )


def downgrade() -> None:
    op.drop_table("workspace_change_reviews")
    op.drop_index(
        "ix_workspace_change_operations_change_order",
        table_name="workspace_change_operations",
    )
    op.drop_table("workspace_change_operations")
    op.drop_index(
        "ix_workspace_change_proposals_project_created",
        table_name="workspace_change_proposals",
    )
    op.drop_index(
        "ix_workspace_change_proposals_workspace_created",
        table_name="workspace_change_proposals",
    )
    op.drop_table("workspace_change_proposals")
