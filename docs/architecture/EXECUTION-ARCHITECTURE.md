# Foundation 1G: execution architecture

## Scope

Foundation 1G provides one synchronous `TEXT_ONLY` summarization path. It does not build an autonomous agent. Creating a task never runs it. The only inference provider is the already configured local Ollama instance, invoked through the existing PI adapter.

## Module responsibilities

- **Policy Manager** reads Task Manager and Project Manager contracts. It allows authorization only for a `READY` task in an active project, with acceptance criteria and 1 to 8,192 UTF-8 bytes of user-provided source text in the task description.
- **Execution Manager** owns one-time, ten-minute task-scoped authorizations, execution state, result persistence, evidence, validation, review records, and execution events.
- **Orchestrator** coordinates the use case and exposes no storage details.
- **Task Manager** remains canonical for task status and completion. Caller-owned-session methods allow review and completion to share one SQLite transaction while applying the existing transition and requester-declaration rules.
- **PI + Ollama adapter** accepts text only, launches the existing PI CLI in a fresh temporary profile, uses the selected local model, and returns a typed bounded result.
- **Event System V1** stores authorization, execution, review, and task lifecycle events. The V1 envelope is unchanged.

## Flow and transactions

```text
Task PENDING -> READY
  -> explicit authorization (task id + TEXT_ONLY + requester confirmation)
  -> optional Workspace Manager read of explicitly selected files for the READY task
  -> execution consumes that authorization once
  -> Task Manager moves task to IN_PROGRESS
  -> PI runs fixed summarization over task text and optional selected context
  -> result + SHA-256 evidence + execution.succeeded commit together
  -> AWAITING_REVIEW
  -> explicit local human decision
     ACCEPT: review + Task Manager completion + events commit together
     REJECT: review + Task Manager BLOCKED transition + events commit together
```

Authorization stores the SHA-256 of the task description, not a second plaintext prompt. Before execution, the service re-reads task content through Task Manager inside the transaction and compares the hash. A changed description invalidates that authorization without invoking PI. The run request only confirms use of that exact task text; it cannot submit an arbitrary prompt.

An execution has its own UUID and a separate authorization UUID. An SQLite partial unique index permits at most one active authorization, run, or pending review per task. Authorization expires after ten minutes and can be consumed once. At most two consumed attempts are allowed for one task (initial attempt plus one explicitly reauthorized retry). Expired authorizations do not count as attempts. A failed run leaves the task `IN_PROGRESS`; the operator must move it through `BLOCKED` to `READY` before reauthorization.

## States

`AUTHORIZED -> RUNNING -> AWAITING_REVIEW -> ACCEPTED | REJECTED`

`AUTHORIZED -> FAILED` is used for expired authorization or changed task text. `RUNNING -> FAILED` covers adapter, timeout, invalid response, and evidence persistence failure. There is no automatic retry or success-to-accept transition. Rejection preserves the output and evidence and moves the task to `BLOCKED`. Acceptance calls `TaskManager.complete_task_in_session`; it still requires a human completion summary and explicit acceptance-criteria declaration.

## Evidence and validation

`execution_evidence` stores execution/task IDs, operation, provider, model, timestamps, duration, status, result SHA-256, contract version, and deterministic validation checks. The result text is kept in the execution record and is returned only by loopback-only execution queries. Validation checks non-empty bounded output, task/execution linkage, metadata consistency, state coherence, and the result hash. This is structural integrity validation, not an assessment of summary quality. PI does not validate or accept its own result.

The result, evidence, and success event share one transaction. Human review, Task Manager completion or rejection transition, and their events also share one transaction. If a persistence failure occurs after inference but the database remains writable, the service records a failed execution without storing partial result evidence.

## Local AI containment

- The adapter remains loopback-only, selects an installed model by exact local ID, and has no cloud fallback or external credentials.
- PI runs with tools, extensions, MCP, skills, prompt templates, themes, session reuse, and context discovery disabled and offline mode enabled.
- PI receives a fixed summarization instruction and the task description, plus optional bounded, explicitly selected workspace text, as untrusted input. No command, path, repository, or tool is supplied to PI.
- Task input is bounded at 8,192 UTF-8 bytes and workspace context at 16,384 bytes including file labels/separators. Adapter output is bounded by the existing subprocess output cap (default 8 KiB); execution storage allows at most 16,000 UTF-8 bytes.
- Inference is serialized by a thread lock and an OS file lock. The small lock file lives in the configured temporary directory or OS temp directory and is retained so independent processes lock the same file.
- The execution API rejects non-loopback clients. It has no arbitrary-prompt route.

This is an application-level tool restriction, not a Windows sandbox or restricted OS account. A PI/runtime vulnerability would still execute with the backend user's operating-system permissions. Do not expose the backend port to a network. Multi-user authentication is not implemented; operator and reviewer labels are self-declared, explicitly marked unauthenticated, and are not proof of identity.

## Persistence and migration

Alembic revision `0005_execution_evidence` adds `executions`, `execution_evidence`, and `execution_reviews`, with foreign keys to the canonical task UUID and uniqueness constraints for evidence/review per execution. Revision `0006_workspace_context` adds workspace/context snapshots and optional workspace evidence links. Revisions 0001–0005 remain unchanged by Foundation 1H. Downgrading below 0005 destroys execution history, results, evidence, and reviews; downgrading below 0006 also removes workspace/context snapshots and links.

The Workspace Manager performs explicit read-only access to user-selected files; no files or repositories are written. Selected text is intentionally persisted in the local context snapshot for integrity verification and history. No execution or workspace table is accessible to PI. Workspace UI changes are documented in [Workspace Manager](WORKSPACE-MANAGER.md).
