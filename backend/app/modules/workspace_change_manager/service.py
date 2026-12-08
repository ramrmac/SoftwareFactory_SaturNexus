"""Transactional Workspace Change Manager with human review and verified application."""

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.infrastructure.persistence.database import Database
from app.modules.event_system.contracts import EventCreate
from app.modules.event_system.service import EventService
from app.modules.project_manager.contracts import ProjectStatus
from app.modules.project_manager.exceptions import ProjectNotFoundError
from app.modules.project_manager.service import ProjectManager
from app.modules.workspace_change_manager.contracts import (
    ChangeOperationDiffResponse,
    ChangeOperationResponse,
    ChangeOperationType,
    ChangeProposalStatus,
    ChangeReviewDecision,
    ChangeReviewResponse,
    WorkspaceChangeApplyRequest,
    WorkspaceChangeDiffResponse,
    WorkspaceChangeProposalCreate,
    WorkspaceChangeProposalPage,
    WorkspaceChangeProposalResponse,
    WorkspaceChangeReviewRequest,
)
from app.modules.workspace_change_manager.exceptions import (
    WorkspaceChangeAccessError,
    WorkspaceChangeConflictError,
    WorkspaceChangeError,
    WorkspaceChangeNotFoundError,
    WorkspaceChangeValidationError,
)
from app.modules.workspace_change_manager.filesystem import (
    build_unified_diff,
    ensure_safe_parent_directories,
    read_utf8_text_file,
    resolve_safe_target,
    sha256_bytes,
    write_bytes_same_volume,
)
from app.modules.workspace_change_manager.models import (
    WorkspaceChangeOperationRecord,
    WorkspaceChangeProposalRecord,
    WorkspaceChangeReviewRecord,
)
from app.modules.workspace_change_manager.repository import WorkspaceChangeRepository
from app.modules.workspace_change_manager.storage import ChangeEvidenceStorage
from app.modules.workspace_manager.contracts import WorkspaceResponse, WorkspaceValidationStatus
from app.modules.workspace_manager.exceptions import WorkspaceNotFoundError
from app.modules.workspace_manager.service import WorkspaceManager


