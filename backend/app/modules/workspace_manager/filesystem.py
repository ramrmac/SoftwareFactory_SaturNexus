"""Bounded filesystem access for explicitly registered local workspaces."""

import ctypes
import errno
import os
import re
import stat
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterator

from app.modules.workspace_manager.contracts import (
    ALLOWED_TEXT_EXTENSIONS,
    MANDATORY_EXCLUDED_DIRECTORIES,
)
from app.modules.workspace_manager.exceptions import (
    WorkspaceAccessError,
    WorkspaceLimitError,
    WorkspaceValidationError,
)

_REPARSE_POINT_ATTRIBUTE = 0x400
_WINDOWS_INVALID_HANDLE = ctypes.c_void_p(-1).value
_SECRET_NAMES = frozenset(
    {
        ".npmrc",
        ".pypirc",
        "id_rsa",
        "id_ed25519",
        "credentials",
        "credentials.json",
        "secrets",
        "secrets.json",
        "secret",
    }
)
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".secret")
_SECRET_PARTS = (
    "password",
    "passwd",
    "token",
    "credential",
    "secret",
    "private_key",
    "privatekey",
    "private-key",
    "apikey",
    "api_key",
    "api-key",
    "access_key",
    "access-key",
    "service_account",
    "service-account",
)
_WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{number}" for number in range(1, 10)}
    | {f"lpt{number}" for number in range(1, 10)}
)
_DRIVE_PATH = re.compile(r"^[A-Za-z]:\\")


@dataclass(frozen=True)
class WorkspaceFileMetadata:
    relative_path: str
    size_bytes: int
    modified_at: datetime | None


@dataclass(frozen=True)
class WorkspaceExcludedFile:
    relative_path: str
    reason: str


@dataclass(frozen=True)
class WorkspaceInventory:
    entries: tuple[WorkspaceFileMetadata, ...]
    excluded: tuple[WorkspaceExcludedFile, ...]
    truncated: bool
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class WorkspaceFileContent:
    relative_path: str
    content: str
    raw_bytes: bytes
    encoding: str
    modified_at: datetime | None


class _WindowsFileHandle:
    def __init__(self, value: int, canonical_path: str, attributes: int, size: int) -> None:
        self.value = value
        self.canonical_path = canonical_path
        self.attributes = attributes
        self.size = size

    def close(self) -> None:
        if self.value:
            _close_windows_handle(self.value)
            self.value = 0


def _close_windows_handle(value: int) -> None:
    from ctypes import wintypes

    close_handle = ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL
    close_handle(ctypes.c_void_p(value))


def normalize_relative_path(relative_path: str) -> tuple[str, ...]:
    """Normalize user-supplied paths and reject absolute or traversing paths."""
    if (
        not relative_path
        or len(relative_path) > 1_024
        or any(ord(char) < 32 for char in relative_path)
    ):
        raise WorkspaceValidationError("A valid relative workspace path is required")
    normalized = relative_path.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized or normalized.startswith("//"):
        raise WorkspaceValidationError("Absolute paths are not allowed")
    parts = tuple(normalized.split("/"))
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise WorkspaceValidationError("Path traversal and empty path components are not allowed")
    if any(part.endswith((" ", ".")) for part in parts):
        raise WorkspaceValidationError("Windows path components may not end in a space or dot")
    if any(part.split(".", 1)[0].casefold() in _WINDOWS_RESERVED_NAMES for part in parts):
        raise WorkspaceValidationError("Windows device names are not valid workspace paths")
    if any("\x00" in part for part in parts):
        raise WorkspaceValidationError("Invalid path component")
    return parts


def excluded_reason(
    relative_path: str,
    *,
    is_directory: bool,
    additional_excluded_names: tuple[str, ...],
) -> str | None:
    parts = tuple(part.casefold() for part in relative_path.replace("\\", "/").split("/"))
    basename = parts[-1]
    device_name = basename.split(".", 1)[0]
    if device_name in _WINDOWS_RESERVED_NAMES:
        return "windows_device_name"
    exclusions = set(additional_excluded_names)
    if any(part in exclusions for part in parts):
        return "user_excluded"
    directory_parts = parts if is_directory else parts[:-1]
    if any(part in MANDATORY_EXCLUDED_DIRECTORIES for part in directory_parts):
        return "mandatory_excluded_directory"
    if basename in _SECRET_NAMES or basename.startswith(".env"):
        return "sensitive_name"
    if basename.endswith(_SECRET_SUFFIXES) or any(part in basename for part in _SECRET_PARTS):
        return "sensitive_name"
    if is_directory:
        return None
    suffix = Path(basename).suffix.casefold()
    if suffix not in ALLOWED_TEXT_EXTENSIONS and basename not in {
        ".gitignore",
        ".gitattributes",
        "dockerfile",
        "makefile",
        "license",
    }:
        return "unsupported_or_binary_file"
    return None


