"""Public factory identity contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FactoryIdentityResponse(BaseModel):
    """Safe, public identity details returned by the factory API."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    factory_id: UUID
    name: str = Field(min_length=1, max_length=120)
    system_version: str = Field(min_length=1, max_length=40)
    created_at: datetime
    updated_at: datetime