class WorkspaceChangeManager:
    """Proposes, reviews, and safely applies bounded UTF-8 file changes."""

    def __init__(
        self,
        *,
        repository: WorkspaceChangeRepository | None = None,
        event_service: EventService | None = None,
        project_manager: ProjectManager | None = None,
        workspace_manager: WorkspaceManager | None = None,
        storage: ChangeEvidenceStorage | None = None,
    ) -> None:
        self._repository = repository or WorkspaceChangeRepository()
        self._events = event_service or EventService()
        self._projects = project_manager or ProjectManager()
        self._workspaces = workspace_manager or WorkspaceManager()
        self._storage = storage or ChangeEvidenceStorage()

    def propose_changes(
        self,
        database: Database,
        request: WorkspaceChangeProposalCreate,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceChangeProposalResponse:
        workspace = self._require_active_workspace(
            database,
            project_id=request.global_project_id,
            workspace_id=request.global_workspace_id,
        )

        change_id = uuid4()
        now = datetime.now(UTC)
        operation_id = correlation_id or uuid4()

        seen_paths: set[str] = set()
        prepared_ops: list[dict] = []
        total_proposed_bytes = 0

        for idx, op in enumerate(request.operations):
            normalized_rel, target_path, exists = resolve_safe_target(
                workspace.declared_path,
                op.relative_path,
                allow_missing_parents=op.operation_type is ChangeOperationType.CREATE,
            )
            if normalized_rel in seen_paths:
                raise WorkspaceChangeValidationError(
                    f"Duplicate relative path in proposal: {normalized_rel}"
                )
            seen_paths.add(normalized_rel)

            if op.operation_type is ChangeOperationType.CREATE:
                if exists:
                    raise WorkspaceChangeValidationError(
                        f"CREATE target already exists: {normalized_rel}"
                    )
                original_text: str | None = None
                original_bytes: bytes | None = None
                original_sha256: str | None = None
                original_size_bytes: int | None = None
            else:
                if not exists:
                    raise WorkspaceChangeValidationError(
                        f"UPDATE target does not exist: {normalized_rel}"
                    )
                original_text, original_bytes, original_sha256 = read_utf8_text_file(target_path)
                original_size_bytes = len(original_bytes)

            proposed_bytes = op.proposed_content.encode("utf-8")
            proposed_sha256 = sha256_bytes(proposed_bytes)
            proposed_size_bytes = len(proposed_bytes)
            total_proposed_bytes += proposed_size_bytes
            diff_text = build_unified_diff(normalized_rel, original_text, op.proposed_content)

            prepared_ops.append(
                {
                    "order": idx,
                    "operation_type": op.operation_type.value,
                    "relative_path": normalized_rel,
                    "original_bytes": original_bytes,
                    "original_sha256": original_sha256,
                    "original_size_bytes": original_size_bytes,
                    "proposed_bytes": proposed_bytes,
                    "proposed_sha256": proposed_sha256,
                    "proposed_size_bytes": proposed_size_bytes,
                    "diff_text": diff_text,
                }
            )

        proposal_sha256 = self._compute_proposal_sha256(
            project_id=request.global_project_id,
            workspace_id=request.global_workspace_id,
            operations=prepared_ops,
        )

        proposal_dir = self._storage.resolve_proposal_dir(database, change_id)
        op_records: list[WorkspaceChangeOperationRecord] = []
        for item in prepared_ops:
            orig_art, prop_art, diff_art = self._storage.write_operation_artifacts(
                proposal_dir,
                order=item["order"],
                original_bytes=item["original_bytes"],
                proposed_bytes=item["proposed_bytes"],
                diff_text=item["diff_text"],
            )
            op_records.append(
                WorkspaceChangeOperationRecord(
                    global_change_id=str(change_id),
                    operation_order=item["order"],
                    operation_type=item["operation_type"],
                    relative_path=item["relative_path"],
                    original_sha256=item["original_sha256"],
                    proposed_sha256=item["proposed_sha256"],
                    applied_sha256=None,
                    original_size_bytes=item["original_size_bytes"],
                    proposed_size_bytes=item["proposed_size_bytes"],
                    diff_artifact_path=diff_art,
                    original_artifact_path=orig_art,
                    proposed_artifact_path=prop_art,
                )
            )

        with database.session() as session:
            proposal_row = WorkspaceChangeProposalRecord(
                global_change_id=str(change_id),
                global_project_id=str(request.global_project_id),
                global_workspace_id=str(request.global_workspace_id),
                title=request.title,
                summary=request.summary,
                status=ChangeProposalStatus.PENDING_REVIEW.value,
                proposal_sha256=proposal_sha256,
                total_files=len(op_records),
                total_proposed_bytes=total_proposed_bytes,
                evidence_dir=str(proposal_dir),
                error_detail=None,
                recovery_status=None,
                created_at=now,
                updated_at=now,
                applied_at=None,
            )
            self._repository.add_proposal(session, proposal_row)
            session.flush()
            for op_row in op_records:
                self._repository.add_operation(session, op_row)
            session.flush()

            self._emit(
                session,
                "workspace.change.proposed",
                operation_id,
                {
                    "global_change_id": str(change_id),
                    "global_project_id": str(request.global_project_id),
                    "global_workspace_id": str(request.global_workspace_id),
                    "proposal_sha256": proposal_sha256,
                    "total_files": len(op_records),
                },
            )
            loaded = self._repository.get_proposal(session, change_id)
            assert loaded is not None
            return self._to_response(loaded)

    def get_proposal(self, database: Database, change_id: UUID) -> WorkspaceChangeProposalResponse:
        with database.session() as session:
            row = self._repository.get_proposal(session, change_id)
            if row is None:
                raise WorkspaceChangeNotFoundError(f"Change proposal '{change_id}' not found")
            return self._to_response(row)

    def list_proposals(
        self,
        database: Database,
        *,
        project_id: UUID | None = None,
        workspace_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> WorkspaceChangeProposalPage:
        with database.session() as session:
            rows, total = self._repository.list_proposals(
                session,
                project_id=project_id,
                workspace_id=workspace_id,
                limit=limit,
                offset=offset,
            )
            return WorkspaceChangeProposalPage(
                items=tuple(self._to_response(row) for row in rows),
                total=total,
                limit=limit,
                offset=offset,
            )

    def get_diff(self, database: Database, change_id: UUID) -> WorkspaceChangeDiffResponse:
        with database.session() as session:
            row = self._repository.get_proposal(session, change_id)
            if row is None:
                raise WorkspaceChangeNotFoundError(f"Change proposal '{change_id}' not found")
            items = tuple(
                ChangeOperationDiffResponse(
                    operation_order=op.operation_order,
                    operation_type=ChangeOperationType(op.operation_type),
                    relative_path=op.relative_path,
                    original_sha256=op.original_sha256,
                    proposed_sha256=op.proposed_sha256,
                    diff_text=Path(op.diff_artifact_path).read_text(encoding="utf-8"),
                )
                for op in row.operations
            )
            return WorkspaceChangeDiffResponse(
                global_change_id=UUID(row.global_change_id),
                proposal_sha256=row.proposal_sha256,
                items=items,
            )

    def review_proposal(
        self,
        database: Database,
        change_id: UUID,
        request: WorkspaceChangeReviewRequest,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceChangeProposalResponse:
        if request.actor_type != "operator":
            raise WorkspaceChangeAccessError(
                "Only an explicit human operator may review workspace change proposals"
            )
        now = datetime.now(UTC)
        operation_id = correlation_id or uuid4()

        with database.session() as session:
            row = self._repository.get_proposal(session, change_id)
            if row is None:
                raise WorkspaceChangeNotFoundError(f"Change proposal '{change_id}' not found")
            if row.status != ChangeProposalStatus.PENDING_REVIEW.value:
                raise WorkspaceChangeConflictError(
                    f"Proposal in status '{row.status}' cannot be reviewed"
                )
            if request.reviewed_proposal_sha256 != row.proposal_sha256:
                raise WorkspaceChangeConflictError(
                    "Reviewed proposal SHA-256 does not match current proposal content"
                )

            next_status = (
                ChangeProposalStatus.APPROVED.value
                if request.decision is ChangeReviewDecision.APPROVE
                else ChangeProposalStatus.REJECTED.value
            )
            row.status = next_status
            row.updated_at = now
            review_row = WorkspaceChangeReviewRecord(
                global_change_id=row.global_change_id,
                decision=request.decision.value,
                reviewer_label=request.reviewer_label,
                reviewed_proposal_sha256=request.reviewed_proposal_sha256,
                note=request.note,
                reviewed_at=now,
            )
            self._repository.add_review(session, review_row)
            session.flush()

            event_type = (
                "workspace.change.approved"
                if request.decision is ChangeReviewDecision.APPROVE
                else "workspace.change.rejected"
            )
            self._emit(
                session,
                event_type,
                operation_id,
                {
                    "global_change_id": row.global_change_id,
                    "global_project_id": row.global_project_id,
                    "global_workspace_id": row.global_workspace_id,
                    "proposal_sha256": row.proposal_sha256,
                    "decision": request.decision.value,
                },
            )
            loaded = self._repository.get_proposal(session, change_id)
            assert loaded is not None
            return self._to_response(loaded)

    def apply_proposal(
        self,
        database: Database,
        change_id: UUID,
        request: WorkspaceChangeApplyRequest,
        *,
        correlation_id: UUID | None = None,
    ) -> WorkspaceChangeProposalResponse:
        operation_id = correlation_id or uuid4()

        # Phase 1: Validate approval, binding, project/workspace, and target integrity.
        with database.session() as session:
            row = self._repository.get_proposal(session, change_id)
            if row is None:
                raise WorkspaceChangeNotFoundError(f"Change proposal '{change_id}' not found")
            if row.status != ChangeProposalStatus.APPROVED.value:
                raise WorkspaceChangeConflictError(
                    f"Only APPROVED proposals may be applied (current status: {row.status})"
                )
            if row.review is None or row.review.decision != ChangeReviewDecision.APPROVE.value:
                raise WorkspaceChangeConflictError("Proposal lacks a valid human approval record")
            if (
                request.expected_proposal_sha256 != row.proposal_sha256
                or row.review.reviewed_proposal_sha256 != row.proposal_sha256
            ):
                raise WorkspaceChangeConflictError(
                    "Proposal content hash no longer matches the approved review hash"
                )
            project_id = UUID(row.global_project_id)
            workspace_id = UUID(row.global_workspace_id)
            proposal_dir = Path(row.evidence_dir)
            ops_snapshot = [
                {
                    "operation_order": op.operation_order,
                    "operation_type": ChangeOperationType(op.operation_type),
                    "relative_path": op.relative_path,
                    "original_sha256": op.original_sha256,
                    "proposed_sha256": op.proposed_sha256,
                    "proposed_artifact_path": Path(op.proposed_artifact_path),
                }
                for op in row.operations
            ]

        workspace = self._require_active_workspace(
            database,
            project_id=project_id,
            workspace_id=workspace_id,
        )

        # Phase 2: Re-verify paths, non-existence for CREATE, original SHA-256 for UPDATE.
        stale_reasons: list[str] = []
        apply_plan: list[dict] = []
        for op in ops_snapshot:
            normalized_rel, target_path, exists = resolve_safe_target(
                workspace.declared_path,
                op["relative_path"],
                allow_missing_parents=op["operation_type"] is ChangeOperationType.CREATE,
            )
            if op["operation_type"] is ChangeOperationType.CREATE:
                if exists:
                    stale_reasons.append(f"CREATE collision: '{normalized_rel}' now exists")
                original_bytes: bytes | None = None
            else:
                if not exists:
                    stale_reasons.append(f"UPDATE target missing: '{normalized_rel}'")
                    original_bytes = None
                else:
                    _, original_bytes, current_sha = read_utf8_text_file(target_path)
                    if current_sha != op["original_sha256"]:
                        stale_reasons.append(
                            f"UPDATE hash mismatch for '{normalized_rel}'"
                        )

            proposed_bytes = op["proposed_artifact_path"].read_bytes()
            if sha256_bytes(proposed_bytes) != op["proposed_sha256"]:
                raise WorkspaceChangeConflictError(
                    f"Stored proposed artifact hash mismatch for '{normalized_rel}'"
                )

            apply_plan.append(
                {
                    **op,
                    "target_path": target_path,
                    "original_bytes": original_bytes,
                    "proposed_bytes": proposed_bytes,
                }
            )

        if stale_reasons:
            now = datetime.now(UTC)
            with database.session() as session:
                row = self._repository.get_proposal(session, change_id)
                assert row is not None
                row.status = ChangeProposalStatus.STALE.value
                row.error_detail = "; ".join(stale_reasons)
                row.updated_at = now
                session.flush()
                self._emit(
                    session,
                    "workspace.change.stale",
                    operation_id,
                    {
                        "global_change_id": row.global_change_id,
                        "global_project_id": row.global_project_id,
                        "global_workspace_id": row.global_workspace_id,
                        "reasons": stale_reasons,
                    },
                )
            raise WorkspaceChangeConflictError(
                f"Proposal is STALE and cannot be applied: {'; '.join(stale_reasons)}"
            )

        # Phase 3: Transition APPROVED -> APPLYING and create recovery backups.
        now = datetime.now(UTC)
        with database.session() as session:
            row = self._repository.get_proposal(session, change_id)
            assert row is not None
            row.status = ChangeProposalStatus.APPLYING.value
            row.updated_at = now
            session.flush()
            self._emit(
                session,
                "workspace.change.applying",
                operation_id,
                {
                    "global_change_id": row.global_change_id,
                    "global_project_id": row.global_project_id,
                    "global_workspace_id": row.global_workspace_id,
                },
            )

        for item in apply_plan:
            if item["original_bytes"] is not None:
                self._storage.write_recovery_backup(
                    proposal_dir,
                    order=item["operation_order"],
                    original_bytes=item["original_bytes"],
                )

        # Phase 4: Controlled write + post-write hash verification + rollback on failure.
        applied_items: list[dict] = []
        created_directories: list[Path] = []
        try:
            for item in apply_plan:
                if item["operation_type"] is ChangeOperationType.CREATE:
                    created_directories.extend(
                        ensure_safe_parent_directories(
                            workspace.declared_path,
                            item["relative_path"],
                        )
                    )
                    # Re-resolve after directory creation so a path component
                    # introduced or changed between planning and writing is
                    # rejected before the atomic file replacement.
                    _, verified_target, verified_exists = resolve_safe_target(
                        workspace.declared_path,
                        item["relative_path"],
                        allow_missing_parents=False,
                    )
                    if verified_exists:
                        raise WorkspaceChangeConflictError(
                            f"CREATE target appeared during application: '{item['relative_path']}'"
                        )
                    item["target_path"] = verified_target
                write_bytes_same_volume(item["target_path"], item["proposed_bytes"])
                applied_items.append(item)

            for item in apply_plan:
                _, written_bytes, written_sha = read_utf8_text_file(item["target_path"])
                if written_sha != item["proposed_sha256"] or written_bytes != item["proposed_bytes"]:
                    raise WorkspaceChangeError(
                        f"Post-apply hash verification failed for '{item['relative_path']}'"
                    )
        except Exception as exc:
            recovery_status = self._rollback_applied_items(
                applied_items,
                created_directories=created_directories,
            )
            failed_at = datetime.now(UTC)
            with database.session() as session:
                row = self._repository.get_proposal(session, change_id)
                assert row is not None
                row.status = ChangeProposalStatus.FAILED.value
                row.error_detail = str(exc)
                row.recovery_status = recovery_status
                row.updated_at = failed_at
                session.flush()
                self._emit(
                    session,
                    "workspace.change.failed",
                    operation_id,
                    {
                        "global_change_id": row.global_change_id,
                        "global_project_id": row.global_project_id,
                        "global_workspace_id": row.global_workspace_id,
                        "recovery_status": recovery_status,
                    },
                )
            raise WorkspaceChangeError(
                f"Workspace change application failed ({recovery_status}): {exc}"
            ) from exc

        # Phase 5: Mark APPLIED only after all operations succeeded and verified.
        applied_at = datetime.now(UTC)
        with database.session() as session:
            row = self._repository.get_proposal(session, change_id)
            assert row is not None
            for op_row in row.operations:
                op_row.applied_sha256 = op_row.proposed_sha256
            row.status = ChangeProposalStatus.APPLIED.value
            row.recovery_status = "NOT_NEEDED"
            row.error_detail = None
            row.applied_at = applied_at
            row.updated_at = applied_at
            session.flush()
            self._emit(
                session,
                "workspace.change.applied",
                operation_id,
                {
                    "global_change_id": row.global_change_id,
                    "global_project_id": row.global_project_id,
                    "global_workspace_id": row.global_workspace_id,
                    "proposal_sha256": row.proposal_sha256,
                },
            )
            loaded = self._repository.get_proposal(session, change_id)
            assert loaded is not None
            return self._to_response(loaded)

    def _rollback_applied_items(
        self,
        applied_items: list[dict],
        *,
        created_directories: list[Path] | None = None,
    ) -> str:
        all_verified = True
        for item in reversed(applied_items):
            target_path: Path = item["target_path"]
            try:
                if item["operation_type"] is ChangeOperationType.CREATE:
                    if target_path.exists():
                        target_path.unlink()
                    if target_path.exists():
                        all_verified = False
                else:
                    original_bytes: bytes = item["original_bytes"]
                    write_bytes_same_volume(target_path, original_bytes)
                    _, _, restored_sha = read_utf8_text_file(target_path)
                    if restored_sha != item["original_sha256"]:
                        all_verified = False
            except Exception:
                all_verified = False
        for directory in reversed(created_directories or []):
            try:
                directory.rmdir()
            except OSError:
                # A directory may contain a file from an operation that was
                # not applied by this transaction, or may have been changed
                # concurrently.  Keep it and report recovery as unverified.
                all_verified = False
        return "RESTORED_VERIFIED" if all_verified else "RECOVERY_FAILED"

    def _require_active_workspace(
        self,
        database: Database,
        *,
        project_id: UUID,
        workspace_id: UUID,
    ) -> WorkspaceResponse:
        try:
            project = self._projects.get_project(database, project_id)
        except ProjectNotFoundError as exc:
            raise WorkspaceChangeNotFoundError(str(exc)) from exc
        if project.status is not ProjectStatus.ACTIVE:
            raise WorkspaceChangeAccessError("Archived projects cannot modify workspaces")

        try:
            workspace = self._workspaces.get_workspace(database, workspace_id)
        except WorkspaceNotFoundError as exc:
            raise WorkspaceChangeNotFoundError(str(exc)) from exc

        if workspace.global_project_id != project_id:
            raise WorkspaceChangeAccessError("Workspace and project do not match")
        if workspace.validation_status is not WorkspaceValidationStatus.VALID or not workspace.declared_path:
            raise WorkspaceChangeAccessError("Workspace must be validated before proposing changes")
        if not workspace.enabled:
            raise WorkspaceChangeAccessError("Workspace must be enabled before proposing changes")
        return workspace

    @staticmethod
    def _compute_proposal_sha256(
        *,
        project_id: UUID,
        workspace_id: UUID,
        operations: list[dict],
    ) -> str:
        canonical = {
            "global_project_id": str(project_id),
            "global_workspace_id": str(workspace_id),
            "operations": [
                {
                    "order": item["order"],
                    "operation_type": item["operation_type"],
                    "relative_path": item["relative_path"],
                    "original_sha256": item["original_sha256"],
                    "proposed_sha256": item["proposed_sha256"],
                }
                for item in operations
            ],
        }
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _to_response(row: WorkspaceChangeProposalRecord) -> WorkspaceChangeProposalResponse:
        return WorkspaceChangeProposalResponse(
            global_change_id=UUID(row.global_change_id),
            global_project_id=UUID(row.global_project_id),
            global_workspace_id=UUID(row.global_workspace_id),
            title=row.title,
            summary=row.summary,
            status=ChangeProposalStatus(row.status),
            proposal_sha256=row.proposal_sha256,
            total_files=row.total_files,
            total_proposed_bytes=row.total_proposed_bytes,
            error_detail=row.error_detail,
            recovery_status=row.recovery_status,
            created_at=row.created_at,
            updated_at=row.updated_at,
            applied_at=row.applied_at,
            operations=tuple(ChangeOperationResponse.model_validate(op) for op in row.operations),
            review=ChangeReviewResponse.model_validate(row.review) if row.review is not None else None,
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
                source_module="workspace_change_manager",
                correlation_id=correlation_id,
                payload=payload,
            ),
        )