def validate_workspace_root(declared_path: str) -> str:
    """Open and canonicalize a local directory, refusing a reparse-point root."""
    raw = declared_path.strip()
    if not raw or len(raw) > 1_024 or any(ord(char) < 32 for char in raw):
        raise WorkspaceValidationError("Workspace path is empty or invalid")
    if os.name == "nt":
        if raw.startswith(("\\\\", "//")) or not _DRIVE_PATH.match(raw):
            raise WorkspaceValidationError("Only absolute local drive paths are supported")
        canonical = _validate_windows_root(raw)
        if not _DRIVE_PATH.match(canonical):
            raise WorkspaceValidationError("Network and device workspace paths are not supported")
        return canonical

    path = Path(raw)
    if not path.is_absolute() or raw.startswith("//"):
        raise WorkspaceValidationError("Only absolute local workspace paths are supported")
    descriptor: int | None = None
    try:
        descriptor, canonical, _ = _read_posix_path(path, directory=True)
    except (OSError, WorkspaceAccessError) as exc:
        raise WorkspaceValidationError("Workspace directory cannot be opened") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return str(canonical)


def _validate_windows_root(raw: str) -> str:
    handle = _open_windows_handle(raw, directory=True)
    try:
        if handle.attributes & _REPARSE_POINT_ATTRIBUTE:
            raise WorkspaceValidationError("Workspace root may not be a reparse point")
        if not handle.attributes & 0x10:
            raise WorkspaceValidationError("Workspace root must be a directory")
        return handle.canonical_path
    finally:
        handle.close()


@contextmanager
def _open_windows_path(path: str, *, directory: bool) -> Iterator[_WindowsFileHandle]:
    handle = _open_windows_handle(path, directory=directory)
    try:
        if handle.attributes & _REPARSE_POINT_ATTRIBUTE:
            raise WorkspaceAccessError("Reparse points are not readable through a workspace")
        yield handle
    finally:
        handle.close()


def _open_windows_handle(path: str, *, directory: bool) -> _WindowsFileHandle:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    access = 0x80 | (0x1 if directory else 0x80000000)
    flags = 0x00200000 | 0x02000000
    if directory:
        flags |= 0x02000000
    raw_handle = create_file(path, access, 0x1, None, 3, flags, None)
    handle_value = ctypes.cast(raw_handle, ctypes.c_void_p).value
    if handle_value == _WINDOWS_INVALID_HANDLE:
        raise WorkspaceAccessError("Workspace path cannot be opened safely")

    class FileAttributeTagInfo(ctypes.Structure):
        _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

    info = FileAttributeTagInfo()
    get_info = kernel32.GetFileInformationByHandleEx
    get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    get_info.restype = wintypes.BOOL
    if not get_info(raw_handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
        _close_windows_handle(handle_value)
        raise WorkspaceAccessError("Workspace metadata could not be verified")

    final_buffer = ctypes.create_unicode_buffer(32_768)
    get_final_path = kernel32.GetFinalPathNameByHandleW
    get_final_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    get_final_path.restype = wintypes.DWORD
    final_length = get_final_path(raw_handle, final_buffer, len(final_buffer), 0)
    if not final_length or final_length >= len(final_buffer):
        _close_windows_handle(handle_value)
        raise WorkspaceAccessError("Workspace path could not be canonicalized")
    canonical = final_buffer.value
    if canonical.startswith("\\\\?\\"):
        canonical = canonical[4:]
    size = 0
    if not directory:
        size_value = ctypes.c_longlong()
        get_size = kernel32.GetFileSizeEx
        get_size.argtypes = (wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong))
        get_size.restype = wintypes.BOOL
        if not get_size(raw_handle, ctypes.byref(size_value)):
            _close_windows_handle(handle_value)
            raise WorkspaceAccessError("Workspace file size could not be verified")
        size = size_value.value
    return _WindowsFileHandle(
        handle_value,
        canonical,
        int(info.FileAttributes),
        size,
    )


