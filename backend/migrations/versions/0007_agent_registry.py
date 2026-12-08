"""Add agent registry, profiles, and capabilities tables."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_agent_registry"
down_revision: Union[str, None] = "0006_workspace_context"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_agent_id", sa.String(length=36), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("agent_type", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('ENABLED', 'DISABLED')", name="ck_agents_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_agent_id", name="uq_agents_global_agent_id"),
        sa.UniqueConstraint("slug", name="uq_agents_slug"),
    )
    op.create_index("ix_agents_status_slug", "agents", ["status", "slug"])
    op.create_index("ix_agents_provider_status", "agents", ["provider", "status"])

    op.create_table(
        "agent_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_agent_id", sa.String(length=36), nullable=False),
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("adapter_id", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("execution_mode", sa.String(length=32), nullable=False),
        sa.Column("configuration_version", sa.Integer(), nullable=False),
        sa.Column("configuration_json", sa.JSON(), nullable=False),
        sa.Column("is_valid", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("configuration_version >= 1", name="ck_agent_profiles_version"),
        sa.CheckConstraint("is_valid IN (0, 1)", name="ck_agent_profiles_is_valid"),
        sa.ForeignKeyConstraint(
            ["global_agent_id"],
            ["agents.global_agent_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("global_agent_id", name="uq_agent_profiles_global_agent_id"),
    )
    op.create_index(
        "ix_agent_profiles_provider_adapter",
        "agent_profiles",
        ["provider_id", "adapter_id"],
    )

    op.create_table(
        "agent_capabilities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("global_agent_id", sa.String(length=36), nullable=False),
        sa.Column("capability_code", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("available IN (0, 1)", name="ck_agent_capabilities_available"),
        sa.ForeignKeyConstraint(
            ["global_agent_id"],
            ["agents.global_agent_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "global_agent_id",
            "capability_code",
            name="uq_agent_capabilities_agent_code",
        ),
    )
    op.create_index(
        "ix_agent_capabilities_code_available",
        "agent_capabilities",
        ["capability_code", "available"],
    )


def downgrade() -> None:
    op.drop_index("ix_agent_capabilities_code_available", table_name="agent_capabilities")
    op.drop_table("agent_capabilities")
    op.drop_index("ix_agent_profiles_provider_adapter", table_name="agent_profiles")
    op.drop_table("agent_profiles")
    op.drop_index("ix_agents_provider_status", table_name="agents")
    op.drop_index("ix_agents_status_slug", table_name="agents")
    op.drop_table("agents")
