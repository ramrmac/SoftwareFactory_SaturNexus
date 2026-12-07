"""Identity repository contract and SQLAlchemy implementation."""

from collections.abc import Sequence
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.factory_identity.models import FactoryIdentityRecord


class FactoryIdentityRepository(Protocol):
    """Identity operations; the service controls the surrounding transaction."""

    def list_all(self, session: Session) -> Sequence[FactoryIdentityRecord]:
        """Return all identity rows so singleton corruption can be detected."""
        ...

    def add(self, session: Session, identity: FactoryIdentityRecord) -> None:
        """Add a newly initialized installation identity."""
        ...


class SqlAlchemyFactoryIdentityRepository:
    """SQLAlchemy-backed factory identity repository."""

    def list_all(self, session: Session) -> Sequence[FactoryIdentityRecord]:
        return tuple(session.scalars(select(FactoryIdentityRecord).order_by(FactoryIdentityRecord.id)))

    def add(self, session: Session, identity: FactoryIdentityRecord) -> None:
        session.add(identity)
