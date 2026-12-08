"""SQLAlchemy repository for Agent Registry, Profiles, and Capabilities."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.modules.agent_manager.contracts import AgentStatus
from app.modules.agent_manager.models import (
    AgentCapabilityRecord,
    AgentProfileRecord,
    AgentRecord,
)


class AgentRepository:
    """Encapsulates persistence queries for agents, profiles, and capabilities."""

    def add_agent(self, session: Session, record: AgentRecord) -> None:
        session.add(record)

    def add_profile(self, session: Session, record: AgentProfileRecord) -> None:
        session.add(record)

    def add_capability(self, session: Session, record: AgentCapabilityRecord) -> None:
        session.add(record)

    def get_by_id(self, session: Session, agent_id: UUID) -> AgentRecord | None:
        statement = (
            select(AgentRecord)
            .options(
                selectinload(AgentRecord.profile),
                selectinload(AgentRecord.capabilities),
            )
            .where(AgentRecord.global_agent_id == str(agent_id))
        )
        return session.scalar(statement)

    def get_by_slug(self, session: Session, slug: str) -> AgentRecord | None:
        statement = (
            select(AgentRecord)
            .options(
                selectinload(AgentRecord.profile),
                selectinload(AgentRecord.capabilities),
            )
            .where(AgentRecord.slug == slug)
        )
        return session.scalar(statement)

    def list_agents(
        self,
        session: Session,
        *,
        status: AgentStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AgentRecord], int]:
        filters = []
        if status is not None:
            filters.append(AgentRecord.status == status.value)

        total_stmt = select(func.count()).select_from(AgentRecord).where(*filters)
        total = int(session.scalar(total_stmt) or 0)

        statement = (
            select(AgentRecord)
            .options(
                selectinload(AgentRecord.profile),
                selectinload(AgentRecord.capabilities),
            )
            .where(*filters)
            .order_by(AgentRecord.slug.asc(), AgentRecord.global_agent_id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(session.scalars(statement))
        return rows, total

    def list_all_ordered(self, session: Session) -> list[AgentRecord]:
        statement = (
            select(AgentRecord)
            .options(
                selectinload(AgentRecord.profile),
                selectinload(AgentRecord.capabilities),
            )
            .order_by(AgentRecord.slug.asc(), AgentRecord.global_agent_id.asc())
        )
        return list(session.scalars(statement))

    def get_profile(self, session: Session, agent_id: UUID) -> AgentProfileRecord | None:
        statement = select(AgentProfileRecord).where(
            AgentProfileRecord.global_agent_id == str(agent_id)
        )
        return session.scalar(statement)

    def list_capabilities(self, session: Session, agent_id: UUID) -> list[AgentCapabilityRecord]:
        statement = (
            select(AgentCapabilityRecord)
            .where(AgentCapabilityRecord.global_agent_id == str(agent_id))
            .order_by(AgentCapabilityRecord.capability_code.asc())
        )
        return list(session.scalars(statement))