def _path_is_within(root: str, candidate: str) -> bool:
    root_normalized = os.path.normcase(os.path.abspath(root))
    candidate_normalized = os.path.normcase(os.path.abspath(candidate))
    try:
        return os.path.commonpath((root_normalized, candidate_normalized)) == root_normalized
    except ValueError:
        return False


def _posix_open_flags(*, directory: bool) -> int:
    flags = os.O_RDONLY
    flags |= getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    if directory:
        flags |= getattr(os, "O_DIRECTORY", 0)
    return flags


def _read_posix_path(path: Path, *, directory: bool) -> tuple[int, str, os.stat_result]:
    descriptor: int | None = None
    try:
        descriptor = os.open(path, _posix_open_flags(directory=directory))
        info = os.fstat(descriptor)
        canonical = os.path.realpath(f"/proc/self/fd/{descriptor}") if os.path.exists("/proc/self/fd") else str(path.resolve(strict=True))
    except OSError as exc:
        if descriptor is not None:
            os.close(descriptor)
        raise WorkspaceAccessError("Workspace path cannot be opened safely") from exc
    if directory and not stat.S_ISDIR(info.st_mode):
        os.close(descriptor)
        raise WorkspaceAccessError("Workspace path is not a directory")
    if not directory and not stat.S_ISREG(info.st_mode):
        os.close(descriptor)
        raise WorkspaceAccessError("Only regular files can be read")
    return descriptor, canonical, info


def inventory_workspace(
    canonical_root: str,
    *,
    additional_excluded_names: tuple[str, ...],
    max_depth: int,
    max_files: int,
    max_file_size: int,
    timeout_seconds: float = 2.0,
) -> WorkspaceInventory:
    deadline = time.monotonic() + timeout_seconds
    entries: list[WorkspaceFileMetadata] = []
    excluded: list[WorkspaceExcludedFile] = []
    warnings: list[str] = []
    truncated = False

    def add_excluded(relative: str, reason: str) -> None:
        nonlocal truncated
        if len(excluded) < max_files:
            excluded.append(WorkspaceExcludedFile(relative, reason))
        elif not truncated:
            truncated = True
            warnings.append("Inventory exclusion list limit reached; remaining entries were omitted")

    def walk(directory: str, relative_directory: str, depth: int) -> None:
        nonlocal truncated
        if time.monotonic() > deadline:
            truncated = True
            warnings.append("Inventory time limit reached; remaining entries were not scanned")
            return
        if depth > max_depth:
            return
        if os.name == "nt":
            with _open_windows_path(directory, directory=True) as opened:
                if not _path_is_within(canonical_root, opened.canonical_path):
                    raise WorkspaceAccessError("Directory escaped the registered workspace")
                _walk_entries(directory, relative_directory, depth)
                if os.path.normcase(opened.canonical_path) != os.path.normcase(
                    _windows_canonical_path(directory, directory=True)
                ):
                    raise WorkspaceAccessError("Workspace directory changed during inventory")
        else:
            descriptor, actual, _ = _read_posix_path(Path(directory), directory=True)
            try:
                if not _path_is_within(canonical_root, actual):
                    raise WorkspaceAccessError("Directory escaped the registered workspace")
                _walk_posix_entries(descriptor, relative_directory, depth)
            finally:
                os.close(descriptor)

    def _walk_entries(directory: str, relative_directory: str, depth: int) -> None:
        nonlocal truncated
        try:
            with os.scandir(directory) as children:
                _process_children(children, directory, relative_directory, depth)
        except OSError:
            warnings.append(f"Could not inspect directory: {relative_directory or '.'}")

    def _walk_posix_entries(
        directory_descriptor: int,
        relative_directory: str,
        depth: int,
    ) -> None:
        nonlocal truncated
        try:
            with os.scandir(directory_descriptor) as children:
                _process_children(children, "", relative_directory, depth, directory_descriptor)
        except OSError:
            warnings.append(f"Could not inspect directory: {relative_directory or '.'}")

    def _process_children(
        children,
        directory: str,
        relative_directory: str,
        depth: int,
        directory_descriptor: int | None = None,
    ) -> None:
        nonlocal truncated
        for child in children:
            if time.monotonic() > deadline:
                truncated = True
                warnings.append("Inventory time limit reached; remaining entries were not scanned")
                return
            relative = f"{relative_directory}/{child.name}".strip("/")
            try:
                info = child.stat(follow_symlinks=False)
            except OSError:
                add_excluded(relative, "metadata_unavailable")
                warnings.append(f"Could not inspect entry: {relative}")
                continue
            is_link = stat.S_ISLNK(info.st_mode) or bool(
                getattr(info, "st_file_attributes", 0) & _REPARSE_POINT_ATTRIBUTE
            )
            if is_link:
                add_excluded(relative, "reparse_point")
                continue
            is_directory = stat.S_ISDIR(info.st_mode)
            reason = excluded_reason(
                relative,
                is_directory=is_directory,
                additional_excluded_names=additional_excluded_names,
            )
            if reason:
                add_excluded(relative, reason)
                continue
            if is_directory:
                if depth < max_depth:
                    try:
                        if directory_descriptor is None:
                            walk(child.path, relative, depth + 1)
                        else:
                            child_descriptor = os.open(
                                child.name,
                                _posix_open_flags(directory=True),
                                dir_fd=directory_descriptor,
                            )
                            try:
                                _walk_posix_entries(child_descriptor, relative, depth + 1)
                            finally:
                                os.close(child_descriptor)
                    except (OSError, WorkspaceAccessError):
                        add_excluded(relative, "directory_changed_or_unreadable")
                        warnings.append(f"Directory was not scanned: {relative}")
                else:
                    add_excluded(relative, "maximum_depth_reached")
                continue
            if not stat.S_ISREG(info.st_mode):
                add_excluded(relative, "not_a_regular_file")
                continue
            if info.st_size > max_file_size:
                add_excluded(relative, "file_size_limit")
                continue
            if len(entries) >= max_files:
                truncated = True
                warnings.append("Inventory file limit reached; remaining entries were not scanned")
                return
            entries.append(
                WorkspaceFileMetadata(
                    relative_path=relative,
                    size_bytes=max(0, info.st_size),
                    modified_at=datetime.fromtimestamp(info.st_mtime, UTC),
                )
            )

    walk(canonical_root, "", 0)
    return WorkspaceInventory(
        entries=tuple(entries),
        excluded=tuple(excluded),
        truncated=truncated,
        warnings=tuple(dict.fromkeys(warnings)),
    )


