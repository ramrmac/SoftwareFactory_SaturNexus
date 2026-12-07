"""Add factory installation identity and immutable event log."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_factory_identity_events"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "factory_identity",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("factory_id", sa.String(length=36), nullable=False),
        sa.Column("singleton_key", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("system_version", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("factory_id", name="uq_factory_identity_factory_id"),
        sa.UniqueConstraint("singleton_key", name="uq_factory_identity_singleton"),
    )

    op.create_table(
        "event_records",
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_module", sa.String(length=64), nullable=False),
        sa.Column("correlation_id", sa.String(length=36), nullable=False),
        sa.Column("causation_id", sa.String(length=36), nullable=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
    )

    op.create_index(
        "ix_event_chronology",
        "event_records",
        ["occurred_at", "recorded_at", "event_id"],
    )
    op.create_index(
        "ix_event_type_chronology",
        "event_records",
        ["event_type", "occurred_at", "recorded_at", "event_id"],
    )
    op.create_index(
        "ix_event_source_chronology",
        "event_records",
        ["source_module", "occurred_at", "recorded_at", "event_id"],
    )
    op.create_index(
        "ix_event_correlation_chronology",
        "event_records",
        ["correlation_id", "occurred_at", "recorded_at", "event_id"],
    )

    op.execute(
        """
        CREATE TRIGGER event_records_immutable_update
        BEFORE UPDATE ON event_records
        BEGIN
            SELECT RAISE(ABORT, 'event records are immutable');
        END;
        """
    )
    op.execute(
        """
        CREATE TRIGGER event_records_immutable_delete
        BEFORE DELETE ON event_records
        BEGIN
            SELECT RAISE(ABORT, 'event records are immutable');
        END;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS event_records_immutable_delete")
    op.execute("DROP TRIGGER IF EXISTS event_records_immutable_update")
    op.drop_table("event_records")
    op.drop_table("factory_identity")
