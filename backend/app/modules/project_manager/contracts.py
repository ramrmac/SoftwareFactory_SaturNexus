"""Typed project commands, filters, lifecycle states, and response contracts."""

import os
import re
import unicodedata
from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_PROJECT_NAME_LENGTH = 160
MAX_PROJECT_SLUG_LENGTH = 80
MAX_PROJECT_DESCRIPTION_LENGTH = 4_000
MAX_PROJECT_ROOT_PATH_LENGTH = 1_024


class ProjectStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


def normalize_slug(value: str) -> str:
    """Create a deterministic lowercase ASCII slug without filesystem access."""
    ascii_value = unicodedata.normalize("NFKD", value.strip())
    ascii_value = ascii_value.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    slug = slug[:MAX_PROJECT_SLUG_LENGTH].rstrip("-")
    if not slug:
        raise ValueError("slug must contain at least one ASCII letter or digit")
    return slug


def normalize_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("name must not be empty")
    return name


def normalize_root_path(value: str | None) -> str | None:
    """Validate and normalize an absolute path string without resolving or touching it."""
    if value is None:
        return None
    path = value.strip()
    if not path:
        raise ValueError("root_path must be an absolute path or null")
    if any(ord(character) < 32 for character in path):
        raise ValueError("root_path must not contain control characters")
    if not os.path.isabs(path):
        raise ValueError("root_path must be absolute for the current platform")
    normalized = os.path.normpath(path)
    if len(normalized) > MAX_PROJECT_ROOT_PATH_LENGTH:
        raise ValueError("root_path is too long")
    return normalized


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=MAX_PROJECT_NAME_LENGTH)
    slug: str | None = Field(default=None, min_length=1, max_length=MAX_PROJECT_SLUG_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_PROJECT_DESCRIPTION_LENGTH)
    root_path: str | None = Field(default=None, max_length=MAX_PROJECT_ROOT_PATH_LENGTH)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return normalize_name(value)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str | None) -> str | None:
        return normalize_slug(value) if value is not None else None

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        normalized = value.strip() if value is not None else None
        return normalized or None

    @field_validator("root_path")
    @classmethod
    def validate_root_path(cls, value: str | None) -> str | None:
        return normalize_root_path(value)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str | None = Field(default=None, min_length=1, max_length=MAX_PROJECT_NAME_LENGTH)
    slug: str | None = Field(default=None, min_length=1, max_length=MAX_PROJECT_SLUG_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_PROJECT_DESCRIPTION_LENGTH)
    root_path: str | None = Field(default=None, max_length=MAX_PROJECT_ROOT_PATH_LENGTH)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        return normalize_name(value) if value is not None else None

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str | None) -> str | None:
        return normalize_slug(value) if value is not None else None

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        normalized = value.strip() if value is not None else None
        return normalized or None

    @field_validator("root_path")
    @classmethod
    def validate_root_path(cls, value: str | None) -> str | None:
        return normalize_root_path(value)

    @model_validator(mode="after")
    def validate_patch(self) -> "ProjectUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one project field must be supplied")
        for field_name in ("name", "slug"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class ProjectFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: ProjectStatus | None = None
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=100_000)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_project_id: UUID
    name: str
    slug: str
    description: str | None
    root_path: str | None
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class ProjectPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[ProjectResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
