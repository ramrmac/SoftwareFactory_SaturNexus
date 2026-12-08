"""Loopback-only API for Agent Registry, Profiles, Capabilities, and Selection."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.dependencies import get_existing_database
from app.api.routes.executions import require_loopback_client
from app.infrastructure.persistence.database import Database
from app.modules.agent_manager.contracts import (
    AgentCapabilitiesResponse,
    AgentCapabilitiesUpdate,
    AgentCreate,
    AgentPage,
    AgentProfileResponse,
    AgentProfileUpdate,
    AgentResponse,
    AgentSelectionRequest,
    AgentSelectionResponse,
    AgentStatus,
    AgentUpdate,
)
from app.modules.agent_manager.exceptions import (
    AgentConflictError,
    AgentNotFoundError,
    AgentPolicyError,
    AgentValidationError,
)
from app.modules.agent_manager.selection import AgentSelectionService
from app.modules.agent_manager.service import AgentManagerService

router = APIRouter()
_agents = AgentManagerService()
_selection = AgentSelectionService()


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, AgentNotFoundError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, AgentPolicyError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, AgentValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, (AgentConflictError, IntegrityError)):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="Agent persistence is unavailable") from exc
    raise exc


@router.get("/agents", response_model=AgentPage)
def list_agents(
    status_filter: AgentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> AgentPage:
    try:
        return _agents.list_agents(database, status=status_filter, limit=limit, offset=offset)
    except Exception as exc:
        _raise_http_error(exc)


@router.post(
    "/agents",
    response_model=AgentResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_agent(
    request: AgentCreate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentResponse:
    try:
        return _agents.register_agent(database, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/agents/initialize-default", response_model=AgentResponse)
def initialize_default_agent(
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentResponse:
    try:
        return _agents.initialize_default_agent(database, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/agents/select", response_model=AgentSelectionResponse)
def select_agent(
    request: AgentSelectionRequest,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> AgentSelectionResponse:
    try:
        return _selection.select_agent(database, request)
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/agents/{agent_id}", response_model=AgentResponse)
def get_agent(
    agent_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> AgentResponse:
    try:
        return _agents.get_agent(database, agent_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.patch("/agents/{agent_id}", response_model=AgentResponse)
def update_agent(
    agent_id: UUID,
    request: AgentUpdate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentResponse:
    try:
        return _agents.update_agent(database, agent_id, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/agents/{agent_id}/enable", response_model=AgentResponse)
def enable_agent(
    agent_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentResponse:
    try:
        return _agents.enable_agent(database, agent_id, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.post("/agents/{agent_id}/disable", response_model=AgentResponse)
def disable_agent(
    agent_id: UUID,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentResponse:
    try:
        return _agents.disable_agent(database, agent_id, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/agents/{agent_id}/capabilities", response_model=AgentCapabilitiesResponse)
def get_agent_capabilities(
    agent_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> AgentCapabilitiesResponse:
    try:
        return _agents.get_capabilities(database, agent_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.patch("/agents/{agent_id}/capabilities", response_model=AgentCapabilitiesResponse)
def update_agent_capabilities(
    agent_id: UUID,
    request: AgentCapabilitiesUpdate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentCapabilitiesResponse:
    try:
        return _agents.update_capabilities(
            database, agent_id, request, correlation_id=correlation_id
        )
    except Exception as exc:
        _raise_http_error(exc)


@router.get("/agents/{agent_id}/profile", response_model=AgentProfileResponse)
def get_agent_profile(
    agent_id: UUID,
    database: Database = Depends(get_existing_database),
    _local: None = Depends(require_loopback_client),
) -> AgentProfileResponse:
    try:
        return _agents.get_profile(database, agent_id)
    except Exception as exc:
        _raise_http_error(exc)


@router.patch("/agents/{agent_id}/profile", response_model=AgentProfileResponse)
def update_agent_profile(
    agent_id: UUID,
    request: AgentProfileUpdate,
    database: Database = Depends(get_existing_database),
    correlation_id: UUID | None = Header(default=None, alias="X-Correlation-ID"),
    _local: None = Depends(require_loopback_client),
) -> AgentProfileResponse:
    try:
        return _agents.update_profile(database, agent_id, request, correlation_id=correlation_id)
    except Exception as exc:
        _raise_http_error(exc)
