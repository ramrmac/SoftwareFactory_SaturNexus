"""Transactional Agent Registry and Agent Manager Service."""

from datetime import UTC, datetime
import hashlib
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy import update

from app.core.config import get_settings
from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.persistence.database import Database
from app.modules.agent_manager.capabilities import AgentCapabilityRegistry
from app.modules.agent_manager.contracts import (
    ActorType,
    AgentCapabilitiesResponse,
    AgentCapabilitiesUpdate,
    AgentCapabilityInput,
    AgentCreate,
    AgentPage,
    AgentProfileInput,
    AgentProfileResponse,
    AgentProfileUpdate,
    AgentResponse,
    AgentStatus,
    AgentType,
    AgentUpdate,
    DEFAULT_PI_OLLAMA_AGENT_NAME,
    DEFAULT_PI_OLLAMA_AGENT_SLUG,
    DEFAULT_PI_OLLAMA_DESCRIPTION,
    IMPLEMENTED_ADAPTERS,
    IMPLEMENTED_EXECUTION_MODES,
    IMPLEMENTED_PROVIDERS,
)
from app.modules.agent_manager.exceptions import (
    AgentConflictError,
    AgentNotFoundError,
    AgentPolicyError,
    AgentValidationError,
)
from app.modules.agent_manager.models import (
    AgentCapabilityRecord,
    AgentProfileRecord,
    AgentRecord,
    AgentProposalRecord,
)
from app.modules.agent_manager.repository import AgentRepository
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService


