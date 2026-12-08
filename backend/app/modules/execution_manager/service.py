"""Execution lifecycle, persistent evidence, and human review."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.infrastructure.ai.contracts import (
    ComponentStatus,
    LocalAgentAdapter,
    ProbeStatus,
    TextTaskResult,
)
from app.infrastructure.ai.exceptions import LocalAiErrorCode
from app.infrastructure.persistence.database import Database
from app.modules.agent_manager.exceptions import AgentPolicyError
from app.modules.agent_manager.service import AgentManagerService
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService
from app.modules.execution_manager.contracts import (
    AuthorizationRequest,
    AuthorizationResponse,
    ExecutionPage,
    ExecutionResponse,
    ExecutionStatus,
    HumanReviewRequest,
    ReviewDecision,
    ReviewResponse,
    TextExecutionRequest,
    EvidenceResponse,
)
from app.modules.execution_manager.exceptions import (
    ExecutionConflictError,
    ExecutionNotFoundError,
    ExecutionPolicyError,
    ExecutionValidationError,
)
from app.modules.execution_manager.models import ExecutionRecord, EvidenceRecord, ReviewRecord
from app.modules.execution_manager.repository import ExecutionRepository
from app.modules.policy_manager.service import PolicyManager
from app.modules.task_manager.contracts import TaskCompletion, TaskStatus
from app.modules.task_manager.service import TaskManager
from app.modules.workspace_manager.contracts import WorkspaceContextResponse

AUTHORIZATION_LIFETIME = timedelta(minutes=10)
MAX_TASK_EXECUTIONS = 2  # first attempt plus at most one explicitly reauthorized retry


class ExecutionManager:
    def __init__(
        self,
        adapter: LocalAgentAdapter,
        *,
        repository: ExecutionRepository | None = None,
        event_service: EventService | None = None,
        task_manager: TaskManager | None = None,
        policy_manager: PolicyManager | None = None,
        agent_manager: AgentManagerService | None = None,
    ) -> None:
        self._adapter = adapter
        self._repository = repository or ExecutionRepository()
        self._events = event_service or EventService()
        self._tasks = task_manager or TaskManager(event_service=self._events)
        self._policy = policy_manager or PolicyManager(task_manager=self._tasks)
        self._agents = agent_manager or AgentManagerService()

    def authorize(
        self,
        database: Database,
        task_id: UUID,
        request: AuthorizationRequest,
        *,
        correlation_id: UUID | None = None,
    ) -> AuthorizationResponse:
        task = self._policy.authorize_text_execution(database, task_id)
        now = datetime.now(UTC)
        execution_id, authorization_id = uuid4(), uuid4()
        operation_id = correlation_id or uuid4()
        health = self._adapter.check_health()
        if health.status is not ComponentStatus.AVAILABLE:
            raise ExecutionPolicyError("Local PI and Ollama are not both available")
        with database.session() as session:
            for expired in self._repository.expire_authorizations(session, task_id, now):
                expired.status = ExecutionStatus.FAILED.value
                expired.finished_at = now
                expired.error_code = "authorization_expired"
                self._emit(
                    session,
                    "execution.failed",
                    "policy_manager",
                    UUID(expired.correlation_id),
                    {"execution_id": expired.global_execution_id,
                     "global_task_id": expired.global_task_id,
                     "reason": "authorization_expired"},
                    causation_id=UUID(expired.authorized_event_id),
                )
            if self._repository.has_active_execution(session, task_id, now):
                raise ExecutionConflictError("Task already has an active authorization or execution")
            if self._repository.count_task_attempts(session, task_id) >= MAX_TASK_EXECUTIONS:
                raise ExecutionPolicyError("The single retry limit has been reached")
            task_record = self._tasks.get_task_in_session(session, task_id)
            if task_record.status is not TaskStatus.READY or not task_record.acceptance_criteria:
                raise ExecutionPolicyError("Task policy changed before authorization")
            if not task_record.description or len(task_record.description.encode("utf-8")) > 8_192:
                raise ExecutionPolicyError("Task source text is empty or exceeds the allowed size")
            try:
                bound_agent_id, bound_model_id, bound_profile_version = self._agents.consume_proposal_in_session(
                    session,
                    proposal_id=request.proposal_id,
                    task_id=task_id,
                    task_description=task_record.description or "",
                    task_type=request.scope,
                    requested_agent_id=request.agent_id,
                    effective_model_id=health.selected_model,
                    now=now,
                )
            except AgentPolicyError as exc:
                raise ExecutionPolicyError(str(exc)) from exc
            record = ExecutionRecord(
                global_execution_id=str(execution_id),
                authorization_id=str(authorization_id),
                global_task_id=str(task_id),
                operation_type="TEXT_ONLY",
                status=ExecutionStatus.AUTHORIZED.value,
                authorized_by_label=request.operator_label,
                authorization_confirmed=True,
                authorized_input_sha256=hashlib.sha256(task_record.description.encode("utf-8")).hexdigest(),
                authorized_at=now,
                expires_at=now + AUTHORIZATION_LIFETIME,
                authorization_consumed_at=None,
                created_at=now,
                correlation_id=str(operation_id),
                authorized_event_id="pending",
                started_event_id=None,
                succeeded_event_id=None,
                provider="ollama",
                model=health.selected_model,
                global_agent_id=str(bound_agent_id),
                global_proposal_id=str(request.proposal_id),
                agent_profile_version=bound_profile_version,
                started_at=None,
                finished_at=None,
                duration_ms=None,
                result_text=None,
                error_code=None,
            )
            self._repository.add_execution(session, record)
            authorized = self._emit(
                session,
                "execution.authorized",
                "policy_manager",
                operation_id,
                {
                    "execution_id": str(execution_id),
                    "global_task_id": str(task_id),
                    "global_agent_id": str(bound_agent_id),
                    "proposal_id": str(request.proposal_id),
                    "scope": "TEXT_ONLY",
                    "operator_identity_authenticated": False,
                },
            )
            record.authorized_event_id = str(authorized.event_id)
            session.flush()
            return AuthorizationResponse(
                execution_id=execution_id,
                authorization_id=authorization_id,
                task_id=task_id,
                scope="TEXT_ONLY",
                status=ExecutionStatus.AUTHORIZED,
                authorized_by_label=record.authorized_by_label,
                authorized_at=record.authorized_at,
                expires_at=record.expires_at,
            )

    def execute(
        self,
        database: Database,
        execution_id: UUID,
        request: TextExecutionRequest,
        *,
        workspace_context: WorkspaceContextResponse | None = None,
        development_criteria: tuple[str, ...] | None = None,
    ) -> ExecutionResponse:
        now = datetime.now(UTC)
        operation_id: UUID
        task_id: UUID
        expected_model: str
        input_text: str
        authorization_content_changed = False
        current_health = self._adapter.check_health()
        if current_health.status is not ComponentStatus.AVAILABLE:
            raise ExecutionPolicyError("Local PI + Ollama is unavailable before execution")
        with database.session() as session:
            record = self._repository.get_execution_for_update(session, execution_id)
            if record is None:
                raise ExecutionNotFoundError("Execution was not found")
            if record.status != ExecutionStatus.AUTHORIZED.value:
                raise ExecutionConflictError("Execution is not awaiting its one-time authorization")
            if (
                record.global_agent_id is None
                or record.global_proposal_id is None
                or record.agent_profile_version is None
            ):
                raise ExecutionPolicyError("Execution is not bound to a valid Agent Manager proposal")
            if current_health.selected_model != record.model:
                raise ExecutionPolicyError("Effective local model changed after authorization")
            try:
                self._agents.validate_execution_in_session(
                    session,
                    agent_id=UUID(record.global_agent_id),
                    expected_model_id=record.model,
                    expected_profile_version=record.agent_profile_version,
                )
            except AgentPolicyError as exc:
                raise ExecutionPolicyError(str(exc)) from exc
            if self._repository.count_task_attempts(session, UUID(record.global_task_id)) >= MAX_TASK_EXECUTIONS:
                raise ExecutionPolicyError("The single retry limit has been reached")
            task_record = self._tasks.get_task_in_session(session, UUID(record.global_task_id))
            input_text = task_record.description or ""
            if request.workspace_context_id is not None:
                if (
                    workspace_context is None
                    or workspace_context.global_context_id != request.workspace_context_id
                    or workspace_context.global_execution_id != execution_id
                    or workspace_context.global_task_id != UUID(record.global_task_id)
                ):
                    raise ExecutionPolicyError(
                        "Workspace context must be verified and linked to this execution and task"
                    )
            elif workspace_context is not None:
                raise ExecutionPolicyError("Unexpected workspace context was supplied")
            if hashlib.sha256(input_text.encode("utf-8")).hexdigest() != record.authorized_input_sha256:
                record.status = ExecutionStatus.FAILED.value
                record.finished_at = now
                record.error_code = "authorized_task_content_changed"
                self._emit(
                    session,
                    "execution.failed",
                    "execution_manager",
                    UUID(record.correlation_id),
                    {"execution_id": str(execution_id),
                     "global_task_id": record.global_task_id,
                     "error_code": record.error_code},
                    causation_id=UUID(record.authorized_event_id),
                )
                authorization_content_changed = True
            if authorization_content_changed:
                pass
            elif not self._repository.consume_authorization(session, execution_id, consumed_at=now):
                raise ExecutionConflictError("Authorization expired or was already consumed")

            if authorization_content_changed:
                task_id = UUID(record.global_task_id)
                operation_id = UUID(record.correlation_id)
                expected_model = record.model
            else:
                record = self._repository.get_execution_for_update(session, execution_id)
                assert record is not None
                task_id = UUID(record.global_task_id)
                expected_model = record.model
                operation_id = UUID(record.correlation_id)
                record.status = ExecutionStatus.RUNNING.value
                record.started_at = now
                self._tasks.transition_task_in_session(
                    session,
                    task_id,
                    TaskStatus.IN_PROGRESS,
                    correlation_id=operation_id,
                    causation_id=UUID(record.authorized_event_id),
                )
                started = self._emit(
                    session,
                    "execution.started",
                    "execution_manager",
                    operation_id,
                    {
                        "execution_id": str(execution_id),
                        "global_task_id": record.global_task_id,
                        "scope": record.operation_type,
                    },
                    causation_id=UUID(record.authorized_event_id),
                )
                record.started_event_id = str(started.event_id)

        if authorization_content_changed:
            raise ExecutionConflictError("Task text changed after authorization; request a new authorization")

        try:
            if development_criteria is not None:
                context_text = (
                    "\n\n".join(
                        f"FILE: {item.relative_path}\n{item.content}"
                        for item in workspace_context.files
                    )
                    if workspace_context is not None
                    else ""
                )
                result = self._adapter.run_development_proposal_task(
                    task_record.title,
                    input_text,
                    development_criteria,
                    context_text,
                )
            elif workspace_context is None:
                result = self._adapter.run_text_task(input_text)
            else:
                context_text = "\n\n".join(
                    f"FILE: {item.relative_path}\n{item.content}"
                    for item in workspace_context.files
                )
                result = self._adapter.run_text_task_with_context(input_text, context_text)
            if not isinstance(result, TextTaskResult):
                raise TypeError("adapter returned an invalid result contract")
        except Exception:
            failed_at = datetime.now(UTC)
            result = TextTaskResult(
                run_id=uuid4(),
                model_id=expected_model,
                started_at=now,
                finished_at=failed_at,
                duration_ms=max(0, int((failed_at - now).total_seconds() * 1_000)),
                status=ProbeStatus.FAILED,
                error_code=LocalAiErrorCode.PI_EXECUTION_ERROR,
            )
        finished = datetime.now(UTC)
        result_invalid = (
            result.status is ProbeStatus.SUCCEEDED
            and (
                not result.result
                or not result.result.strip()
                or len(result.result.encode("utf-8")) > 16_000
                or result.provider != "ollama"
                or result.model_id != expected_model
                or result.started_at.tzinfo is None
                or result.finished_at.tzinfo is None
                or result.finished_at < result.started_at
                or result.duration_ms > 600_000
            )
        )
        if result.status is not ProbeStatus.SUCCEEDED or result_invalid:
            with database.session() as session:
                record = self._require_execution(session, execution_id)
                if record.status != ExecutionStatus.RUNNING.value:
                    raise ExecutionConflictError("Execution state changed while the adapter was running")
                record.status = ExecutionStatus.FAILED.value
                record.finished_at = result.finished_at
                record.duration_ms = result.duration_ms
                record.error_code = (
                    result.error_code.value if result.error_code else
                    "adapter_identity_mismatch" if result.provider != "ollama" or result.model_id != record.model else
                    "invalid_result"
                )
                self._emit(
                    session,
                    "execution.failed",
                    "execution_manager",
                    operation_id,
                    {
                        "execution_id": str(execution_id),
                        "global_task_id": str(task_id),
                        "error_code": record.error_code,
                    },
                    causation_id=UUID(record.started_event_id),
                )
                return self._response(record)

        result_text = result.result.strip()
        encoded = result_text.encode("utf-8")
        result_hash = hashlib.sha256(encoded).hexdigest()
        checks = (
            "result_non_empty",
            "result_size_within_limit",
            "task_execution_link_valid",
            "sha256_matches",
        )
        if workspace_context is not None:
            checks += ("workspace_context_link_valid", "workspace_context_sha256_verified")

        try:
            with database.session() as session:
                record = self._require_execution(session, execution_id)
                if record.status != ExecutionStatus.RUNNING.value:
                    raise ExecutionConflictError("Execution state changed while the adapter was running")
                record.result_text = result_text
                record.finished_at = result.finished_at if result.finished_at <= finished else finished
                record.duration_ms = result.duration_ms
                evidence = EvidenceRecord(
                    global_evidence_id=str(uuid4()),
                    global_execution_id=str(execution_id),
                    global_task_id=record.global_task_id,
                    operation_type=record.operation_type,
                    provider=result.provider,
                    model=result.model_id,
                    started_at=result.started_at,
                    finished_at=record.finished_at,
                    duration_ms=result.duration_ms,
                    execution_status=ExecutionStatus.AWAITING_REVIEW.value,
                    result_sha256=result_hash,
                    contract_version="execution-v1",
                    validation_passed=True,
                    validation_checks=list(checks),
                    workspace_context_id=(
                        str(workspace_context.global_context_id)
                        if workspace_context is not None
                        else None
                    ),
                    workspace_context_sha256=(
                        workspace_context.context_sha256
                        if workspace_context is not None
                        else None
                    ),
                    created_at=finished,
                )
                self._repository.add_evidence(session, evidence)
                record.status = ExecutionStatus.AWAITING_REVIEW.value
                self._validate_integrity(record, evidence)
                succeeded = self._emit(
                    session,
                    "execution.succeeded",
                    "execution_manager",
                    operation_id,
                    {
                        "execution_id": str(execution_id),
                        "global_task_id": record.global_task_id,
                        "evidence_id": evidence.global_evidence_id,
                        "result_sha256": result_hash,
                        "validation_passed": True,
                        "workspace_context_id": (
                            str(workspace_context.global_context_id)
                            if workspace_context is not None
                            else None
                        ),
                        "workspace_context_sha256": (
                            workspace_context.context_sha256
                            if workspace_context is not None
                            else None
                        ),
                    },
                    causation_id=UUID(record.started_event_id),
                )
                record.succeeded_event_id = str(succeeded.event_id)
                return self._response(record, evidence=evidence)
        except Exception as exc:
            try:
                with database.session() as session:
                    record = self._require_execution(session, execution_id)
                    if record.status != ExecutionStatus.RUNNING.value:
                        raise ExecutionConflictError("Execution state changed during evidence persistence") from exc
                    record.status = ExecutionStatus.FAILED.value
                    record.finished_at = finished
                    record.duration_ms = result.duration_ms
                    record.result_text = None
                    record.error_code = "evidence_persistence_error"
                    self._emit(
                        session,
                        "execution.failed",
                        "execution_manager",
                        operation_id,
                        {
                            "execution_id": str(execution_id),
                            "global_task_id": str(task_id),
                            "error_code": record.error_code,
                        },
                        causation_id=UUID(record.started_event_id),
                    )
                    return self._response(record)
            except ExecutionConflictError:
                raise
            except Exception as persistence_exc:
                raise ExecutionValidationError(
                    "Result could not be persisted; execution remains unavailable for review"
                ) from persistence_exc

    def review(
        self,
        database: Database,
        execution_id: UUID,
        request: HumanReviewRequest,
    ) -> ExecutionResponse:
        now = datetime.now(UTC)
        with database.session() as session:
            record = self._repository.get_execution(session, execution_id)
            if record is None:
                raise ExecutionNotFoundError("Execution was not found")
            if record.status != ExecutionStatus.AWAITING_REVIEW.value or record.evidence is None:
                raise ExecutionConflictError("Only validated executions awaiting review may be reviewed")
            self._validate_integrity(record, record.evidence)
            review_id = uuid4()
            record.review = ReviewRecord(
                global_review_id=str(review_id),
                global_execution_id=str(execution_id),
                decision=request.decision.value,
                reviewer_label=request.reviewer_label,
                reviewer_identity_authenticated=False,
                reviewed_at=now,
                note=request.note,
                completion_summary=request.completion_summary,
                acceptance_criteria_satisfied=request.acceptance_criteria_satisfied,
            )
            record.status = (
                ExecutionStatus.ACCEPTED.value
                if request.decision is ReviewDecision.ACCEPT
                else ExecutionStatus.REJECTED.value
            )
            session.flush()
            reviewed = self._emit(
                session,
                "execution.reviewed",
                "execution_manager",
                UUID(record.correlation_id),
                {
                    "execution_id": str(execution_id),
                    "global_task_id": record.global_task_id,
                    "decision": request.decision.value,
                    "reviewer_identity_authenticated": False,
                    "evidence_id": record.evidence.global_evidence_id,
                },
                causation_id=UUID(record.succeeded_event_id),
            )
            if request.decision is ReviewDecision.ACCEPT:
                # The review declaration is explicit, while Task Manager remains canonical.
                self._tasks.complete_task_in_session(
                    session,
                    UUID(record.global_task_id),
                    TaskCompletion(
                        completion_summary=request.completion_summary or "",
                        acceptance_criteria_satisfied=True,
                    ),
                    correlation_id=UUID(record.correlation_id),
                    causation_id=reviewed.event_id,
                )
                event_name = "execution.accepted"
            else:
                self._tasks.transition_task_in_session(
                    session,
                    UUID(record.global_task_id),
                    TaskStatus.BLOCKED,
                    correlation_id=UUID(record.correlation_id),
                    causation_id=reviewed.event_id,
                )
                event_name = "execution.rejected"
            self._emit(
                session,
                event_name,
                "execution_manager",
                UUID(record.correlation_id),
                {
                    "execution_id": str(execution_id),
                    "global_task_id": record.global_task_id,
                    "review_id": str(review_id),
                    "decision": request.decision.value,
                },
                causation_id=reviewed.event_id,
            )
            return self._response(record)

    def get_execution(self, database: Database, execution_id: UUID) -> ExecutionResponse:
        with database.session() as session:
            record = self._require_execution(session, execution_id, eager=True)
            if record.evidence is not None:
                self._validate_integrity(record, record.evidence)
            return self._response(record)

    def verify_workspace_authorization(
        self,
        database: Database,
        execution_id: UUID,
        task_id: UUID,
    ) -> ExecutionResponse:
        """Verify an unconsumed execution authorization before reading workspace files."""
        with database.session() as session:
            record = self._require_execution(session, execution_id, eager=True)
            if (
                record.status != ExecutionStatus.AUTHORIZED.value
                or record.authorization_consumed_at is not None
                or record.expires_at <= datetime.now(UTC)
            ):
                raise ExecutionConflictError(
                    "Workspace context requires an active, unconsumed execution authorization"
                )
            if record.global_task_id != str(task_id):
                raise ExecutionPolicyError("Execution authorization belongs to a different task")
            return self._response(record)

    def list_task_executions(
        self, database: Database, task_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> ExecutionPage:
        if limit < 1 or limit > 100 or offset < 0 or offset > 100_000:
            raise ValueError("pagination is outside the allowed range")
        self._tasks.get_task(database, task_id)
        with database.session() as session:
            records, total = self._repository.list_task_executions(session, task_id, limit, offset)
            for record in records:
                if record.evidence is not None:
                    self._validate_integrity(record, record.evidence)
            return ExecutionPage(
                items=tuple(self._response(record) for record in records),
                total=total,
                limit=limit,
                offset=offset,
            )

    def _emit(
        self,
        session: Session,
        event_type: str,
        source: str,
        correlation_id: UUID,
        payload: dict[str, object],
        *,
        causation_id: UUID | None = None,
    ):
        return self._events.record(
            session,
            EventCreate(
                event_type=event_type,
                source_module=source,
                correlation_id=correlation_id,
                causation_id=causation_id,
                payload=payload,
            ),
        )

    def _require_execution(self, session: Session, execution_id: UUID, *, eager=False):
        record = (
            self._repository.get_execution(session, execution_id)
            if eager else self._repository.get_execution_for_update(session, execution_id)
        )
        if record is None:
            raise ExecutionNotFoundError("Execution was not found")
        return record

    @staticmethod
    def _validate_integrity(record: ExecutionRecord, evidence: EvidenceRecord) -> None:
        review = record.review
        review_inconsistent = (
            (record.status == ExecutionStatus.AWAITING_REVIEW.value and review is not None)
            or (record.status == ExecutionStatus.ACCEPTED.value and
                (review is None or review.decision != ReviewDecision.ACCEPT.value))
            or (record.status == ExecutionStatus.REJECTED.value and
                (review is None or review.decision != ReviewDecision.REJECT.value))
        )
        if (not record.result_text or len(record.result_text.encode("utf-8")) > 16_000
                or evidence.global_execution_id != record.global_execution_id
                or evidence.global_task_id != record.global_task_id
                or evidence.provider != record.provider
                or evidence.model != record.model
                or evidence.execution_status not in {
                    ExecutionStatus.AWAITING_REVIEW.value,
                    ExecutionStatus.ACCEPTED.value,
                    ExecutionStatus.REJECTED.value,
                }
                or not evidence.validation_passed
                or evidence.contract_version != "execution-v1"
                or ((evidence.workspace_context_id is None)
                    != (evidence.workspace_context_sha256 is None))
                or record.started_at is None
                or record.finished_at is None
                or review_inconsistent
                or hashlib.sha256(record.result_text.encode("utf-8")).hexdigest() != evidence.result_sha256):
            raise ExecutionValidationError("Execution evidence failed structural integrity validation")

    @staticmethod
    def _evidence_response(evidence: EvidenceRecord | None):
        if evidence is None:
            return None
        return EvidenceResponse(
            evidence_id=UUID(evidence.global_evidence_id),
            execution_id=UUID(evidence.global_execution_id),
            task_id=UUID(evidence.global_task_id),
            operation_type="TEXT_ONLY",
            provider="ollama",
            model=evidence.model,
            started_at=evidence.started_at,
            finished_at=evidence.finished_at,
            duration_ms=evidence.duration_ms,
            execution_status=ExecutionStatus(evidence.execution_status),
            result_sha256=evidence.result_sha256,
            contract_version="execution-v1",
            validation_passed=evidence.validation_passed,
            validation_checks=tuple(evidence.validation_checks),
            workspace_context_id=(
                UUID(evidence.workspace_context_id)
                if evidence.workspace_context_id is not None
                else None
            ),
            workspace_context_sha256=evidence.workspace_context_sha256,
        )

    def _response(self, record: ExecutionRecord, *, evidence=None) -> ExecutionResponse:
        evidence = evidence or record.evidence
        review = record.review
        return ExecutionResponse(
            execution_id=UUID(record.global_execution_id),
            authorization_id=UUID(record.authorization_id),
            task_id=UUID(record.global_task_id),
            agent_id=UUID(record.global_agent_id) if record.global_agent_id else None,
            proposal_id=UUID(record.global_proposal_id) if record.global_proposal_id else None,
            status=ExecutionStatus(record.status),
            operation_type="TEXT_ONLY",
            provider="ollama",
            model=record.model,
            authorized_by_label=record.authorized_by_label,
            authorized_at=record.authorized_at,
            started_at=record.started_at,
            finished_at=record.finished_at,
            duration_ms=record.duration_ms,
            result=record.result_text,
            error_code=record.error_code,
            evidence=self._evidence_response(evidence),
            review=(
                ReviewResponse(
                    review_id=UUID(review.global_review_id),
                    execution_id=UUID(review.global_execution_id),
                    decision=ReviewDecision(review.decision),
                    reviewer_label=review.reviewer_label,
                    reviewed_at=review.reviewed_at,
                    note=review.note,
                    completion_summary=review.completion_summary,
                    acceptance_criteria_satisfied=review.acceptance_criteria_satisfied,
                ) if review is not None else None
            ),
        )
