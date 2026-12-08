"""Deterministic, policy-aware agent selection service (proposal only)."""

from datetime import UTC, datetime, timedelta
import hashlib
from uuid import UUID, uuid4

from app.infrastructure.persistence.database import Database
from app.modules.agent_manager.contracts import (
    AgentCandidateEvaluation,
    AgentSelectionRequest,
    AgentSelectionResponse,
    AgentStatus,
    IMPLEMENTED_ADAPTERS,
    IMPLEMENTED_CAPABILITIES,
    IMPLEMENTED_EXECUTION_MODES,
    IMPLEMENTED_PROVIDERS,
)
from app.modules.agent_manager.models import AgentProposalRecord, AgentRecord
from app.modules.agent_manager.repository import AgentRepository
from app.modules.execution_manager.exceptions import ExecutionPolicyError
from app.modules.policy_manager.service import PolicyManager
from app.modules.project_manager.exceptions import ProjectNotFoundError
from app.modules.task_manager.exceptions import TaskNotFoundError
from app.modules.task_manager.service import TaskManager

PROPOSAL_LIFETIME = timedelta(minutes=5)
TASK_CAPABILITIES = {"TEXT_ONLY": frozenset({"TEXT_ONLY"})}


class AgentSelectionService:
    """Deterministically proposes a compatible agent without authorizing or executing."""

    def __init__(
        self,
        *,
        repository: AgentRepository | None = None,
        policy_manager: PolicyManager | None = None,
    ) -> None:
        self._repository = repository or AgentRepository()
        self._policy = policy_manager or PolicyManager()
        self._tasks = TaskManager()

    def select_agent(
        self,
        database: Database,
        request: AgentSelectionRequest,
    ) -> AgentSelectionResponse:
        policy_block_reason = self._check_task_policy(database, request)

        with database.session() as session:
            candidates = self._repository.list_all_ordered(session)

        evaluations: list[AgentCandidateEvaluation] = []
        selected_record: AgentRecord | None = None

        for agent in candidates:
            reasons = self._evaluate_candidate(
                agent,
                request=request,
                policy_block_reason=policy_block_reason,
            )
            if not reasons and selected_record is None:
                selected_record = agent
                evaluations.append(
                    AgentCandidateEvaluation(
                        agent_id=UUID(agent.global_agent_id),
                        slug=agent.slug,
                        name=agent.name,
                        selected=True,
                        reasons=("Matches all deterministic capability, profile, and policy checks",),
                    )
                )
            else:
                discard = reasons or ("Another higher-priority deterministic candidate was selected first",)
                evaluations.append(
                    AgentCandidateEvaluation(
                        agent_id=UUID(agent.global_agent_id),
                        slug=agent.slug,
                        name=agent.name,
                        selected=False,
                        reasons=tuple(discard),
                    )
                )

        if selected_record is None or selected_record.profile is None:
            return AgentSelectionResponse(
                selected=False,
                selection_reason=(
                    policy_block_reason
                    if policy_block_reason is not None and candidates
                    else "No compatible agent meets all capability, profile, and policy requirements"
                ),
                discard_reasons=tuple(evaluations),
            )

        compatible_caps = tuple(
            cap.capability_code
            for cap in selected_record.capabilities
            if cap.available and cap.capability_code in IMPLEMENTED_CAPABILITIES
        )
        proposal_id = None
        proposal_expires_at = None
        if request.task_id is not None:
            task = self._tasks.get_task(database, request.task_id)
            created_at = datetime.now(UTC)
            proposal_id = uuid4()
            proposal_expires_at = created_at + PROPOSAL_LIFETIME
            with database.session() as session:
                session.add(AgentProposalRecord(
                    global_proposal_id=str(proposal_id),
                    global_task_id=str(request.task_id),
                    global_agent_id=selected_record.global_agent_id,
                    task_type=request.task_type,
                    required_capability=request.required_capabilities[0],
                    task_description_sha256=hashlib.sha256((task.description or "").encode("utf-8")).hexdigest(),
                    profile_version=selected_record.profile.configuration_version,
                    model_id=selected_record.profile.model_id,
                    created_at=created_at,
                    expires_at=proposal_expires_at,
                    consumed_at=None,
                ))
        return AgentSelectionResponse(
            selected=True,
            proposal_id=proposal_id,
            proposal_expires_at=proposal_expires_at,
            agent_id=UUID(selected_record.global_agent_id),
            slug=selected_record.slug,
            name=selected_record.name,
            provider=selected_record.profile.provider_id,
            adapter_id=selected_record.profile.adapter_id,
            model_id=selected_record.profile.model_id,
            profile_version=selected_record.profile.configuration_version,
            compatible_capabilities=compatible_caps,
            selection_reason=(
                f"Selected '{selected_record.slug}' deterministically for execution_mode "
                f"'{request.execution_mode}' and capabilities {list(request.required_capabilities)}"
            ),
            discard_reasons=tuple(item for item in evaluations if not item.selected),
        )

    def _check_task_policy(
        self,
        database: Database,
        request: AgentSelectionRequest,
    ) -> str | None:
        if request.allowed_provider is not None and request.allowed_provider not in IMPLEMENTED_PROVIDERS:
            return f"Allowed provider '{request.allowed_provider}' is not permitted or implemented"
        if request.execution_mode not in IMPLEMENTED_EXECUTION_MODES:
            return f"Execution mode '{request.execution_mode}' is not implemented"
        if request.task_id is None:
            return None
        try:
            self._policy.authorize_text_execution(database, request.task_id)
        except (ExecutionPolicyError, TaskNotFoundError, ProjectNotFoundError) as exc:
            return f"Policy check failed for task '{request.task_id}': {exc}"
        return None

    def _evaluate_candidate(
        self,
        agent: AgentRecord,
        *,
        request: AgentSelectionRequest,
        policy_block_reason: str | None,
    ) -> list[str]:
        reasons: list[str] = []

        supported_capabilities = TASK_CAPABILITIES.get(request.task_type)
        if supported_capabilities is None:
            reasons.append(f"Task type '{request.task_type}' is not implemented")
        elif any(cap not in supported_capabilities for cap in request.required_capabilities):
            reasons.append("Required capability is incompatible with the task type")

        if agent.status != AgentStatus.ENABLED.value:
            reasons.append(f"Agent status is {agent.status} (must be ENABLED)")

        profile = agent.profile
        if profile is None:
            reasons.append("Agent has no profile")
        else:
            if not profile.is_valid:
                reasons.append("Agent profile is marked invalid")
            if profile.configuration_json:
                reasons.append("Legacy profile configuration must be cleared before selection")
            if profile.provider_id not in IMPLEMENTED_PROVIDERS:
                reasons.append(f"Provider '{profile.provider_id}' is not implemented")
            if profile.adapter_id not in IMPLEMENTED_ADAPTERS:
                reasons.append(f"Adapter '{profile.adapter_id}' is not implemented")
            if profile.execution_mode != request.execution_mode:
                reasons.append(
                    f"Execution mode '{profile.execution_mode}' does not match '{request.execution_mode}'"
                )
            if profile.model_id != self._agent_expected_model():
                reasons.append("Agent model does not match the configured local adapter model")
            if request.allowed_provider is not None and profile.provider_id != request.allowed_provider:
                reasons.append(
                    f"Provider '{profile.provider_id}' does not match allowed_provider '{request.allowed_provider}'"
                )

        available_caps = {
            cap.capability_code
            for cap in agent.capabilities
            if cap.available and cap.capability_code in IMPLEMENTED_CAPABILITIES
        }
        missing_caps = [
            req_cap
            for req_cap in request.required_capabilities
            if req_cap not in available_caps
        ]
        if missing_caps:
            reasons.append(f"Missing required available capabilities: {', '.join(missing_caps)}")

        if policy_block_reason is not None:
            reasons.append(policy_block_reason)

        return reasons

    @staticmethod
    def _agent_expected_model() -> str:
        from app.core.config import get_settings
        from app.infrastructure.ai.config import LocalAiConfig

        return LocalAiConfig.from_settings(get_settings()).model_id
