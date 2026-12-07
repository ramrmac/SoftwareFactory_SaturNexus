"""Shared SQLAlchemy declarative metadata for future modules."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for persistence models; no business models exist in this phase."""

