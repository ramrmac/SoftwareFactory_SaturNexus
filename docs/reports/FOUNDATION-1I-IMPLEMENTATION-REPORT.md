# FOUNDATION 1I — IMPLEMENTATION REPORT: AGENT MANAGER

**Proyecto:** Saturn Nexus  
**Fundación:** 1I — Agent Manager  
**Fecha:** 2026-12-07  
**Rama:** `main`  
**Veredicto:** `PENDING_REAUDIT` (Correcciones D.O.S. 018 aplicadas; pendiente de auditoría independiente)

---

## 1. Resumen Ejecutivo

Se implementó **Foundation 1I: Agent Manager** en Saturn Nexus como una capa modular de registro, administración de perfiles, declaración de capacidades y selección determinista de agentes, preservando intactos los mecanismos de seguridad y el flujo controlado `TEXT_ONLY` de las fundaciones 1A–1H.

- **PI + Ollama Local (`pi-ollama-local`)** es el único agente ejecutor inicial registrado (de forma explícita e idempotente).
- La selección de agentes (`AgentSelectionService`) es **100% determinista** y actúa exclusivamente como **propuesta**; **no ejecuta inferencias** ni **elude la autoridad de `PolicyManager`**.
- Se mantiene el modelo local single-user con protección HTTP de loopback (`Host`, `Origin`, peer loopback) de Foundation 1H.

---

## 2. Arquitectura Implementada

El módulo `backend/app/modules/agent_manager/` encapsula toda la lógica de dominio y persistencia:

- **Agent Registry & Service (`service.py`, `repository.py`):** Registro transaccional con UUID estable (`global_agent_id`), `slug` único, estados controlados (`ENABLED` / `DISABLED`), actualización de metadatos permitidos y bloqueo explícito contra auto-modificación por parte de agentes (`ActorType.AGENT`).
- **Agent Profile (`contracts.py`, `models.py`):** Esquema estricto (`AgentProfileConfig` con `extra="forbid"`), rechazo de claves sensibles o comandos arbitrarios (`password`, `secret`, `apikey`, `token`, `command`, `shell`, `executable`, `subprocess`, `plugin`), versionado de configuración (`configuration_version`) e indicador `is_valid`.
- **Agent Capability Registry (`capabilities.py`):** Catálogo explícito de capacidades (`TEXT_ONLY` implementada; `STRUCTURED_OUTPUT` conocida pero no implementada) y rechazo estricto de capacidades desconocidas o prohibidas (`CODE_EXECUTION`, `TERMINAL`, `FILE_WRITE`, `REPOSITORY_ACCESS`, `PARALLEL_EXECUTION`). Un agente `DISABLED` nunca expone capacidades como ejecutables.
- **Agent Selection Service (`selection.py`):** Evaluación determinista ordenada por `(slug, global_agent_id)` que verifica estado `ENABLED`, validez del perfil, proveedor/adaptador implementado (`ollama` / `pi`), capacidades disponibles, `execution_mode`, `allowed_provider` y `PolicyManager` cuando se especifica `task_id`.
- **Inicialización explícita (`__main__.py` y `POST /api/v1/agents/initialize-default`):** Registro idempotente de `pi-ollama-local` sin escrituras implícitas al importar módulos.

---

## 3. Archivos Creados y Modificados

### Creados
- `backend/app/modules/agent_manager/__init__.py`
- `backend/app/modules/agent_manager/__main__.py`
- `backend/app/modules/agent_manager/contracts.py`
- `backend/app/modules/agent_manager/exceptions.py`
- `backend/app/modules/agent_manager/models.py`
- `backend/app/modules/agent_manager/repository.py`
- `backend/app/modules/agent_manager/capabilities.py`
- `backend/app/modules/agent_manager/service.py`
- `backend/app/modules/agent_manager/selection.py`
- `backend/migrations/versions/0007_agent_registry.py`
- `backend/app/api/routes/agents.py`
- `backend/tests/test_agent_manager.py`
- `frontend/src/components/AgentManagerDashboard.tsx`
- `docs/reports/FOUNDATION-1I-IMPLEMENTATION-REPORT.md`

