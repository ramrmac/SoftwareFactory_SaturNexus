"""Typed contracts and hard limits for registered workspaces."""

import re
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_WORKSPACE_PATH_LENGTH = 1_024
MAX_ADDITIONAL_EXCLUSIONS = 64
MAX_INVENTORY_DEPTH = 8
MAX_INVENTORY_FILES = 500
MAX_FILE_BYTES = 262_144
MAX_CONTEXT_FILES = 64
# PI receives the final prompt as a process argument; reserve space for task text and CLI flags.
MAX_CONTEXT_BYTES = 16_384
MAX_WORKSPACES_PER_PROJECT = 100
MAX_CONTEXTS_PER_WORKSPACE = 500

DEFAULT_MAX_DEPTH = 6
DEFAULT_MAX_INVENTORY_FILES = 250
DEFAULT_MAX_FILE_BYTES = 65_536
DEFAULT_MAX_CONTEXT_BYTES = 16_384

MANDATORY_EXCLUDED_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".aws",
        ".azure",
        ".docker",
        ".gnupg",
        ".kube",
        ".npm",
        ".ssh",
        "node_modules",
        "__pypackages__",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        "credentials",
        "secrets",
        "dist",
        "build",
        ".next",
        ".cache",
        "temp",
        "tmp",
    }
)

ALLOWED_TEXT_EXTENSIONS = frozenset(
    {
        ".c",
        ".cfg",
        ".css",
        ".cs",
        ".csv",
        ".go",
        ".h",
        ".hpp",
        ".html",
        ".ini",
        ".java",
        ".js",
        ".json",
        ".jsx",
        ".md",
        ".py",
        ".rst",
        ".rs",
        ".sql",
        ".toml",
        ".ts",
        ".tsx",
        ".txt",
        ".xml",
        ".yaml",
        ".yml",
    }
)

_EXCLUSION_NAME = re.compile(r"^[a-zA-Z0-9._-]{1,128}$")


