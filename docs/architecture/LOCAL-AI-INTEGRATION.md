# Local AI Integration: PI + Ollama

## Observed machine and tools

Diagnostics were collected on the configured workstation on 2026-12-07. Windows Management Instrumentation queries were denied, so OS identification used the Windows version registry rather than WMI. Registry values were ProductName `Windows 10 Pro`, DisplayVersion `26H2`, build `26300`; the process reports Windows NT 10.0. This report does not infer a different marketing edition from those values.

| Resource | Observed |
|---|---|
| Python | 3.11.9 |
| PI | 1.7.0, managed executable and Node CLI found |
| Node.js | 24.16.0 |
| Ollama CLI/server | 0.40.21; local HTTP version and tags endpoints responded |
| GPU | NVIDIA GeForce RTX 3050, 8192 MiB VRAM |
| System memory | 31.9 GiB total, 18.6 GiB available at diagnostic time |
| Initial Ollama loaded models | None |

Ollama reported these locally installed models:

| Model | Disk size reported by Ollama |
|---|---:|
| `qwen3.5:4b` | 3.3 GB |
| `qwen3.5:9b` | 6.6 GB |
| `qwen2.5-coder:7b` | 4.7 GB |
| `qwen-66k:latest` | 6.6 GB |
| `qwen-32k:latest` | 6.6 GB |

PI's existing user configuration selected provider `ollama` and model `qwen3.5:4b`. Its existing models file also contained cloud model entries. Saturn Nexus does not reuse that provider list during a probe: it creates a temporary PI profile containing only the explicitly selected local model and the loopback endpoint.

## Responsibilities and request flow

1. Saturn Nexus validates settings and requires an HTTP loopback Ollama endpoint.
2. OllamaClient checks `/api/version` and lists `/api/tags` through a proxy-disabled standard-library HTTP client.
3. The selected model must exactly match a locally installed model name.
4. PI CLI discovery validates the installed entrypoint. On Windows the managed PI launcher metadata is read and Node invokes the verified PI JavaScript entrypoint directly; no `.cmd` shell is used.
5. For a probe, Saturn Nexus creates a temporary agent profile and work directory. Its `models.json` contains only provider `ollama`, base URL `http://127.0.0.1:11434/v1` (configurable only to loopback), and the selected model.
6. PI receives a fixed read-only summary prompt. It runs with tools, extensions, MCP, skills, prompt templates, themes, project context, approval, and sessions disabled, in offline startup mode. The process environment excludes provider credentials and proxy variables.
7. The adapter validates a one-line summary and required marker, returns a typed result, logs only run ID/provider/model/status/duration/error category, and deletes the temporary directory.

There is no direct path from PI to SQLite, no Ollama filesystem access, and no model-provided command execution. Foundation 1H can pass file text to PI only after a user explicitly registers, validates, enables, and selects those files for a READY task. The Workspace Manager performs the read; PI still has no direct filesystem, repository, tool, MCP, or shell access. Only the fixed task summarization prompt accepts that bounded context as untrusted data.

The `/api/v1/local-ai/*` routes remain diagnostics only. Fixed task execution and optional workspace-context use are handled by the separately authorized Execution API; there is no arbitrary-prompt endpoint or cloud fallback.

## Configuration

Settings are loaded centrally from environment variables with the `SATURN_` prefix:

| Variable | Default | Purpose |
|---|---|---|
| `SATURN_LOCAL_AI_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Must be HTTP loopback; no credentials, path, query, or fragment. |
| `SATURN_LOCAL_AI_MODEL` | `qwen3.5:4b` | Exact model ID; must exist locally and cannot name a cloud model. |
| `SATURN_LOCAL_AI_OLLAMA_TIMEOUT_SECONDS` | `5` | Bounded Ollama health/model request timeout. |
| `SATURN_LOCAL_AI_PI_COMMAND` | `pi` | One PI executable name/path; command arguments are not accepted. |
| `SATURN_LOCAL_AI_PI_TIMEOUT_SECONDS` | `120` | Maximum PI probe run time. |
| `SATURN_LOCAL_AI_TEMP_DIRECTORY` | system temporary directory | Optional existing absolute directory for isolated run roots. |
| `SATURN_LOCAL_AI_MAX_OUTPUT_BYTES` | `8192` | Independent stdout/stderr cap for PI. |

Invalid configuration produces a typed configuration error; there is no cloud fallback. The temporary PI profile uses a non-secret dummy Ollama API key because the OpenAI-compatible PI provider schema requires the field and local Ollama ignores it. The value exists only in the temporary profile and is deleted with it.

The PI/Ollama compatible endpoint setup follows PI's [model configuration documentation](https://docs.pi.dev/latest/models) and Ollama's [PI integration documentation](https://github.com/ollama/ollama/blob/main/docs/integrations/pi.mdx). The actual installed PI 1.7.0 CLI and the loopback integration were also verified locally; these online docs are references, not a substitute for the local probe.

## API and result handling

- `GET /api/v1/local-ai/health` reports Ollama, PI, and selected-model availability.
- `GET /api/v1/local-ai/models` reports model IDs, sizes, and selected status from local Ollama.
- There is no arbitrary-prompt API operation. The authorized Execution API accepts only existing task text, with an optional context ID created from explicitly selected workspace files.

An internal `ReadOnlyProbeResult` includes provider, model, run UUID, UTC timestamps, duration, status, summary, and safe error code. Result metadata is returned by the service and logged without prompt, model reasoning, credentials, or internal paths. Foundation 1H stores the user-selected context snapshot (including selected file text) and its verifiable manifest in workspace tables; prompts and model reasoning are not persisted.

## Real probe and resource use

A real Saturn Nexus service probe on the selected model succeeded:

- Ollama `0.40.21`; PI `1.7.0`.
- Model `qwen3.5:4b` was installed and selected explicitly.
- Result status `succeeded`; summary: “The Saturn Nexus handles task management independently from execution.”
- Duration measured by the adapter: 6,547 ms on the warmed model.
- Ollama showed approximately 3.9 GB for the running model, 65,536 context, and 100% GPU placement; total GPU memory use peaked at about 5.9 GiB of 8 GiB.
- The model was stopped after the probe; Ollama returned to no loaded models and about 1.37 GiB GPU memory use.

No other inference was running. No model was downloaded, installed, updated, or run simultaneously with another model.

## Limits

- PI runs as a local, no-tools summarizer only. It has no direct project file access, repository editing, memory, or automatic completion. Bounded selected text can be supplied by Saturn Nexus under the separate Foundation 1H read authorization.
- PI's model reasoning is not returned or stored. Probe response validation accepts only one summary line plus the fixed marker and rejects common explicit reasoning tags.
- Probe run results are not persisted in SQLite; only safe result metadata is logged.
- Windows WMI was unavailable to this process, so the OS marketing label remains based on registry data.
- The APIs are intended for loopback use and have no multi-user authentication. Workspace and execution routes enforce loopback clients; start Uvicorn explicitly on `127.0.0.1`.