### Modificados
- `backend/app/modules/event_system/contracts.py` (6 tipos de evento de agente en `SUPPORTED_EVENT_TYPES`)
- `backend/app/modules/execution_manager/contracts.py` (campo opcional `agent_id: UUID | None = None` en `AuthorizationRequest`)
- `backend/app/modules/orchestrator/service.py` (método `propose_agent_for_task` y verificación opcional `_verify_authorized_agent` en `authorize`)
- `backend/migrations/env.py` (registro de modelos de `agent_manager` para Alembic)
- `backend/app/main.py` (inclusión de `agents_router`)
- `frontend/src/services/api.ts` (cliente tipado para `/api/v1/agents`)
- `frontend/src/app/App.tsx` (integración de `AgentManagerDashboard` y etiqueta `FOUNDATION 1I`)
- `backend/tests/test_task_manager.py` (actualización de aserción de revisión Alembic `head` a `0007_agent_registry`)
- `backend/tests/test_workspace_manager.py` (actualización de aserción de revisión Alembic `head` a `0007_agent_registry`)

---

## 4. Modelo de Datos y Migración `0007_agent_registry`

Migración reversible (`down_revision = "0006_workspace_context"`) con tres tablas:

1. `agents`: `id` (PK), `global_agent_id` (UUID único), `slug` (único), `name`, `description`, `agent_type`, `provider`, `status` (`CHECK IN ('ENABLED', 'DISABLED')`), `config_json`, `created_at`, `updated_at`.
2. `agent_profiles`: `id` (PK), `global_agent_id` (FK `agents.global_agent_id` `ON DELETE RESTRICT`, único), `provider_id`, `adapter_id`, `model_id`, `execution_mode`, `configuration_version` (`>= 1`), `configuration_json`, `is_valid`, `created_at`, `updated_at`.
3. `agent_capabilities`: `id` (PK), `global_agent_id` (FK `agents.global_agent_id` `ON DELETE RESTRICT`), `capability_code`, `description`, `available`, `created_at`, `updated_at`, `UNIQUE(global_agent_id, capability_code)`.

No se modificaron las migraciones `0001`–`0006` ni la tabla `executions` de Foundation 1G.

---

## 5. Contratos Públicos y API REST

Rutas expuestas bajo `/api/v1/agents` (todas protegidas por `require_loopback_client` y `LocalRequestSecurityMiddleware`):

- `GET /api/v1/agents`
- `POST /api/v1/agents`
- `POST /api/v1/agents/initialize-default`
- `POST /api/v1/agents/select`
- `GET /api/v1/agents/{agent_id}`
- `PATCH /api/v1/agents/{agent_id}`
- `POST /api/v1/agents/{agent_id}/enable`
- `POST /api/v1/agents/{agent_id}/disable`
- `GET /api/v1/agents/{agent_id}/capabilities`
- `PATCH /api/v1/agents/{agent_id}/capabilities`
- `GET /api/v1/agents/{agent_id}/profile`
- `PATCH /api/v1/agents/{agent_id}/profile`

Eventos emitidos mediante `EventService`: `agent.registered`, `agent.updated`, `agent.enabled`, `agent.disabled`, `agent.profile.updated`, `agent.capabilities.updated`.

---

## 6. Dashboard

Se agregó `AgentManagerDashboard.tsx` en React + TypeScript:
- Listado de agentes registrados con estado, proveedor, modelo y botón de inicialización idempotente de `PI + Ollama Local`.
- Acciones de habilitar/deshabilitar agente.
- Vista detallada de perfil no sensible y capacidades declaradas (`available`, `implemented`, `executable`).
- Evaluador determinista de compatibilidad (`/api/v1/agents/select`) con nota explícita de que es solo una propuesta.
- Manejo explícito de errores de API mediante alertas visibles.

