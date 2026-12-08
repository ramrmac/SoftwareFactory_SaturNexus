"""SQLAlchemy persistence models for Agent Registry, Profiles, and Capabilities."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    DateTime,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.persistence.base import Base
from app.infrastructure.persistence.types import UTCDateTime
from app.modules.agent_manager.contracts import AgentStatus


class AgentRecord(Base):
    """Persistent identity and administrative state of a registered agent."""

    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("global_agent_id", name="uq_agents_global_agent_id"),
        UniqueConstraint("slug", name="uq_agents_slug"),
        CheckConstraint("status IN ('ENABLED', 'DISABLED')", name="ck_agents_status"),
        Index("ix_agents_status_slug", "status", "slug"),
        Index("ix_agents_provider_status", "provider", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_agent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    agent_type: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=AgentStatus.DISABLED.value,
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    profile: Mapped["AgentProfileRecord | None"] = relationship(
        back_populates="agent",
        uselist=False,
    )
    capabilities: Mapped[list["AgentCapabilityRecord"]] = relationship(
        back_populates="agent",
        order_by="AgentCapabilityRecord.capability_code",
    )


class AgentProfileRecord(Base):
    """Validated non-sensitive runtime profile for one registered agent."""

    __tablename__ = "agent_profiles"
    __table_args__ = (
        UniqueConstraint("global_agent_id", name="uq_agent_profiles_global_agent_id"),
        CheckConstraint("configuration_version >= 1", name="ck_agent_profiles_version"),
        CheckConstraint("is_valid IN (0, 1)", name="ck_agent_profiles_is_valid"),
        Index("ix_agent_profiles_provider_adapter", "provider_id", "adapter_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_agent_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("agents.global_agent_id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider_id: Mapped[str] = mapped_column(String(32), nullable=False)
    adapter_id: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    configuration_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    configuration_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    agent: Mapped[AgentRecord] = relationship(back_populates="profile")


class AgentCapabilityRecord(Base):
    """Explicitly declared capability row bound to a registered agent."""

    __tablename__ = "agent_capabilities"
    __table_args__ = (
        UniqueConstraint(
            "global_agent_id",
            "capability_code",
            name="uq_agent_capabilities_agent_code",
        ),
        CheckConstraint("available IN (0, 1)", name="ck_agent_capabilities_available"),
        Index("ix_agent_capabilities_code_available", "capability_code", "available"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_agent_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("agents.global_agent_id", ondelete="RESTRICT"),
        nullable=False,
    )
    capability_code: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    agent: Mapped[AgentRecord] = relationship(back_populates="capabilities")


class AgentProposalRecord(Base):
    """Short-lived, single-use binding between a task and a selected agent."""

    __tablename__ = "agent_proposals"
    __table_args__ = (
        UniqueConstraint("global_proposal_id", name="uq_agent_proposals_global_id"),
        CheckConstraint("task_type = 'TEXT_ONLY'", name="ck_agent_proposals_task_type"),
        CheckConstraint("required_capability = 'TEXT_ONLY'", name="ck_agent_proposals_capability"),
        Index("ix_agent_proposals_task_expiry", "global_task_id", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    global_proposal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    global_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tasks.global_task_id", ondelete="RESTRICT"), nullable=False
    )
    global_agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.global_agent_id", ondelete="RESTRICT"), nullable=False
    )
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    required_capability: Mapped[str] = mapped_column(String(64), nullable=False)
    task_description_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
