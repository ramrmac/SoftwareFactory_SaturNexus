"""Public interface for Saturn Nexus Workspace Change Manager."""

from app.modules.workspace_change_manager.contracts import (
    ChangeOperationDiffResponse,
    ChangeOperationInput,
    ChangeOperationResponse,
    ChangeOperationType,
    ChangeProposalStatus,
    ChangeReviewDecision,
    ChangeReviewResponse,
    MAX_FILE_BYTES,
    MAX_FILES_PER_PROPOSAL,
    MAX_PROPOSAL_BYTES,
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
from app.modules.workspace_change_manager.service import WorkspaceChangeManager

__all__ = [
    "ChangeOperationDiffResponse",
    "ChangeOperationInput",
    "ChangeOperationResponse",
    "ChangeOperationType",
    "ChangeProposalStatus",
    "ChangeReviewDecision",
    "ChangeReviewResponse",
    "MAX_FILE_BYTES",
    "MAX_FILES_PER_PROPOSAL",
    "MAX_PROPOSAL_BYTES",
    "WorkspaceChangeAccessError",
    "WorkspaceChangeApplyRequest",
    "WorkspaceChangeConflictError",
    "WorkspaceChangeDiffResponse",
    "WorkspaceChangeError",
    "WorkspaceChangeManager",
    "WorkspaceChangeNotFoundError",
    "WorkspaceChangeProposalCreate",
    "WorkspaceChangeProposalPage",
    "WorkspaceChangeProposalResponse",
    "WorkspaceChangeReviewRequest",
    "WorkspaceChangeValidationError",
]
