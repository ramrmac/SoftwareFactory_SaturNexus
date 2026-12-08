"""Associate every task with an explicitly registered workspace."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0011_task_workspace_association"
down_revision: Union[str, None] = "0010_development_workflow"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing databases may contain tasks created before the association existed.
    # Application creation is mandatory; legacy rows remain nullable until an
    # operator assigns them explicitly rather than guessing a workspace.
    with op.batch_alter_table("tasks", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("global_workspace_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_tasks_workspace",
            "workspaces",
            ["global_workspace_id"],
            ["global_workspace_id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    with op.batch_alter_table("tasks", recreate="always") as batch_op:
        batch_op.drop_constraint("fk_tasks_workspace", type_="foreignkey")
        batch_op.drop_column("global_workspace_id")
