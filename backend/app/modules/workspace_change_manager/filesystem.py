"""Controlled UTF-8 filesystem operations and strict path containment."""

import ctypes
import difflib
import hashlib
import os
from pathlib import Path
import tempfile

from app.modules.workspace_change_manager.contracts import MAX_FILE_BYTES
from app.modules.workspace_change_manager.exceptions import (
    WorkspaceChangeAccessError,
    WorkspaceChangeValidationError,
)
from app.modules.workspace_manager.exceptions import (
    WorkspaceAccessError,
    WorkspaceValidationError,
)
from app.modules.workspace_manager.filesystem import (
    _path_is_within,
    normalize_relative_path,
    validate_workspace_root,
)

_REPARSE_POINT_ATTRIBUTE = 0x400
_INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF


def _is_windows_reparse_point(path: Path) -> bool:
    if os.name != "nt":
        return False
    attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
    if attrs == _INVALID_FILE_ATTRIBUTES:
        return False
    return bool(attrs & _REPARSE_POINT_ATTRIBUTE)


def _reject_symlink_or_reparse(path: Path) -> None:
    if path.is_symlink() or _is_windows_reparse_point(path):
        raise WorkspaceChangeAccessError(
            f"Symbolic links and reparse points are not permitted: {path.name}"
        )


def resolve_safe_target(
    workspace_root: str,
    relative_path: str,
) -> tuple[str, Path, bool]:
    """Validate workspace containment and return (normalized_rel, target_path, exists)."""
    try:
        parts = normalize_relative_path(relative_path)
        canonical_root = validate_workspace_root(workspace_root)
    except (WorkspaceValidationError, WorkspaceAccessError) as exc:
        raise WorkspaceChangeValidationError(str(exc)) from exc

    normalized_rel = "/".join(parts)
    current = Path(canonical_root)
    for directory_part in parts[:-1]:
        current = current / directory_part
        if not current.exists():
            raise WorkspaceChangeValidationError(
                f"Parent directory does not exist (directory creation is not enabled): {directory_part}"
            )
        _reject_symlink_or_reparse(current)
        if not current.is_dir():
            raise WorkspaceChangeValidationError(
                f"Path component is not a directory: {directory_part}"
            )
        resolved_dir = str(current.resolve())
        if not _path_is_within(canonical_root, resolved_dir):
            raise WorkspaceChangeAccessError("Resolved directory escapes workspace root")

    target = current / parts[-1]
    if target.exists() or target.is_symlink():
        _reject_symlink_or_reparse(target)
        if target.is_dir():
            raise WorkspaceChangeValidationError(
                f"Cannot overwrite directory '{normalized_rel}'"
            )
        resolved_target = str(target.resolve())
        if not _path_is_within(canonical_root, resolved_target):
            raise WorkspaceChangeAccessError("Resolved target escapes workspace root")
        return normalized_rel, Path(resolved_target), True

    # Ensure parent + filename stays within root even when file does not yet exist.
    candidate_resolved = str(target.parent.resolve() / parts[-1])
    if not _path_is_within(canonical_root, candidate_resolved):
        raise WorkspaceChangeAccessError("Target path escapes workspace root")
    return normalized_rel, Path(candidate_resolved), False


def read_utf8_text_file(target_path: Path, *, max_bytes: int = MAX_FILE_BYTES) -> tuple[str, bytes, str]:
    """Read an existing file strictly as UTF-8 text and return (text, raw_bytes, sha256)."""
    _reject_symlink_or_reparse(target_path)
    raw = target_path.read_bytes()
    if len(raw) > max_bytes:
        raise WorkspaceChangeValidationError(
            f"Existing file '{target_path.name}' exceeds {max_bytes} bytes"
        )
    if b"\x00" in raw:
        raise WorkspaceChangeValidationError(
            f"Binary file '{target_path.name}' is not supported"
        )
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise WorkspaceChangeValidationError(
            f"File '{target_path.name}' is not valid UTF-8 text"
        ) from exc
    return text, raw, hashlib.sha256(raw).hexdigest()


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def build_unified_diff(
    relative_path: str,
    original_text: str | None,
    proposed_text: str,
) -> str:
    """Generate a deterministic unified diff for human review."""
    original_lines = original_text.splitlines(keepends=True) if original_text is not None else []
    proposed_lines = proposed_text.splitlines(keepends=True)
    fromfile = "/dev/null" if original_text is None else f"a/{relative_path}"
    tofile = f"b/{relative_path}"
    diff_lines = list(
        difflib.unified_diff(
            original_lines,
            proposed_lines,
            fromfile=fromfile,
            tofile=tofile,
            lineterm="",
        )
    )
    return "\n".join(diff_lines)


def write_bytes_same_volume(target_path: Path, payload: bytes) -> None:
    """Write payload to a same-directory temp file, fsync, and atomically replace target."""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target_path.parent,
            prefix=".saturn_change_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
