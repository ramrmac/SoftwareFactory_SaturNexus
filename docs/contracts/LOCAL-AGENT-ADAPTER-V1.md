# Local Agent Adapter V1

## Scope

This internal contract lets Saturn Nexus communicate with a local agent environment and model provider without coupling future modules to PI or Ollama. Foundation 1F implements the pair PI + local Ollama. It does not execute project tasks.

## Operations

| Operation | Result |
|---|---|
| `check_health()` | Typed status for PI, Ollama, and the explicitly selected installed model. |
| `get_capabilities()` | Typed declaration that only a read-only summary probe is supported; tools, project file access, and cloud fallback are disabled. |
| `list_available_models()` | Typed, bounded list of local Ollama model IDs and sizes. |
| `run_read_only_probe()` | Typed run ID, provider, model, UTC start/end, duration, state, one-line summary, and optional safe error code. |

The Python `LocalAgentAdapter` Protocol is defined in `backend/app/infrastructure/ai/contracts.py`.

## Error categories

- `configuration_error`
- `ollama_unavailable`
- `model_not_found`
- `pi_not_installed`
- `pi_execution_error`
- `timeout`
- `invalid_response`
- `output_limit_exceeded`
- `execution_busy`

Public results use categories rather than exception traces, process output, configuration paths, credentials, or provider diagnostics that could contain secrets.

## PI + Ollama restrictions

- Ollama URL is HTTP loopback only; urllib proxy discovery is disabled.
- The model ID must match a local `/api/tags` entry and cloud model IDs are rejected.
- PI uses a temporary `models.json` with exactly one provider and one model.
- PI is invoked with argument arrays through Node/PI directly, never `shell=True` or a `.cmd` shell.
- PI tools, extensions, MCP, skills, prompt templates, themes, project context, approval, and sessions are disabled. Startup network operations are disabled.
- Environment passed to PI contains no provider API keys, ambient cloud credentials, or proxy variables.
- Work directory, PI profile, and session path are temporary; the profile is deleted after the operation.
- Stdout/stderr and execution time are bounded. Model output is never interpreted as a command.
- A process-local lock permits one model probe at a time.
- No execution route is exposed over HTTP; diagnostic HTTP endpoints are GET-only.

## Probe result semantics

`succeeded` means PI returned one summary line and the probe marker using the configured local Ollama provider and selected model. It does not mean task execution, independent quality validation, or project changes occurred. Result metadata is returned by the service and safe status fields are logged; no SQLite persistence or Event V1 event is added.
