"""Repository contracts for future domain modules."""

from collections.abc import Sequence
from typing import Protocol, TypeVar

EntityT = TypeVar("EntityT")
IdentifierT = TypeVar("IdentifierT")


class Repository(Protocol[EntityT, IdentifierT]):
    """Domain-facing repository contract without exposing Session or Engine."""

    def get(self, identifier: IdentifierT) -> EntityT | None:
        """Return an entity by identifier, if present."""
        ...

    def list(self) -> Sequence[EntityT]:
        """Return entities in a stable, implementation-defined order."""
        ...

    def add(self, entity: EntityT) -> EntityT:
        """Add an entity to the current unit of work."""
        ...

    def delete(self, entity: EntityT) -> None:
        """Mark an entity for deletion in the current unit of work."""
        ...


__all__ = ["Repository"]
