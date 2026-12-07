# Saturn Nexus

Saturn Nexus es una Software Factory centralizada en preparación. Las fundaciones 1A, 1B y 1C establecen la aplicación mínima, la infraestructura de persistencia SQLite, la identidad de instalación y un registro local de eventos. No incluyen módulos de negocio.

## Stack

- Backend: Python 3.11+, FastAPI, Uvicorn y Pydantic Settings.
- Pruebas backend: Pytest y HTTPX.
- Frontend: React, TypeScript, Vite y npm.
- Persistencia: SQLite con SQLAlchemy 2 y migraciones Alembic.

## Estructura

```text
backend/
  app/                 Aplicación y capas preparadas para crecer
    api/routes/        Endpoints HTTP
    core/              Configuración y aspectos transversales
    modules/           Espacio para módulos de dominio posteriores
    infrastructure/
      persistence/     SQLite, sesiones, migraciones y backup
  migrations/          Revisiones Alembic
  tests/               Pruebas del backend
frontend/
  src/app/             Composición de la interfaz
  src/components/      Componentes compartidos
  src/features/        Secciones de producto posteriores
  src/services/        Cliente centralizado de API
docs/architecture/    Arquitectura
docs/decisions/       Registros de decisiones
docs/contracts/       Contratos de API
docs/reports/         Informes de entrega
data/                  Directorios de ejecución ignorados por Git
scripts/               Scripts de desarrollo
```

## Requisitos

- Python 3.11 o superior.
- Node.js y npm.
- No se requieren Ollama, PI, Docker, un servidor SQLite separado, credenciales ni servicios cloud.

## Iniciar backend

En PowerShell, desde la raíz del repositorio:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
..\scripts\bootstrap-pip.ps1 -PythonPath .\.venv\Scripts\python.exe
python -m pip install -e ".[dev]"
alembic -c alembic.ini upgrade head
    python -m app.modules.factory_identity
uvicorn app.main:app --reload
```

El bootstrap actualiza pip usando TLS de Windows y una verificación SHA-256 del wheel. Consulta la [guía de instalación Python y diagnóstico TLS](docs/PYTHON-DEPENDENCY-INSTALLATION.md). No uses `--trusted-host` ni desactives la validación TLS.

El backend queda disponible en `http://127.0.0.1:8000`. Salud: `http://127.0.0.1:8000/api/v1/health`. OpenAPI y Swagger UI se habilitan en el entorno `development` en `/openapi.json` y `/docs`.

Configuración centralizada por variables de entorno:

| Variable | Valor predeterminado | Descripción |
|---|---|---|
| `SATURN_ENVIRONMENT` | `development` | Entorno; deshabilita OpenAPI fuera de desarrollo. |
| `SATURN_API_V1_PREFIX` | `/api/v1` | Prefijo de la API. |
| `SATURN_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Orígenes permitidos, separados por comas. |
| `SATURN_DATABASE_PATH` | `data/database/saturn_nexus.sqlite3` | Archivo SQLite; rutas relativas se resuelven desde la raíz del repositorio. `:memory:` habilita una base en memoria. |

Importar la aplicación o los módulos de persistencia no crea directorios ni archivos. La conexión/creación se solicita explícitamente con `create_database()`; Alembic crea el archivo al ejecutar una migración. El endpoint `/api/v1/health` no depende de la base.

## Persistencia y migraciones

La configuración, sesiones, metadata, repositorios y backup se describen en [docs/architecture/PERSISTENCE.md](docs/architecture/PERSISTENCE.md). La instalación incluye SQLAlchemy 2 y Alembic. Desde `backend/`, aplica o revierte la revisión:

```powershell
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
alembic -c alembic.ini downgrade base
```

La revisión `0001_initial` solo registra la versión técnica de Alembic; `0002_factory_identity_events` añade la identidad y el event log. Los comandos de migración y creación de identidad son explícitos. `python -m app.modules.factory_identity` es idempotente y registra la identidad y los eventos iniciales en una transacción. Las pruebas usan únicamente rutas temporales.

Las funciones `create_backup`, `verify_integrity` y `restore_backup` usan la API SQLite de backup. La restauración exige destino y ruta activa explícitos, rechaza la base activa y no sustituye un destino existente sin `overwrite=True`.

## Iniciar frontend

Desde la raíz, en otra terminal:

```powershell
cd frontend
npm install
npm run dev
```

Vite sirve la interfaz en `http://localhost:5173`. La URL del backend se configura con `VITE_API_BASE_URL`; el valor predeterminado es `http://127.0.0.1:8000`. Para cambiarla, defina esa variable en el entorno antes de iniciar Vite o use un archivo `.env.local` local (ignorado por Git).

