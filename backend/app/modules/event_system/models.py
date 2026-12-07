"""SQLAlchemy event log model; database triggers enforce immutability."""

from datetime import datetime
from typing import Any

from sqlalchemy import Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime


class EventRecord(Base):
    """Persisted event envelope; UPDATE and DELETE are rejected by SQLite triggers."""

    __tablename__ = "event_records"
    __table_args__ = (
        Index("ix_event_chronology", "occurred_at", "recorded_at", "event_id"),
        Index("ix_event_type_chronology", "event_type", "occurred_at", "recorded_at", "event_id"),
        Index("ix_event_source_chronology", "source_module", "occurred_at", "recorded_at", "event_id"),
        Index("ix_event_correlation_chronology", "correlation_id", "occurred_at", "recorded_at", "event_id"),
    )

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    source_module: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    causation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
