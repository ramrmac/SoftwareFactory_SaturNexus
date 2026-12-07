# Workspace Context V1

Base prefix: `/api/v1`. All routes require loopback clients and an existing migrated database.

## Workspace routes

| Method and path | Request | Result |
|---|---|---|
| `POST /projects/{project_id}/workspaces` | `WorkspaceCreate` below | `201 WorkspaceResponse`; project must be active. |
| `GET /projects/{project_id}/workspaces?limit=100&offset=0` | — | Paginated workspace responses. |
| `GET /workspaces/{workspace_id}` | — | Workspace response. |
| `PATCH /workspaces/{workspace_id}` | Non-empty `WorkspaceUpdate`; fields may not be null. Any actual change disables and invalidates the workspace. | Workspace response. |
| `POST /workspaces/{workspace_id}/validate` | — | `{workspace, valid, message}`; validation alone does not enable reads. |
| `POST /workspaces/{workspace_id}/enable` | — | `{workspace, valid, message}`; rechecks the canonical root. |
| `POST /workspaces/{workspace_id}/disable` | — | Workspace response. |
| `POST /workspaces/{workspace_id}/inventory` | `{"confirm_inventory":true}` | Inventory metadata, exclusions, warnings and applicable limits. |
| `POST /workspaces/{workspace_id}/files/read` | `{"task_id":"<UUID>","relative_path":"src/file.py","confirm_read":true}` | `201 WorkspaceContextResponse`; creates a context not bound to an execution. |
| `POST /workspaces/{workspace_id}/contexts` | `WorkspaceContextBuildRequest` below | `201 WorkspaceContextResponse`; can bind directly to an active execution authorization. |
| `GET /workspace-contexts/{context_id}` | — | Full immutable context including selected file text; verifies persisted integrity. |
| `GET /tasks/{task_id}/workspace-contexts?limit=50&offset=0` | — | Paginated context summaries without file contents. |

### Register request

```json
{
  "global_project_id": "<project UUID>",
  "declared_path": "C:\\projects\\example",
  "confirm_registration": true,
  "additional_excluded_names": [],
  "max_depth": 6,
  "max_inventory_files": 250,
  "max_file_bytes": 65536,
  "max_context_bytes": 16384
}
```

Only `global_project_id`, `declared_path`, and `confirm_registration` are required. The path parameter and body project ID must match. Unknown fields are rejected. Hard bounds are depth 1–8, inventory 1–500 files, file size 1–262,144 bytes, and context size 1–16,384 bytes. Exclusion names must be simple names; at most 64 may be supplied.

### Build context request

```json
{
  "task_id": "<task UUID>",
  "relative_paths": ["README.md", "src/main.py"],
  "confirm_read": true,
  "execution_id": "<authorized execution UUID>"
}
```

`execution_id` is optional only when creating an unattached context. When provided, it must identify an unconsumed, unexpired `AUTHORIZED` execution for the same READY task; the workspace and task must belong to the same active project. To execute with context, create it with that authorization ID, then include its returned `workspace_context_id` in `POST /executions/{execution_id}/run`.

## Response and integrity fields

`WorkspaceResponse` reports workspace/project IDs, declared path, `UNVALIDATED | VALID | INVALID` status, enabled state, configured limits, exclusions and timestamps.

An inventory entry contains `relative_path`, `size_bytes`, and `modified_at`. Inventory includes `excluded` reasons, `truncated`, `warnings`, `scanned_at`, and the active `limits`. Inventory does not return file content.

`WorkspaceContextResponse` contains context/workspace/project/task IDs, optional execution ID, generation time, `context_sha256`, aggregate byte count, files, warnings and limits. Each file includes its selected relative path, UTF-8-decoded content, SHA-256 of original bytes, original byte size, detected encoding and read time. The context hash covers canonical JSON of identifiers and serialized file records. Context history returns these file metadata fields but deliberately omits `content`.

## Errors and authorization

- `404`: workspace, project, task, execution, or context not found.
- `403`: filesystem access denied or task/execution policy rejected.
- `409`: workspace is disabled/changed, project/workspace/task/execution association conflicts, authorization is no longer active, duplicate/integrity conflict.
- `422`: invalid path, unsupported/unsafe selection, size/count limits, malformed request or no eligible selected file.
- `503`: persistence unavailable.

Requests require explicit confirmation literals (`true`) for registration, inventory, and reads. Task reads require a task in `READY` status in an active project. This is a local single-user API without authentication; loopback enforcement is not a substitute for user identity.

## Events

Workspace events are `workspace.registered`, `workspace.updated`, `workspace.validated`, `workspace.enabled`, `workspace.disabled`, `workspace.inventory_scanned`, and `workspace.context_created`. The context-created payload contains context identity, aggregate hash/size, selected paths and per-file hashes/sizes, never file contents.