## Pruebas

Desde `backend/`, con el entorno virtual activo:

```powershell
python -m pytest
```

## Implementado

- Aplicación FastAPI con configuración centralizada.
- `GET /api/v1/health`, independiente de persistencia y servicios externos.
- CORS limitado a los orígenes de desarrollo configurados.
- Cliente centralizado del frontend para consultar salud.
- Interfaz inicial que muestra conexión, carga o error sin bloquear la página.
- Pruebas unitarias del endpoint y la configuración de la API.
- Persistencia SQLite explícita con SQLAlchemy 2, sesiones con commit/rollback y migraciones Alembic.
- Verificación de integridad, backup consistente y restauración protegida.
- Identidad persistente de instalación y event log local append-only.
- Consultas `GET /api/v1/factory` y `GET /api/v1/events` con filtros/paginación.

## Fuera de alcance / pendiente

Task Manager is now implemented for the local project registry. Still pending: multi-user authentication, organizations, agents, orchestration, dashboard, PI/Ollama and cloud services. Tasks are managed only; they are not assigned or executed.

La arquitectura de identidad está en [FACTORY-IDENTITY.md](docs/architecture/FACTORY-IDENTITY.md); el event system en [EVENT-SYSTEM.md](docs/architecture/EVENT-SYSTEM.md), con su contrato en [EVENT-ENVELOPE-V1.md](docs/contracts/EVENT-ENVELOPE-V1.md).

## Project Manager

Foundation 1D adds a local project registry. The versioned API can create, retrieve, list with filters, update metadata, archive, and restore projects. Each project is referenced by a stable global_project_id UUID. Project writes and their domain events share one transaction. root_path is metadata only and does not create or modify directories.

See [PROJECT-MANAGER.md](docs/architecture/PROJECT-MANAGER.md) and [Project V1](docs/contracts/PROJECT-V1.md). Endpoints: POST/GET /api/v1/projects, GET/PATCH /api/v1/projects/{global_project_id}, and POST /api/v1/projects/{global_project_id}/archive or /restore. The API is local and has no multi-user authentication.
## Task Manager

Foundation 1E adds project-scoped tasks with stable global_task_id UUIDs, priorities P0-P3, controlled lifecycle transitions, requester-declared completion, and atomic Event V1 records. See docs/architecture/TASK-MANAGER.md and docs/contracts/TASK-V1.md. API routes are under /api/v1/projects/{global_project_id}/tasks and /api/v1/tasks/{global_task_id}. Task management does not execute tasks or assign agents.

## Local AI Integration

Foundation 1F adds read-only PI + local Ollama diagnostics and an internal summary probe with tools disabled. It does not execute project tasks. Diagnostics are available at GET /api/v1/local-ai/health and GET /api/v1/local-ai/models. See docs/architecture/LOCAL-AI-INTEGRATION.md and docs/contracts/LOCAL-AGENT-ADAPTER-V1.md for local-only SATURN_LOCAL_AI_* configuration and probe restrictions.

## Foundation 1G: controlled local execution

Foundation 1G adds one task-scoped `TEXT_ONLY` summarization flow through PI and local Ollama. A task must be READY, belong to an active project, contain bounded source text in its description, and have acceptance criteria. Execution requires a one-use explicit authorization, persists a result and SHA-256 evidence, then waits for an explicit review. Only a human ACCEPT declaration can call Task Manager completion. Execution routes accept loopback clients only; operator/reviewer labels are self-declared because authentication is not implemented. There is no arbitrary-prompt, file, repository, shell, tool, or cloud execution route.

API routes: POST `/api/v1/tasks/{task_id}/authorize-execution`; POST `/api/v1/executions/{execution_id}/run` with `{"confirm_task_text":true}`; GET `/api/v1/executions/{execution_id}`; GET `/api/v1/tasks/{task_id}/executions`; POST `/api/v1/executions/{execution_id}/review`. Migration `0005_execution_evidence` adds execution, evidence and review tables. See [execution architecture](docs/architecture/EXECUTION-ARCHITECTURE.md), [Execution V1](docs/contracts/EXECUTION-V1.md), and [Foundation 1G report](docs/reports/FOUNDATION-1G-IMPLEMENTATION-REPORT.md).
