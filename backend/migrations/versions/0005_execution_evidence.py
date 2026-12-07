"""Add scoped authorization, text execution, evidence, and human review."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_execution_evidence"
down_revision: Union[str, None] = "0004_task_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "executions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_execution_id", sa.String(36), nullable=False),
        sa.Column("authorization_id", sa.String(36), nullable=False),
        sa.Column("global_task_id", sa.String(36), nullable=False),
        sa.Column("operation_type", sa.String(16), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("authorized_by_label", sa.String(80), nullable=False),
        sa.Column("authorization_confirmed", sa.Boolean(), nullable=False),
        sa.Column("authorized_input_sha256", sa.String(64), nullable=False),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("authorization_consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.String(36), nullable=False),
        sa.Column("authorized_event_id", sa.String(36), nullable=False),
        sa.Column("started_event_id", sa.String(36), nullable=True),
        sa.Column("succeeded_event_id", sa.String(36), nullable=True),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("result_text", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.CheckConstraint(
            "status IN ('AUTHORIZED','RUNNING','AWAITING_REVIEW','FAILED','REJECTED','ACCEPTED')",
            name="ck_executions_status",
        ),
        sa.CheckConstraint("operation_type = 'TEXT_ONLY'", name="ck_executions_scope"),
        sa.CheckConstraint("provider = 'ollama'", name="ck_executions_provider"),
        sa.CheckConstraint(
            "status NOT IN ('AWAITING_REVIEW','ACCEPTED','REJECTED') OR "
            "(result_text IS NOT NULL AND length(trim(result_text)) > 0 AND finished_at IS NOT NULL)",
            name="ck_executions_result_required",
        ),
        sa.ForeignKeyConstraint(
            ["global_task_id"], ["tasks.global_task_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_execution_id", name="uq_executions_global_id"),
        sa.UniqueConstraint("authorization_id", name="uq_executions_authorization_id"),
    )
    op.create_index(
        "ix_executions_task_created",
        "executions",
        ["global_task_id", "created_at", "global_execution_id"],
    )
    op.create_index("ix_executions_status_created", "executions", ["status", "created_at"])
    op.create_index(
        "uq_executions_one_active_per_task",
        "executions",
        ["global_task_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('AUTHORIZED','RUNNING','AWAITING_REVIEW')"),
    )

    op.create_table(
        "execution_evidence",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_evidence_id", sa.String(36), nullable=False),
        sa.Column("global_execution_id", sa.String(36), nullable=False),
        sa.Column("global_task_id", sa.String(36), nullable=False),
        sa.Column("operation_type", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("execution_status", sa.String(24), nullable=False),
        sa.Column("result_sha256", sa.String(64), nullable=False),
        sa.Column("contract_version", sa.String(32), nullable=False),
        sa.Column("validation_passed", sa.Boolean(), nullable=False),
        sa.Column("validation_checks", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(result_sha256) = 64", name="ck_execution_evidence_sha_length"),
        sa.CheckConstraint("validation_passed IN (0, 1)", name="ck_execution_evidence_validation"),
        sa.ForeignKeyConstraint(
            ["global_execution_id"], ["executions.global_execution_id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["global_task_id"], ["tasks.global_task_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_evidence_id", name="uq_execution_evidence_global_id"),
        sa.UniqueConstraint("global_execution_id", name="uq_execution_evidence_execution"),
    )

    op.create_table(
        "execution_reviews",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_review_id", sa.String(36), nullable=False),
        sa.Column("global_execution_id", sa.String(36), nullable=False),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("reviewer_label", sa.String(80), nullable=False),
        sa.Column("reviewer_identity_authenticated", sa.Boolean(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(2000), nullable=True),
        sa.Column("completion_summary", sa.Text(), nullable=True),
        sa.Column("acceptance_criteria_satisfied", sa.Boolean(), nullable=False),
        sa.CheckConstraint("decision IN ('ACCEPT','REJECT')", name="ck_execution_reviews_decision"),
        sa.ForeignKeyConstraint(
            ["global_execution_id"], ["executions.global_execution_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_review_id", name="uq_execution_reviews_global_id"),
        sa.UniqueConstraint("global_execution_id", name="uq_execution_reviews_execution"),
    )


def downgrade() -> None:
    op.drop_table("execution_reviews")
    op.drop_table("execution_evidence")
    op.drop_index("uq_executions_one_active_per_task", table_name="executions")
    op.drop_index("ix_executions_status_created", table_name="executions")
    op.drop_index("ix_executions_task_created", table_name="executions")
    op.drop_table("executions")
