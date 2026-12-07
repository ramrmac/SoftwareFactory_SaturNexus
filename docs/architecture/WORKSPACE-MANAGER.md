# Foundation 1H — Workspace & Context Manager

## Purpose and boundary

Workspace Manager provides explicit, bounded, read-only access to local text files for a READY task in an active project. It is separate from task execution: registering a root does not authorize an execution, and a context created without an execution authorization cannot be attached to a later execution.

The user declares a local absolute root, validates it, and explicitly enables it. Inventory is metadata-only. The user selects relative file paths before a read. No operation creates, edits, renames, or deletes files under the registered root. Database persistence of workspace configuration and selected context snapshots is intentional.

All workspace routes require a loopback client. This is a local single-user boundary, not authentication; labels or UI selection do not establish a verified identity.

## Lifecycle

1. Register a workspace against an active project; it starts `UNVALIDATED` and disabled.
2. Validate and canonicalize the declared path. The path must be an absolute local path, a real directory, and not a network/device path or symbolic link/reparse point.
3. Explicitly enable the validated root. The root is revalidated before inventory or file reads; if it changed, the workspace is invalidated and disabled.
4. Request an inventory. It returns paths, sizes, modification times, exclusions, truncation status and limits; it does not read or return file contents.
5. Explicitly select one or more inventory paths and confirm the read. The task must be `READY` and belong to the workspace's active project.
6. To use the context for an execution, first authorize that task using the existing one-use `TEXT_ONLY` authorization. Build the context with that `execution_id` while its authorization is valid and unconsumed, then pass the returned `workspace_context_id` to the execution run request. The context is bound to the task and execution.

Contexts are immutable snapshots. `GET /workspace-contexts/{id}` returns selected text and verifies both the canonical context-manifest hash and aggregate byte count. Task context history returns metadata only (paths, file hashes, sizes and encodings), not content.

## Bounded filesystem policy

| Limit | Default | Hard maximum |
|---|---:|---:|
| Workspace path length | — | 1,024 characters |
| Inventory depth | 6 | 8 |
| Inventory files | 250 | 500 |
| File size | 65,536 bytes | 262,144 bytes |
| Context files | — | 64 |
| Context size (including `FILE:` paths/separators) | 16,384 bytes | 16,384 bytes |
| Workspaces per project | — | 100 |
| Context snapshots per workspace | — | 500 |
| Inventory wall time | 2 seconds | 2 seconds |

Inventory supports source/text extensions only (including common Python, JavaScript/TypeScript, C/C++, C#, Java, Go, Rust, SQL, HTML/CSS, JSON, YAML, TOML, XML, Markdown and plain text). It rejects unsupported/binary files, special files, oversized files and links. Mandatory directory exclusions include VCS metadata, dependency/build/cache/virtual-environment directories, and names such as `credentials` and `secrets`. Sensitive names include `.env*`, credential/token/password/private-key/API-key patterns, and private-key/certificate suffixes. Users can add up to 64 simple directory or file names to the exclusion list.

Relative paths reject absolute forms, traversal, empty/dot components, Windows reserved device names, and components ending in a space or dot. Files are opened without following links and checked to remain within the canonical root. Reads accept strict UTF-8 (with or without BOM) and UTF-16 LE/BE; invalid text is excluded with a warning.

Limits and exclusions are defense-in-depth, not a general-purpose sandbox. The application process reads only files explicitly selected through this manager for the operation; PI receives the supplied text as untrusted prompt data and has no direct filesystem, repository, shell, tool, MCP, extension, skill, or cloud-provider access.

## Persistence, evidence and events

Migration `0006_workspace_context` creates `workspaces` and `workspace_contexts` and adds optional context ID/hash references to `execution_evidence`. Context snapshots (including selected file contents) are stored in SQLite so later retrieval and integrity checks use the exact read material. Each file hash is SHA-256 over its original raw bytes. The context hash is SHA-256 over deterministic canonical JSON containing workspace/project/task/execution identifiers and the serialized selected-file records. The event payload excludes file contents.

Creating a context and its `workspace.context_created` event share one database transaction. Workspace lifecycle/inventory events are written in the transaction for the corresponding state change or scan. A successful execution stores context ID and context hash alongside result evidence; the execution event includes those references, not file contents. Context retrieval fails with a conflict if stored hashes or the aggregate size no longer match.

Relevant events: `workspace.registered`, `workspace.updated`, `workspace.validated`, `workspace.enabled`, `workspace.disabled`, `workspace.inventory_scanned`, and `workspace.context_created`.

## User interface

The Workspace dashboard supports project/task/workspace selection, registration, validation, enabling/disabling, inventory, explicit file selection, context creation and context history. It displays the read-only boundary, selected size, warnings and errors. The context panel is independent of task execution; an execution ID may be attached when creating a context for an already authorized run.

## Out of scope

No background crawling, automatic file selection, multi-user authentication, remote workspace, external/cloud model, arbitrary prompt, file writes, command execution, autonomous agent, or access by PI to the operating system is included.
