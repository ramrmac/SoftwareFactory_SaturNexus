# Foundation 1H — Implementation report

## Result

Foundation 1H implements a local Workspace & Context Manager for explicit, bounded, read-only file selection and optional use in the existing task-scoped `TEXT_ONLY` inference flow. It does not create an autonomous agent or a general filesystem API.

## Delivered

- Added the Workspace Manager contracts, SQLAlchemy models/repository, service, and hardened filesystem access helpers.
- Added loopback-only workspace APIs for root registration, validation, enable/disable, metadata inventory, explicit file/context reads, and context evidence/history.
- Added migration `0006_workspace_context`; it creates workspace/context tables and links optional context ID/hash evidence to execution records. Migrations 0001–0005 were not edited.
- Added optional task/execution-bound context delivery to the existing orchestrator and PI adapter. The one-use authorization must be active and unconsumed before a context is linked to that execution.
- Added the Workspace dashboard for project/task selection, root registration, validation, inventory, explicit file selection, evidence display, and history.
- Updated the execution, event, local AI and workspace architecture/API documentation and this report.

## Controls

The root is explicitly declared, validated, enabled, and revalidated before operations. Reads require a READY task in the active owning project, explicit confirmation, selected relative paths, and an enabled workspace. Absolute/traversing paths, links/reparse points, unsupported/binary files, sensitive names, and over-limit inputs are rejected or omitted with warnings. Reads are bounded by depth, file count, per-file size, aggregate context size and inventory time. File operations do not write to the declared workspace.

Selected file text is intentionally persisted in the local SQLite context snapshot to support retrieval and integrity checks. Per-file SHA-256 hashes cover the original file bytes; the context SHA-256 covers deterministic serialized identifiers and selected-file records. Retrieval verifies the context hash and aggregate byte count. Event payloads contain paths, hashes and sizes, not file contents. PI receives task/context text only through the fixed prompt as untrusted material, with tools, extensions, MCP, skills, prompt templates, themes, context discovery and cloud providers disabled.

Loopback enforcement is not user authentication or an OS sandbox. The application runs with its normal OS account privileges; the backend must not be exposed to a network. This phase does not include multi-user access, writes, command execution, automatic crawling/selection, or remote/cloud inference.

## Verification

| Check | Result |
|---|---|
| Workspace-focused backend tests | PASS — 8 passed; 1 symlink case skipped because the environment does not permit symlink creation |
| Complete backend suite | PASS — 104 passed; 1 skipped |
| Frontend TypeScript check and production build | PASS — `npm run build` |
| Migration 0006 upgrade and downgrade path | PASS — temporary SQLite databases in automated tests |
| Workspace read/context integrity, policy and execution evidence | PASS — covered by focused automated tests |
| Real PI/Ollama inference during 1H work | Not run; 1H tests use adapter doubles and no new inference was needed |
| Development database or repository-local SQLite database | Not opened or modified by tests |
| Existing older migration files | Unmodified |

The backend suite reports one Starlette/httpx deprecation warning. The symlink-specific test was skipped because symlink creation is unavailable in this Windows environment.

## Git state

Implementation was performed on `main`, starting at `cf9b7ada99220c7717afdfab7887c9c2327c00a7`. Changes remain uncommitted for review. No commit, push, or Foundation 1I work was performed. The tracked TypeScript build metadata was restored after the production build.

## Review note

The implementation adds explicit, user-selected read access, not direct PI filesystem access. Context content is stored locally in SQLite and is returned by the context-detail API; callers should treat the local database and API as containing the selected source text. Authentication, remote exposure, stronger OS-level isolation, and agent autonomy require separate design and authorization.