class WorkspaceValidationStatus(StrEnum):
    UNVALIDATED = "UNVALIDATED"
    VALID = "VALID"
    INVALID = "INVALID"


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    global_project_id: UUID
    declared_path: str = Field(min_length=1, max_length=MAX_WORKSPACE_PATH_LENGTH)
    confirm_registration: Literal[True]
    additional_excluded_names: tuple[str, ...] = Field(
        default=(), max_length=MAX_ADDITIONAL_EXCLUSIONS
    )
    max_depth: int = Field(default=DEFAULT_MAX_DEPTH, ge=1, le=MAX_INVENTORY_DEPTH)
    max_inventory_files: int = Field(
        default=DEFAULT_MAX_INVENTORY_FILES, ge=1, le=MAX_INVENTORY_FILES
    )
    max_file_bytes: int = Field(default=DEFAULT_MAX_FILE_BYTES, ge=1, le=MAX_FILE_BYTES)
    max_context_bytes: int = Field(
        default=DEFAULT_MAX_CONTEXT_BYTES, ge=1, le=MAX_CONTEXT_BYTES
    )

    @field_validator("declared_path")
    @classmethod
    def normalize_declared_path(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or any(ord(char) < 32 for char in normalized):
            raise ValueError("declared_path must be a non-empty printable absolute path")
        return normalized

    @field_validator("additional_excluded_names")
    @classmethod
    def validate_exclusion_names(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        normalized: set[str] = set()
        for value in values:
            name = value.strip()
            if not _EXCLUSION_NAME.fullmatch(name) or name in {".", ".."}:
                raise ValueError("exclusions must be simple file or directory names")
            normalized.add(name.casefold())
        return tuple(sorted(normalized))


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    declared_path: str | None = Field(default=None, min_length=1, max_length=MAX_WORKSPACE_PATH_LENGTH)
    additional_excluded_names: tuple[str, ...] | None = Field(
        default=None, max_length=MAX_ADDITIONAL_EXCLUSIONS
    )
    max_depth: int | None = Field(default=None, ge=1, le=MAX_INVENTORY_DEPTH)
    max_inventory_files: int | None = Field(
        default=None, ge=1, le=MAX_INVENTORY_FILES
    )
    max_file_bytes: int | None = Field(default=None, ge=1, le=MAX_FILE_BYTES)
    max_context_bytes: int | None = Field(default=None, ge=1, le=MAX_CONTEXT_BYTES)

    @field_validator("declared_path")
    @classmethod
    def normalize_declared_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized or any(ord(char) < 32 for char in normalized):
            raise ValueError("declared_path must be a non-empty printable absolute path")
        return normalized

    @field_validator("additional_excluded_names")
    @classmethod
    def validate_exclusion_names(
        cls, values: tuple[str, ...] | None
    ) -> tuple[str, ...] | None:
        if values is None:
            return None
        return WorkspaceCreate.validate_exclusion_names(values)

    @model_validator(mode="after")
    def validate_patch(self) -> "WorkspaceUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one workspace field must be supplied")
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("workspace update fields may not be null")
        return self


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    global_workspace_id: UUID
    global_project_id: UUID
    declared_path: str
    validation_status: WorkspaceValidationStatus
    enabled: bool
    additional_excluded_names: tuple[str, ...]
    max_depth: int
    max_inventory_files: int
    max_file_bytes: int
    max_context_bytes: int
    created_at: datetime
    updated_at: datetime
    validated_at: datetime | None


class WorkspacePage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[WorkspaceResponse, ...]
    total: int = Field(ge=0)
    limit: int = Field(default=100, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=100_000)


class WorkspacePathValidationResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    workspace: WorkspaceResponse
    valid: bool
    message: str


class WorkspaceInventoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    confirm_inventory: Literal[True]


class WorkspaceFileReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: UUID
    relative_path: str = Field(min_length=1, max_length=1_024)
    confirm_read: Literal[True]


class WorkspaceContextBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: UUID
    relative_paths: tuple[str, ...] = Field(min_length=1, max_length=MAX_CONTEXT_FILES)
    confirm_read: Literal[True]
    execution_id: UUID | None = None

    @field_validator("relative_paths")
    @classmethod
    def validate_unique_paths(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value or len(value) > 1_024 or any(ord(char) < 32 for char in value) for value in values):
            raise ValueError("relative_paths must contain printable paths of at most 1024 characters")
        if len(set(values)) != len(values):
            raise ValueError("relative_paths must be unique")
        return values


class WorkspaceContextUseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_context_id: UUID | None = None


class WorkspaceInventoryEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    relative_path: str
    size_bytes: int = Field(ge=0)
    modified_at: datetime | None


class WorkspaceExcludedEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    relative_path: str
    reason: str


class WorkspaceInventoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    global_workspace_id: UUID
    scanned_at: datetime
    entries: tuple[WorkspaceInventoryEntry, ...]
    excluded: tuple[WorkspaceExcludedEntry, ...]
    truncated: bool
    limits: dict[str, int]
    warnings: tuple[str, ...]


class WorkspaceContextFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    relative_path: str
    content: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    encoding: Literal["utf-8", "utf-8-sig", "utf-16-le", "utf-16-be"]
    read_at: datetime


class WorkspaceContextResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    global_context_id: UUID
    global_workspace_id: UUID
    global_project_id: UUID
    global_task_id: UUID
    global_execution_id: UUID | None
    generated_at: datetime
    context_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    total_bytes: int = Field(ge=0)
    files: tuple[WorkspaceContextFile, ...]
    warnings: tuple[str, ...]
    limits: dict[str, int]


class WorkspaceContextFileSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    relative_path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    encoding: Literal["utf-8", "utf-8-sig", "utf-16-le", "utf-16-be"]
    read_at: datetime


class WorkspaceContextSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    global_context_id: UUID
    global_workspace_id: UUID
    global_project_id: UUID
    global_task_id: UUID
    global_execution_id: UUID | None
    generated_at: datetime
    context_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    total_bytes: int = Field(ge=0)
    files: tuple[WorkspaceContextFileSummary, ...]
    warnings: tuple[str, ...]


class WorkspaceContextPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: tuple[WorkspaceContextSummary, ...]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
