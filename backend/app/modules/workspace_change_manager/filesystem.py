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
    WorkspaceChangeError,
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
    *,
    allow_missing_parents: bool = False,
) -> tuple[str, Path, bool]:
    """Validate workspace containment and return (normalized_rel, target_path, exists).

    Missing parents are accepted only for a CREATE operation.  They are not
    created here: proposal construction must remain side-effect free.
    """
    try:
        parts = normalize_relative_path(relative_path)
        canonical_root = validate_workspace_root(workspace_root)
    except (WorkspaceValidationError, WorkspaceAccessError) as exc:
        raise WorkspaceChangeValidationError(str(exc)) from exc

    normalized_rel = "/".join(parts)
    current = Path(canonical_root)
    missing_parent = False
    for directory_part in parts[:-1]:
        current = current / directory_part
        if missing_parent or not current.exists():
            if not allow_missing_parents:
                raise WorkspaceChangeValidationError(
                    f"Parent directory does not exist (directory creation is not enabled): {directory_part}"
                )
            # Once a parent is absent, later components are not inspectable
            # until the approved application phase creates the chain.
            missing_parent = True
            continue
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


def ensure_safe_parent_directories(
    workspace_root: str,
    relative_path: str,
) -> tuple[Path, ...]:
    """Create and verify missing parents for one approved CREATE operation.

    Directories are created one component at a time so symlinks/reparse
    points and non-directory collisions are rejected.  The returned paths are
    exactly the directories created by this call and can therefore be removed
    during application rollback when they remain empty.
    """
    try:
        parts = normalize_relative_path(relative_path)
        canonical_root = validate_workspace_root(workspace_root)
    except (WorkspaceValidationError, WorkspaceAccessError) as exc:
        raise WorkspaceChangeValidationError(str(exc)) from exc

    current = Path(canonical_root)
    created: list[Path] = []
    for directory_part in parts[:-1]:
        candidate = current / directory_part
        if candidate.exists() or candidate.is_symlink():
            _reject_symlink_or_reparse(candidate)
            if not candidate.is_dir():
                raise WorkspaceChangeValidationError(
                    f"Path component is not a directory: {directory_part}"
                )
        else:
            try:
                candidate.mkdir()
            except FileExistsError:
                # A concurrent creator may have won the race.  Re-validate
                # what now occupies the component before continuing.
                pass
            except OSError as exc:
                raise WorkspaceChangeError(
                    f"Could not create parent directory '{directory_part}'"
                ) from exc
            else:
                created.append(candidate)
            _reject_symlink_or_reparse(candidate)
            if not candidate.is_dir():
                raise WorkspaceChangeValidationError(
                    f"Path component is not a directory: {directory_part}"
                )

        resolved = str(candidate.resolve())
        if not _path_is_within(canonical_root, resolved):
            raise WorkspaceChangeAccessError("Resolved directory escapes workspace root")
        current = candidate

    return tuple(created)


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