def _windows_canonical_path(path: str, *, directory: bool) -> str:
    with _open_windows_path(path, directory=directory) as opened:
        return opened.canonical_path


def read_workspace_file(
    canonical_root: str,
    relative_path: str,
    *,
    max_file_bytes: int,
    additional_excluded_names: tuple[str, ...],
) -> WorkspaceFileContent:
    parts = normalize_relative_path(relative_path)
    normalized = "/".join(parts)
    reason = excluded_reason(
        normalized,
        is_directory=False,
        additional_excluded_names=additional_excluded_names,
    )
    if reason:
        raise WorkspaceAccessError(f"Selected file is excluded by workspace policy: {reason}")

    if os.name == "nt":
        return _read_windows_file(
            canonical_root,
            parts,
            normalized,
            max_file_bytes=max_file_bytes,
        )
    return _read_posix_file(
        canonical_root,
        parts,
        normalized,
        max_file_bytes=max_file_bytes,
    )


def _read_windows_file(
    canonical_root: str,
    parts: tuple[str, ...],
    normalized: str,
    *,
    max_file_bytes: int,
) -> WorkspaceFileContent:
    with ExitStack() as stack:
        current = canonical_root
        parent_handles: list[_WindowsFileHandle] = []
        for part in parts[:-1]:
            current = os.path.join(current, part)
            handle = stack.enter_context(_open_windows_path(current, directory=True))
            if not _path_is_within(canonical_root, handle.canonical_path):
                raise WorkspaceAccessError("Selected path escaped the registered workspace")
            parent_handles.append(handle)
        file_path = os.path.join(current, parts[-1])
        opened = stack.enter_context(_open_windows_path(file_path, directory=False))
        if not _path_is_within(canonical_root, opened.canonical_path):
            raise WorkspaceAccessError("Selected path escaped the registered workspace")
        if opened.size > max_file_bytes:
            raise WorkspaceLimitError("Selected file exceeds the per-file byte limit")
        raw = _read_windows_handle(opened.value, max_file_bytes)
        if len(raw) > max_file_bytes:
            raise WorkspaceLimitError("Selected file exceeds the per-file byte limit")
        if any(
            os.path.normcase(handle.canonical_path)
            != os.path.normcase(_windows_canonical_path(os.path.join(canonical_root, *parts[:index + 1]), directory=True))
            for index, handle in enumerate(parent_handles)
        ):
            raise WorkspaceAccessError("Workspace path changed while opening the selected file")
    content, encoding = _decode_text(raw)
    return WorkspaceFileContent(normalized, content, raw, encoding, None)


