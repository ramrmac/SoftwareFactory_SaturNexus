"""Persist single-use proposals and bind executions to their selected agent."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_agent_execution_proposals"
down_revision: Union[str, None] = "0007_agent_registry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Configuration JSON was not consumed by the adapter and could contain arbitrary values.
    # Scrub legacy payloads as the closed contracts remove these persistence surfaces.
    op.execute(sa.text("UPDATE agents SET config_json = '{}'"))
    op.execute(sa.text("UPDATE agent_profiles SET configuration_json = '{}'"))
    op.create_table(
        "agent_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_proposal_id", sa.String(length=36), nullable=False),
        sa.Column("global_task_id", sa.String(length=36), nullable=False),
        sa.Column("global_agent_id", sa.String(length=36), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column("required_capability", sa.String(length=64), nullable=False),
        sa.Column("task_description_sha256", sa.String(length=64), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("task_type = 'TEXT_ONLY'", name="ck_agent_proposals_task_type"),
        sa.CheckConstraint("required_capability = 'TEXT_ONLY'", name="ck_agent_proposals_capability"),
        sa.ForeignKeyConstraint(["global_task_id"], ["tasks.global_task_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["global_agent_id"], ["agents.global_agent_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_proposal_id", name="uq_agent_proposals_global_id"),
    )
    op.create_index("ix_agent_proposals_task_expiry", "agent_proposals", ["global_task_id", "expires_at"])
    op.add_column("executions", sa.Column("global_agent_id", sa.String(length=36), nullable=True))
    op.add_column("executions", sa.Column("global_proposal_id", sa.String(length=36), nullable=True))
    op.add_column("executions", sa.Column("agent_profile_version", sa.Integer(), nullable=True))
    with op.batch_alter_table("executions") as batch_op:
        batch_op.create_foreign_key(
            "fk_executions_agent_id", "agents",
            ["global_agent_id"], ["global_agent_id"], ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_executions_proposal_id", "agent_proposals",
            ["global_proposal_id"], ["global_proposal_id"], ondelete="RESTRICT",
        )


def downgrade() -> None:
    with op.batch_alter_table("executions") as batch_op:
        batch_op.drop_constraint("fk_executions_proposal_id", type_="foreignkey")
        batch_op.drop_constraint("fk_executions_agent_id", type_="foreignkey")
        batch_op.drop_column("global_proposal_id")
        batch_op.drop_column("agent_profile_version")
        batch_op.drop_column("global_agent_id")
    op.drop_index("ix_agent_proposals_task_expiry", table_name="agent_proposals")
    op.drop_table("agent_proposals")
