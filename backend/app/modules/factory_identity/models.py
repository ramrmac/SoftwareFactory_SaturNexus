"""SQLAlchemy model for the single factory installation identity."""

from datetime import datetime

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime


class FactoryIdentityRecord(Base):
    """Database representation; singleton enforcement is backed by a unique key."""

    __tablename__ = "factory_identity"
    __table_args__ = (
        UniqueConstraint("factory_id", name="uq_factory_identity_factory_id"),
        UniqueConstraint("singleton_key", name="uq_factory_identity_singleton"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    factory_id: Mapped[str] = mapped_column(String(36), nullable=False)
    singleton_key: Mapped[str] = mapped_column(String(32), nullable=False, default="installation")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    system_version: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