def _read_windows_handle(handle: int, maximum: int) -> bytes:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    read_file = kernel32.ReadFile
    read_file.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
    read_file.restype = wintypes.BOOL
    collected = bytearray()
    while len(collected) <= maximum:
        requested = min(16_384, maximum + 1 - len(collected))
        if requested <= 0:
            break
        buffer = ctypes.create_string_buffer(requested)
        count = wintypes.DWORD()
        if not read_file(ctypes.c_void_p(handle), buffer, requested, ctypes.byref(count), None):
            raise WorkspaceAccessError("Selected file could not be read")
        if count.value == 0:
            break
        collected.extend(buffer.raw[: count.value])
    return bytes(collected)


def _read_posix_file(
    canonical_root: str,
    parts: tuple[str, ...],
    normalized: str,
    *,
    max_file_bytes: int,
) -> WorkspaceFileContent:
    descriptors: list[int] = []
    try:
        root_descriptor, root_actual, _ = _read_posix_path(Path(canonical_root), directory=True)
        descriptors.append(root_descriptor)
        if not _path_is_within(canonical_root, root_actual):
            raise WorkspaceAccessError("Registered workspace root changed")
        parent_descriptor = root_descriptor
        for part in parts[:-1]:
            descriptor = os.open(
                part,
                _posix_open_flags(directory=True),
                dir_fd=parent_descriptor,
            )
            descriptors.append(descriptor)
            info = os.fstat(descriptor)
            if not stat.S_ISDIR(info.st_mode):
                raise WorkspaceAccessError("Selected path contains a non-directory component")
            parent_descriptor = descriptor
        descriptor = os.open(
            parts[-1],
            _posix_open_flags(directory=False),
            dir_fd=parent_descriptor,
        )
        descriptors.append(descriptor)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise WorkspaceAccessError("Only regular files can be read")
        if info.st_size > max_file_bytes:
            raise WorkspaceLimitError("Selected file exceeds the per-file byte limit")
        raw = bytearray()
        while len(raw) <= max_file_bytes:
            block = os.read(descriptor, min(16_384, max_file_bytes + 1 - len(raw)))
            if not block:
                break
            raw.extend(block)
        if len(raw) > max_file_bytes:
            raise WorkspaceLimitError("Selected file exceeds the per-file byte limit")
        modified_at = datetime.fromtimestamp(info.st_mtime, UTC)
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise WorkspaceAccessError("Selected path contains a link or unsafe component") from exc
        raise WorkspaceAccessError("Selected file cannot be opened safely") from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)
    content, encoding = _decode_text(bytes(raw))
    return WorkspaceFileContent(normalized, content, bytes(raw), encoding, modified_at)


def _decode_text(raw: bytes) -> tuple[str, str]:
    candidates = (
        (b"\xef\xbb\xbf", "utf-8-sig"),
        (b"\xff\xfe", "utf-16-le"),
        (b"\xfe\xff", "utf-16-be"),
    )
    for marker, encoding in candidates:
        if raw.startswith(marker):
            try:
                content = raw.decode(encoding, errors="strict")
            except UnicodeDecodeError as exc:
                raise WorkspaceAccessError("Selected file is not valid supported text") from exc
            return _validate_decoded_text(content), encoding
    try:
        content = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise WorkspaceAccessError("Selected file is not valid supported text") from exc
    return _validate_decoded_text(content), "utf-8"


def _validate_decoded_text(content: str) -> str:
    if "\x00" in content:
        raise WorkspaceAccessError("Binary content is not allowed in workspace context")
    control_characters = sum(
        1 for char in content if ord(char) < 32 and char not in "\t\n\r"
    )
    if control_characters > max(1, len(content) // 100):
        raise WorkspaceAccessError("Selected file contains non-text data")
    return content
