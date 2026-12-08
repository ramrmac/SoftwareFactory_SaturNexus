"""Isolated artifact and recovery backup storage outside project workspaces."""

from pathlib import Path
from uuid import UUID

from app.core.config import PROJECT_ROOT
from app.infrastructure.persistence.database import Database


class ChangeEvidenceStorage:
    """Stores original, proposed, diff, and recovery artifacts outside project workspaces."""

    def __init__(self, root_dir: Path | None = None) -> None:
        self._explicit_root = root_dir

    def resolve_proposal_dir(self, database: Database, change_id: UUID) -> Path:
        if self._explicit_root is not None:
            base = self._explicit_root
        elif database.path != ":memory:":
            base = Path(database.path).resolve().parent / "change_evidence"
        else:
            base = PROJECT_ROOT / "data" / "change_evidence"
        proposal_dir = base / str(change_id)
        proposal_dir.mkdir(parents=True, exist_ok=True)
        return proposal_dir

    def write_operation_artifacts(
        self,
        proposal_dir: Path,
        *,
        order: int,
        original_bytes: bytes | None,
        proposed_bytes: bytes,
        diff_text: str,
    ) -> tuple[str | None, str, str]:
        ops_dir = proposal_dir / "ops"
        ops_dir.mkdir(parents=True, exist_ok=True)

        original_path_str: str | None = None
        if original_bytes is not None:
            original_path = ops_dir / f"{order:03d}_original.txt"
            original_path.write_bytes(original_bytes)
            original_path_str = str(original_path)

        proposed_path = ops_dir / f"{order:03d}_proposed.txt"
        proposed_path.write_bytes(proposed_bytes)

        diff_path = ops_dir / f"{order:03d}_diff.patch"
        diff_path.write_text(diff_text, encoding="utf-8")

        return original_path_str, str(proposed_path), str(diff_path)

    def write_recovery_backup(
        self,
        proposal_dir: Path,
        *,
        order: int,
        original_bytes: bytes,
    ) -> Path:
        backup_dir = proposal_dir / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backup_dir / f"{order:03d}_backup.txt"
        backup_path.write_bytes(original_bytes)
        return backup_path