---

## 7. Integración con PI + Ollama y Policy Manager

- `Orchestrator.propose_agent_for_task` delega en `AgentSelectionService.select_agent` sin ejecutar ni autorizar.
- `Orchestrator.authorize` acepta opcionalmente `agent_id` en `AuthorizationRequest`; si se especifica, verifica que el agente exista, esté `ENABLED`, tenga perfil válido `ollama/pi/TEXT_ONLY` y capacidad `TEXT_ONLY` ejecutable; de lo contrario lanza `ExecutionPolicyError`.
- `PolicyManager` mantiene autoridad exclusiva sobre la autorización de tareas (`READY`, criterios de aceptación, proyecto activo y límites de reintentos).
- No se modificó el adaptador `LocalAiIntegrationService` ni se crearon adaptadores paralelos.

---

## 8. Pruebas Ejecutadas y Resultados

- **Pruebas focalizadas (`backend/tests/test_agent_manager.py`):** `8 passed in 3.75s` (SQLite temporal en `tmp_path`, sin tocar base real).
- **Suite completa backend (`backend/tests`):** `149 passed, 1 skipped` (`20.89s`; el único skip es `test_workspace_manager.py:229` por disponibilidad de symlinks en Windows).
- **Build frontend (`npm run build` / `tsc -b && vite build`):** `✓ 35 modules transformed`, `✓ built in 435ms`, 0 errores.

---

## 9. Estado Git

- **Inicial:** Rama `main`, árbol de trabajo limpio.
- **Final:** Rama `main`, sin commits ni pushes realizados (cambios listos para revisión).

---

## 10. Limitaciones Conocidas y Riesgos Residuales

- **Limitaciones:** Solo existe un proveedor/adaptador real implementado (`ollama` / `pi`) y una sola capacidad ejecutable (`TEXT_ONLY`). La persistencia de `global_agent_id` dentro de `executions` se dejó para una extensión futura cuando se habiliten múltiples ejecutores, manteniendo 100% intacta la tabla `executions` de 1G.
- **Riesgos residuales:** Si se agregan nuevos proveedores en fundaciones futuras, deberán implementar su adaptador verificado y ampliar `IMPLEMENTED_PROVIDERS` / `IMPLEMENTED_ADAPTERS` antes de poder habilitarse.

---

## 11. Correcciones D.O.S. 018 (Resolución de Bloqueos de Auditoría D.O.S. 017)

### 11.1 Hallazgos Originales
1. `AuthorizationRequest.agent_id` era opcional, permitiendo autorizar ejecuciones sin pasar por Agent Manager.
2. `config_json` y `configuration_json` (incluyendo `notes`) permitían almacenar texto libre o estructuras arbitrarias con riesgo de credenciales en valores.
3. El `model_id` declarado en `AgentProfile` podía divergir del modelo efectivo configurado para el adaptador local PI + Ollama.
4. `AgentSelectionService` aceptaba `task_type` sin validarlo contra las capacidades realmente implementadas.
5. No existía un vínculo persistente y de un solo uso entre la propuesta de selección y la autorización posterior.

