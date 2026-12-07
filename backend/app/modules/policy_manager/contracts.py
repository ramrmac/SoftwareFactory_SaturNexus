"""Policy decision contracts."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class PolicyDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    allowed: bool
    task_id: UUID
    scope: Literal["TEXT_ONLY"]
    reasons: tuple[str, ...] = ()