class AgentManagerService:
    """Own agent registration, profiles, capabilities, and administrative state."""

    def __init__(
        self,
        *,
        repository: AgentRepository | None = None,
        event_service: EventService | None = None,
        capability_registry: AgentCapabilityRegistry | None = None,
    ) -> None:
        self._repository = repository or AgentRepository()
        self._events = event_service or EventService()
        self._capabilities = capability_registry or AgentCapabilityRegistry()

    def validate_profile_definition(
        self,
        *,
        provider_id: str,
        adapter_id: str,
        model_id: str,
        execution_mode: str,
    ) -> dict:
        effective_model = LocalAiConfig.from_settings(get_settings()).model_id
        if provider_id not in IMPLEMENTED_PROVIDERS:
            raise AgentValidationError(
                f"Provider '{provider_id}' is not implemented; only local 'ollama' is supported"
            )
        if adapter_id not in IMPLEMENTED_ADAPTERS:
            raise AgentValidationError(
                f"Adapter '{adapter_id}' is not implemented; only 'pi' is supported"
            )
        if execution_mode not in IMPLEMENTED_EXECUTION_MODES:
            raise AgentValidationError(
                f"Execution mode '{execution_mode}' is not supported; only 'TEXT_ONLY' is implemented"
            )
        if not model_id or model_id != effective_model:
            raise AgentValidationError("Agent profile model_id must match the configured local adapter model")
        return {}

    def initialize_default_agent(
        self,
        database: Database,
        *,
        model_id: str | None = None,
        correlation_id: UUID | None = None,
    ) -> AgentResponse:
        """Idempotently register the initial PI + Ollama local agent."""
        selected_model = (
            model_id.strip()
            if model_id is not None and model_id.strip()
            else LocalAiConfig.from_settings(get_settings()).model_id
        )
        with database.session() as session:
            existing = self._repository.get_by_slug(session, DEFAULT_PI_OLLAMA_AGENT_SLUG)
            if existing is not None:
                return self._to_agent_response(existing)

        request = AgentCreate(
            slug=DEFAULT_PI_OLLAMA_AGENT_SLUG,
            name=DEFAULT_PI_OLLAMA_AGENT_NAME,
            description=DEFAULT_PI_OLLAMA_DESCRIPTION,
            agent_type=AgentType.LOCAL_TEXT,
            provider="ollama",
            status=AgentStatus.ENABLED,
            profile=AgentProfileInput(
                provider_id="ollama",
                adapter_id="pi",
                model_id=selected_model,
                execution_mode="TEXT_ONLY",
            ),
            capabilities=(
                AgentCapabilityInput(capability_code="TEXT_ONLY", available=True),
            ),
        )
        try:
            return self.register_agent(database, request, correlation_id=correlation_id)
        except AgentConflictError:
            return self.get_agent_by_slug(database, DEFAULT_PI_OLLAMA_AGENT_SLUG)

    def register_agent(
        self,
        database: Database,
        request: AgentCreate,
        *,
        actor_type: ActorType = ActorType.OPERATOR,
        correlation_id: UUID | None = None,
    ) -> AgentResponse:
        self._require_administrative_actor(actor_type)
        validated_config = self.validate_profile_definition(
            provider_id=request.profile.provider_id,
            adapter_id=request.profile.adapter_id,
            model_id=request.profile.model_id,
            execution_mode=request.profile.execution_mode,
        )
        if request.provider not in IMPLEMENTED_PROVIDERS:
            raise AgentValidationError(
                f"Provider '{request.provider}' is not implemented"
            )
        normalized_caps = self._capabilities.validate_capability_inputs(request.capabilities)
        agent_id = request.global_agent_id or uuid4()
        now = datetime.now(UTC)
        operation_id = correlation_id or uuid4()

        with database.session() as session:
            if self._repository.get_by_id(session, agent_id) is not None:
                raise AgentConflictError(f"Agent ID '{agent_id}' is already registered")
            if self._repository.get_by_slug(session, request.slug) is not None:
                raise AgentConflictError(f"Agent slug '{request.slug}' is already registered")

            agent_row = AgentRecord(
                global_agent_id=str(agent_id),
                slug=request.slug,
                name=request.name,
                description=request.description,
                agent_type=request.agent_type.value,
                provider=request.provider,
                status=request.status.value,
                config_json={},
                created_at=now,
                updated_at=now,
            )
            profile_row = AgentProfileRecord(
                global_agent_id=str(agent_id),
                provider_id=request.profile.provider_id,
                adapter_id=request.profile.adapter_id,
                model_id=request.profile.model_id,
                execution_mode=request.profile.execution_mode,
                configuration_version=1,
                configuration_json={},
                is_valid=True,
                created_at=now,
                updated_at=now,
            )
            capability_rows = [
                AgentCapabilityRecord(
                    global_agent_id=str(agent_id),
                    capability_code=code,
                    description=description,
                    available=available,
                    created_at=now,
                    updated_at=now,
                )
                for code, description, available in normalized_caps
            ]

            self._repository.add_agent(session, agent_row)
            session.flush()
            self._repository.add_profile(session, profile_row)
            for cap_row in capability_rows:
                self._repository.add_capability(session, cap_row)
            try:
                session.flush()
            except IntegrityError as exc:
                raise AgentConflictError("Agent UUID or slug already exists") from exc

            self._emit(
                session,
                "agent.registered",
                operation_id,
                {
                    "global_agent_id": str(agent_id),
                    "slug": request.slug,
                    "provider": request.provider,
                    "status": request.status.value,
                    "model_id": request.profile.model_id,
                    "capabilities": [code for code, _, available in normalized_caps if available],
                },
            )
            loaded = self._repository.get_by_id(session, agent_id)
            assert loaded is not None
            return self._to_agent_response(loaded)

    def get_agent(self, database: Database, agent_id: UUID) -> AgentResponse:
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None:
                raise AgentNotFoundError(f"Agent '{agent_id}' not found")
            return self._to_agent_response(row)

    def get_agent_by_slug(self, database: Database, slug: str) -> AgentResponse:
        with database.session() as session:
            row = self._repository.get_by_slug(session, slug.strip().lower())
            if row is None:
                raise AgentNotFoundError(f"Agent '{slug}' not found")
            return self._to_agent_response(row)

    def list_agents(
        self,
        database: Database,
        *,
        status: AgentStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AgentPage:
        with database.session() as session:
            rows, total = self._repository.list_agents(
                session, status=status, limit=limit, offset=offset
            )
            return AgentPage(
                items=tuple(self._to_agent_response(row) for row in rows),
                total=total,
                limit=limit,
                offset=offset,
            )

    def update_agent(
        self,
        database: Database,
        agent_id: UUID,
        request: AgentUpdate,
        *,
        actor_type: ActorType = ActorType.OPERATOR,
        correlation_id: UUID | None = None,
    ) -> AgentResponse:
        self._require_administrative_actor(actor_type)
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None:
                raise AgentNotFoundError(f"Agent '{agent_id}' not found")

            changed = False
            if request.name is not None and request.name != row.name:
                row.name = request.name
                changed = True
            if request.description is not None and request.description != row.description:
                row.description = request.description
                changed = True

            if changed:
                row.updated_at = datetime.now(UTC)
                session.flush()
                self._emit(
                    session,
                    "agent.updated",
                    correlation_id or uuid4(),
                    {
                        "global_agent_id": row.global_agent_id,
                        "slug": row.slug,
                        "name": row.name,
                    },
                )
            return self._to_agent_response(row)

    def enable_agent(
        self,
        database: Database,
        agent_id: UUID,
        *,
        actor_type: ActorType = ActorType.OPERATOR,
        correlation_id: UUID | None = None,
    ) -> AgentResponse:
        self._require_administrative_actor(actor_type)
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None:
                raise AgentNotFoundError(f"Agent '{agent_id}' not found")
            if row.provider not in IMPLEMENTED_PROVIDERS:
                raise AgentPolicyError(
                    f"Cannot enable agent with unimplemented provider '{row.provider}'"
                )
            if row.profile is None or not row.profile.is_valid:
                raise AgentPolicyError("Cannot enable an agent without a valid profile")
            if row.profile.configuration_json:
                raise AgentPolicyError("Legacy profile configuration must be cleared before enabling")
            self.validate_profile_definition(
                provider_id=row.profile.provider_id,
                adapter_id=row.profile.adapter_id,
                model_id=row.profile.model_id,
                execution_mode=row.profile.execution_mode,
            )

            if row.status != AgentStatus.ENABLED.value:
                row.status = AgentStatus.ENABLED.value
                row.updated_at = datetime.now(UTC)
                session.flush()
                self._emit(
                    session,
                    "agent.enabled",
                    correlation_id or uuid4(),
                    {"global_agent_id": row.global_agent_id, "slug": row.slug},
                )
            return self._to_agent_response(row)

    def disable_agent(
        self,
        database: Database,
        agent_id: UUID,
        *,
        actor_type: ActorType = ActorType.OPERATOR,
        correlation_id: UUID | None = None,
    ) -> AgentResponse:
        self._require_administrative_actor(actor_type)
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None:
                raise AgentNotFoundError(f"Agent '{agent_id}' not found")
            if row.status != AgentStatus.DISABLED.value:
                row.status = AgentStatus.DISABLED.value
                row.updated_at = datetime.now(UTC)
                session.flush()
                self._emit(
                    session,
                    "agent.disabled",
                    correlation_id or uuid4(),
                    {"global_agent_id": row.global_agent_id, "slug": row.slug},
                )
            return self._to_agent_response(row)

    def get_profile(self, database: Database, agent_id: UUID) -> AgentProfileResponse:
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None or row.profile is None:
                raise AgentNotFoundError(f"Profile for agent '{agent_id}' not found")
            return AgentProfileResponse.model_validate(row.profile)

    def update_profile(
        self,
        database: Database,
        agent_id: UUID,
        request: AgentProfileUpdate,
        *,
        actor_type: ActorType = ActorType.OPERATOR,
        correlation_id: UUID | None = None,
    ) -> AgentProfileResponse:
        self._require_administrative_actor(actor_type)
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None or row.profile is None:
                raise AgentNotFoundError(f"Profile for agent '{agent_id}' not found")
            profile = row.profile

            next_provider = request.provider_id if request.provider_id is not None else profile.provider_id
            next_adapter = request.adapter_id if request.adapter_id is not None else profile.adapter_id
            next_model = request.model_id if request.model_id is not None else profile.model_id
            next_mode = request.execution_mode if request.execution_mode is not None else profile.execution_mode
            validated_config = self.validate_profile_definition(
                provider_id=next_provider,
                adapter_id=next_adapter,
                model_id=next_model,
                execution_mode=next_mode,
            )

            now = datetime.now(UTC)
            profile.provider_id = next_provider
            profile.adapter_id = next_adapter
            profile.model_id = next_model
            profile.execution_mode = next_mode
            profile.configuration_json = validated_config
            profile.configuration_version += 1
            profile.is_valid = True
            profile.updated_at = now
            row.provider = next_provider
            row.updated_at = now
            session.flush()

            self._emit(
                session,
                "agent.profile.updated",
                correlation_id or uuid4(),
                {
                    "global_agent_id": row.global_agent_id,
                    "slug": row.slug,
                    "provider_id": profile.provider_id,
                    "adapter_id": profile.adapter_id,
                    "model_id": profile.model_id,
                    "configuration_version": profile.configuration_version,
                },
            )
            return AgentProfileResponse.model_validate(profile)

    def get_capabilities(self, database: Database, agent_id: UUID) -> AgentCapabilitiesResponse:
        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None:
                raise AgentNotFoundError(f"Agent '{agent_id}' not found")
            status = AgentStatus(row.status)
            items = tuple(
                self._capabilities.to_response(cap, agent_status=status)
                for cap in row.capabilities
            )
            return AgentCapabilitiesResponse(
                global_agent_id=UUID(row.global_agent_id),
                agent_status=status,
                items=items,
            )

    def update_capabilities(
        self,
        database: Database,
        agent_id: UUID,
        request: AgentCapabilitiesUpdate,
        *,
        actor_type: ActorType = ActorType.OPERATOR,
        correlation_id: UUID | None = None,
    ) -> AgentCapabilitiesResponse:
        self._require_administrative_actor(actor_type)
        normalized_caps = self._capabilities.validate_capability_inputs(request.capabilities)
        now = datetime.now(UTC)

        with database.session() as session:
            row = self._repository.get_by_id(session, agent_id)
            if row is None:
                raise AgentNotFoundError(f"Agent '{agent_id}' not found")

            existing_by_code = {cap.capability_code: cap for cap in row.capabilities}
            desired_codes = {code for code, _, _ in normalized_caps}

            for existing_code, existing_cap in list(existing_by_code.items()):
                if existing_code not in desired_codes:
                    session.delete(existing_cap)

            for code, description, available in normalized_caps:
                if code in existing_by_code:
                    cap = existing_by_code[code]
                    cap.description = description
                    cap.available = available
                    cap.updated_at = now
                else:
                    self._repository.add_capability(
                        session,
                        AgentCapabilityRecord(
                            global_agent_id=row.global_agent_id,
                            capability_code=code,
                            description=description,
                            available=available,
                            created_at=now,
                            updated_at=now,
                        ),
                    )
            row.updated_at = now
            session.flush()

            self._emit(
                session,
                "agent.capabilities.updated",
                correlation_id or uuid4(),
                {
                    "global_agent_id": row.global_agent_id,
                    "slug": row.slug,
                    "capabilities": [
                        {"capability_code": code, "available": available}
                        for code, _, available in normalized_caps
                    ],
                },
            )
            session.expire(row, ["capabilities"])
            refreshed = self._repository.get_by_id(session, agent_id)
            assert refreshed is not None
            status = AgentStatus(refreshed.status)
            return AgentCapabilitiesResponse(
                global_agent_id=UUID(refreshed.global_agent_id),
                agent_status=status,
                items=tuple(
                    self._capabilities.to_response(cap, agent_status=status)
                    for cap in refreshed.capabilities
                ),
            )

    def _require_administrative_actor(self, actor_type: ActorType) -> None:
        if actor_type is ActorType.AGENT:
            raise AgentPolicyError(
                "Agents are not permitted to modify their own profile, status, or capabilities"
            )

    def _to_agent_response(self, row: AgentRecord) -> AgentResponse:
        status = AgentStatus(row.status)
        profile_resp = (
            AgentProfileResponse.model_validate(row.profile)
            if row.profile is not None
            else None
        )
        cap_resps = tuple(
            self._capabilities.to_response(cap, agent_status=status)
            for cap in row.capabilities
        )
        return AgentResponse(
            global_agent_id=UUID(row.global_agent_id),
            slug=row.slug,
            name=row.name,
            description=row.description,
            agent_type=AgentType(row.agent_type),
            provider=row.provider,
            status=status,
            created_at=row.created_at,
            updated_at=row.updated_at,
            profile=profile_resp,
            capabilities=cap_resps,
        )

    def _emit(
        self,
        session: Session,
        event_type: str,
        correlation_id: UUID,
        payload: dict,
    ) -> None:
        self._events.record(
            session,
            EventCreate(
                event_type=event_type,
                source_module="agent_manager",
                correlation_id=correlation_id,
                payload=payload,
            ),
        )

    def consume_proposal_in_session(
        self,
        session: Session,
        *,
        proposal_id: UUID,
        task_id: UUID,
        task_description: str,
        task_type: str,
        requested_agent_id: UUID | None,
        effective_model_id: str,
        now: datetime,
    ) -> tuple[UUID, str, int]:
        """Validate and atomically consume a proposal inside execution authorization's transaction."""
        proposal = session.query(AgentProposalRecord).filter_by(
            global_proposal_id=str(proposal_id)
        ).with_for_update().one_or_none()
        if proposal is None or proposal.expires_at <= now or proposal.consumed_at is not None:
            raise AgentPolicyError("Agent proposal is missing, expired, or already consumed")
        task_hash = hashlib.sha256(task_description.encode("utf-8")).hexdigest()
        if (
            proposal.global_task_id != str(task_id)
            or proposal.task_type != task_type
            or proposal.required_capability != "TEXT_ONLY"
            or proposal.task_description_sha256 != task_hash
        ):
            raise AgentPolicyError("Agent proposal does not match the current task and requirements")
        agent_id = UUID(proposal.global_agent_id)
        if requested_agent_id is not None and requested_agent_id != agent_id:
            raise AgentPolicyError("Requested agent does not match the selected proposal")
        agent = self._repository.get_by_id(session, agent_id)
        if agent is None or agent.status != AgentStatus.ENABLED.value:
            raise AgentPolicyError("Proposed agent is missing or disabled")
        profile = agent.profile
        if (
            profile is None
            or not profile.is_valid
            or profile.configuration_version != proposal.profile_version
            or profile.provider_id not in IMPLEMENTED_PROVIDERS
            or profile.adapter_id not in IMPLEMENTED_ADAPTERS
            or profile.execution_mode != "TEXT_ONLY"
            or profile.model_id != proposal.model_id
            or profile.model_id != effective_model_id
        ):
            raise AgentPolicyError("Proposed agent profile changed or does not match the effective model")
        capability = next(
            (item for item in agent.capabilities if item.capability_code == "TEXT_ONLY"), None
        )
        if capability is None or not self._capabilities.to_response(
            capability, agent_status=AgentStatus(agent.status)
        ).executable:
            raise AgentPolicyError("Proposed agent lacks an executable TEXT_ONLY capability")
        consumed = session.execute(
            update(AgentProposalRecord)
            .where(
                AgentProposalRecord.global_proposal_id == str(proposal_id),
                AgentProposalRecord.consumed_at.is_(None),
                AgentProposalRecord.expires_at > now,
            )
            .values(consumed_at=now)
        )
        if consumed.rowcount != 1:
            raise AgentPolicyError("Agent proposal was consumed concurrently or expired")
        return agent_id, profile.model_id, profile.configuration_version

    def validate_execution_in_session(
        self, session: Session, *, agent_id: UUID, expected_model_id: str,
        expected_profile_version: int
    ) -> None:
        agent = self._repository.get_by_id(session, agent_id)
        if agent is None or agent.status != AgentStatus.ENABLED.value:
            raise AgentPolicyError("Authorized agent is missing or disabled")
        profile = agent.profile
        if (
            profile is None
            or not profile.is_valid
            or profile.provider_id not in IMPLEMENTED_PROVIDERS
            or profile.adapter_id not in IMPLEMENTED_ADAPTERS
            or profile.execution_mode != "TEXT_ONLY"
            or profile.model_id != expected_model_id
            or profile.configuration_version != expected_profile_version
            or bool(profile.configuration_json)
        ):
            raise AgentPolicyError("Authorized agent profile changed after authorization")
        capability = next(
            (item for item in agent.capabilities if item.capability_code == "TEXT_ONLY"), None
        )
        if capability is None or not self._capabilities.to_response(
            capability, agent_status=AgentStatus(agent.status)
        ).executable:
            raise AgentPolicyError("Authorized agent no longer has executable TEXT_ONLY capability")