### 11.2 Solución Aplicada
- **Corrección A (Agent Manager obligatorio en autorización):** `AuthorizationRequest.proposal_id` es ahora obligatorio (`UUID`). `ExecutionManager.authorize` consume atómicamente la propuesta mediante `AgentManagerService.consume_proposal_in_session(...)` y `ExecutionManager.execute` revalida en sesión mediante `AgentManagerService.validate_execution_in_session(...)` que el agente siga habilitado, con perfil válido y misma versión antes de ejecutar. `PolicyManager` conserva su autoridad sobre la tarea.
- **Corrección B (Configuración cerrada sin valores arbitrarios):** Se eliminaron `config_json`, `configuration_json` y `notes` de los contratos de entrada y respuesta (`AgentCreate`, `AgentUpdate`, `AgentProfileInput`, `AgentProfileUpdate`, `AgentProfileResponse`, `AgentResponse`), y la migración `0008` limpia los payloads heredados en `agents.config_json` y `agent_profiles.configuration_json` a `{}`.
- **Corrección C (Coherencia de modelo declarado y ejecutado):** `AgentManagerService`, `AgentSelectionService` y `ExecutionManager` validan que `AgentProfile.model_id` coincida exactamente con `LocalAiConfig.from_settings(get_settings()).model_id` y con `health.selected_model` del adaptador tanto al seleccionar como al autorizar y ejecutar.
- **Corrección D (Validación estricta de `task_type`):** `AgentSelectionService` valida `task_type` contra `TASK_CAPABILITIES` (`{"TEXT_ONLY": frozenset({"TEXT_ONLY"})}`), rechazando tipos desconocidos, no implementados o combinaciones de capacidad incompatibles.
- **Corrección E (Vínculo verificable propuesta–autorización):** Se agregó la tabla `agent_proposals` con expiración (`PROPOSAL_LIFETIME = 5 minutos`), huella SHA-256 de la descripción de la tarea, `task_type`, `required_capability`, `profile_version`, `model_id` y consumo atómico (`consumed_at`) al autorizar; las columnas `global_agent_id`, `global_proposal_id` y `agent_profile_version` en `executions` enlazan cada ejecución con su propuesta y perfil.

### 11.3 Archivos Modificados / Creados en D.O.S. 018
- **Migración nueva:** `backend/migrations/versions/0008_agent_execution_proposals.py` (reversible; no modifica `0001`–`0007`).
- **Backend:** `backend/app/modules/agent_manager/contracts.py`, `backend/app/modules/agent_manager/models.py`, `backend/app/modules/agent_manager/repository.py`, `backend/app/modules/agent_manager/selection.py`, `backend/app/modules/agent_manager/service.py`, `backend/app/modules/execution_manager/contracts.py`, `backend/app/modules/execution_manager/models.py`, `backend/app/modules/execution_manager/service.py`, `backend/app/modules/orchestrator/service.py`, `backend/migrations/env.py`.
- **Frontend:** `frontend/src/components/AgentManagerDashboard.tsx`, `frontend/src/services/api.ts`.
- **Pruebas:** `backend/tests/test_agent_manager.py`, `backend/tests/test_execution_manager.py`, `backend/tests/test_task_manager.py`, `backend/tests/test_workspace_manager.py`.

### 11.4 Pruebas Ejecutadas y Resultados
- **Pruebas focalizadas (`backend/tests/test_agent_manager.py`):** `13 passed in 5.40s` (incluye migración `0008` reversible, configuración cerrada, coincidencia de modelo, `task_type`, vínculo y consumo único de propuesta, expiración, mutación de tarea y seguridad HTTP 1H).
- **Suite completa backend (`backend/tests`):** `155 passed in 24.34s` (0 fallos, sin escrituras en bases reales).
- **Build frontend (`npm run build` / `tsc -b && vite build`):** `✓ 35 modules transformed`, `✓ built in 478ms`, 0 errores.

### 11.5 Limitaciones Residuales
- El único proveedor/adaptador y modo ejecutable sigue siendo `ollama` / `pi` con `TEXT_ONLY`.
- Las evaluaciones informativas de selección sin `task_id` no generan `proposal_id` y no pueden utilizarse para autorizar ejecuciones.

### 11.6 Estado Git
- **Inicial (al iniciar D.O.S. 018):** Rama `main` con cambios previos de 1I + correcciones D.O.S. 018 en progreso y `frontend/tsconfig.tsbuildinfo` conservado.
- **Final:** Rama `main`, sin commits ni pushes; cambios pendientes de revisión del usuario y nueva auditoría independiente.
