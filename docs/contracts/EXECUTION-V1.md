# Execution V1 contract

## Fixed operation

V1 supports only `TEXT_ONLY` summarization. User source text is stored in the task's `description` and must be 1–8,192 UTF-8 bytes. The execution endpoint takes only `{"confirm_task_text": true}`; it does not accept arbitrary prompt text. An authorization records the source description's SHA-256. Execution rejects a changed description before starting PI.

The PI adapter wraps task text as untrusted material in a fixed prompt. It has no direct filesystem or repository access, tools, shell, MCP, extension, skills, cloud model, or external provider. A request may optionally name a `workspace_context_id`; this must be an immutable context created from explicitly selected files in a validated, enabled Workspace Manager and linked to the same active execution and task. The bounded file text is added as untrusted data, not as direct PI file access. Model output must be non-empty, plain text, marked with the expected terminal token, and within configured output bounds.

## Authorization request and response

`POST /api/v1/tasks/{task_id}/authorize-execution`

Request:

```json
{"confirmed": true, "scope": "TEXT_ONLY", "operator_label": "local requester"}
```

The task must be `READY`, belong to an active registered project, contain acceptance criteria and bounded source text. The decision is specific to one task and one newly created `execution_id`; it expires after ten minutes and can be consumed once. The response includes `execution_id`, `authorization_id`, task ID, scope, state and timestamps. Labels are declarations, not authenticated principals.

## Run, inspect, and review

- `POST /api/v1/executions/{execution_id}/run` with `{"confirm_task_text": true}` consumes authorization and performs one local inference. Optional context use is explicit: `{"confirm_task_text":true,"workspace_context_id":"<context UUID>"}`.
- `GET /api/v1/executions/{execution_id}` returns state, result, evidence and optional review.
- `GET /api/v1/tasks/{task_id}/executions?limit=50&offset=0` lists bounded history.
- `POST /api/v1/executions/{execution_id}/review` records a decision.

Accept request:

```json
{"decision":"ACCEPT","reviewer_label":"local requester","completion_summary":"Reviewed the result and confirmed the criteria.","acceptance_criteria_satisfied":true}
```

Reject request:

```json
{"decision":"REJECT","reviewer_label":"local requester","note":"The result needs revision."}
```

Acceptance requires a non-empty human completion summary and explicit criteria confirmation. It calls the existing Task Manager completion service; the model response alone cannot complete a task. A rejection keeps result/evidence and moves the task to `BLOCKED`.

All execution routes are loopback-client-only. The service has no authentication, so labels are returned with `reviewer_identity_authenticated: false`.

## Execution states

| State | Meaning |
|---|---|
| `AUTHORIZED` | Explicit, unconsumed, task-scoped permission; ten-minute expiry. |
| `RUNNING` | One-time permission consumed; adapter has started. |
| `AWAITING_REVIEW` | Result and evidence passed structural validation; task remains in progress. |
| `FAILED` | Adapter, timeout, response, authorization-content, or persistence failure. |
| `REJECTED` | A reviewer explicitly declined a valid result; output is retained. |
| `ACCEPTED` | A reviewer accepted, Task Manager completed the task, and both records committed. |

Maximum consumed attempts per task is two. A fresh authorization is required for every run. There are no automatic retries.

## Evidence V1

One evidence record is stored per execution with execution/task UUIDs, operation, provider/model, start/finish times, duration, execution status, result SHA-256, `execution-v1`, and structural validation checks. When workspace context is used, evidence also records its ID and manifest SHA-256. The context manifest identifies every selected relative path and source-file SHA-256. The normalized result text is stored with the execution record. Prompts and file contents are not written to logs or event payloads; selected file content is stored in the workspace context snapshot. The task description itself remains task data and can be read through the existing local Task API.

The evidence validator recomputes SHA-256 and checks bounded non-empty output, relationship IDs, local provider/model consistency, contract version, and state/review consistency. It says nothing about semantic correctness or whether the human reviewer is authorized.

## Event V1 additions

Foundation 1G registers these event types without changing the V1 envelope:

- `execution.authorized`
- `execution.started`
- `execution.succeeded`
- `execution.failed`
- `execution.reviewed`
- `execution.accepted`
- `execution.rejected`

Foundation 1H additionally registers `workspace.registered`, `workspace.updated`, `workspace.validated`, `workspace.enabled`, `workspace.disabled`, `workspace.inventory_scanned`, and `workspace.context_created`. The context-created event records the context ID/hash and selected relative paths/file hashes, never file contents. Execution events carry execution/task/evidence/review IDs, safe status metadata and result hash, never task source text or result content. Correlation IDs span the use case; causation IDs refer to previously persisted events. Critical task, execution, workspace and context events commit with their corresponding database state.

## Controlled verification procedure

1. Ensure the local Ollama service is running and the configured local model is already installed; do not download a model.
2. Apply `alembic -c alembic.ini upgrade head` to the explicitly configured development database, or use a temporary SQLite database for verification.
3. Create a project and a task whose description is the user-provided source text and whose acceptance criteria are explicit.
4. Move the task to `READY` through Task Manager.
5. Explicitly authorize one execution for the READY task.
6. Optionally register, validate, and enable a workspace, inventory it, and select files to create a context linked to that authorization. Retain its context UUID and manifest hash.
7. POST `{"confirm_task_text": true}` to `/run`, optionally including the linked `workspace_context_id`.
8. Inspect the execution. It must be `AWAITING_REVIEW`, include the result and evidence hash, and leave the task `IN_PROGRESS`.
9. Submit an explicit `ACCEPT` or `REJECT` review. Only acceptance with declared criteria satisfaction completes the task.

Automated tests use temporary SQLite and doubles. The separate real integration evidence in `docs/reports/FOUNDATION-1G-IMPLEMENTATION-REPORT.md` used a temporary database, PI profile and work directory.
