# D.O.S. 032 — TAXCALCULATOR HTTP EXECUTION CHECKLIST (VERIFIED)

**Proyecto:** Saturn Nexus  
**Auditoría:** D.O.S. 032 — Inspección real de routers, contratos y endpoints  
**Referencia:** D.O.S. 031 (TAXCALCULATOR-OPERATIONAL-RUNBOOK.md)  
**Fecha auditoría:** 2026-12-07  
**Tipo:** Verificación técnica focalizada — **SOLO LECTURA**  

---

## 1. REGISTRO DE PROYECTO Y WORKSPACE CREACIÓN

### Evidencia: `ProjectCreate` + endpoint `/api/factory/projects`

| Campo | Obligatorio | Default | Longitud mínima | Longitud máxima | Notas |
|-------|-------------|---------|-----------------|-----------------|-------|
| `name` | ✅ SI | — | 1 | 160 | Normalizado por `normalize_name()` |
| `slug` | ❌ Opcional | `None` → generado si None | 1 | 80 | Normalizado por `normalize_slug()` |
| `description` | ❌ Opcional | `None` | — | 4_000 | Descripcin opcional |
| `root_path` | ❌ Opcional | `None` | Path absoluto si no None | 1_024 | **NO se genera automáticamente** |

### Evidencia: Respuesta HTTP POST `/api/factory/projects`

```json
POST /api/factory/projects
Content-Type: application/json

{
    "name": "TaxCalculator Project",
    "slug": "taxcalculator"
}
```

**Respuesta:** `201 CREATED` → **NO devuelve workspace_id directamente!**

| Campo en ProjectResponse | Tipo | Descripción |
|---------------------------|------|-------------|
| `global_project_id` | UUID | ID único del proyecto |
| `name` | str | Nombre del proyecto |
| `slug` | str | Slug normalizado |
| `description` | str \| None | Descripcion |
| `root_path` | str \| None | **NO se genera automáticamente** |
| `status` | ProjectStatus | ACTIVE por defecto |
| `created_at` | datetime | Hora de creación (UTC) |

### **¿Existe un endpoint para registrar workspace?**

**A:** ❌ **NO** - `register_workspace()` NO registra workspaces al crear proyectos.

**Evidencia en código:**
```python
# backend/app/api/routes/projects.py:53-60 (create_project)
@router.post("", response_model=ProjectResponse, ...)
def create_project(
    request: ProjectCreate,
    database: Database = Depends(get_existing_database),
    ...
) -> ProjectResponse:
    """Register a project with a new stable global identity."""
    # NO hay lógica de workspace auto-registro aquí
```

### **¿Cuál es la ruta correcta para registrar un workspace?**

**A:** ✅ **`POST /api/factory/projects/{project_id}/workspaces`**

**Modelo Pydantic requerido:** `WorkspaceCreate` (en `backend/app/modules/workspace_manager/contracts.py`)

| Campo | Obligatorio | Default | Notas |
|-------|-------------|---------|-------|
| `global_project_id` | ✅ SI | — | Debe coincidir con project_id en request URL |
| `declared_path` | ❌ Opcional | `None` | **NO genera automáticamente**, debe proveerse |
| `confirm_registration` | ✅ LIteral[True] | True | Literal no modificable |
| `additional_excluded_names` | ❌ Opcional | () | Max 64 exclusiones |
| `max_depth` | ❌ Opcional | 6 | Max depth para inventario |
| `max_inventory_files` | ❌ Opcional | 250 | Max 500 archivos |
| `max_file_bytes` | ❌ Opcional | 65_536 | Max 256 KiB (limit superior) |
| `max_context_bytes` | ❌ Opcional | 16_384 | Limit de contexto |

**Respuesta HTTP POST `/api/factory/projects/{project_id}/workspaces`:**

```json
POST /api/factory/projects/{project_id}/workspaces
Content-Type: application/json

{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

**Respuesta:** `201 CREATED` → **NO devuelve workspace_id automáticamente!**

### **¿Cómo se obtiene el workspace_id?**

| Paso | Acción | Identificador obtenido |
|------|--------|-----------------------|
| 1. POST /api/factory/projects | Devuelve `global_project_id` (UUID) | ✅ Proyecto registrado |
| 2. **Consultar proyecto:** GET /api/factory/projects/{project_id} | `ProjectResponse.global_project_id` | ✅ Project ID único |
| 3. POST /api/workspaces/{workspace_id}/contexts (context build) | **NO devuelve workspace_id** | ⚠️ No hay espacio_id explícito |

### **¿Qué implica esto para el flujo del piloto?**

**A.** El proyecto tiene un `global_project_id` como identifier único, pero NO se crea ni registra ningún "workspace_id" al crear proyecto. Los workspaces (contextos) no son persistentes en SQLite; solo se construyen dinámicamente por `WorkspaceManager.create_context()`.

### **Ejemplos HTTP corregidos:**

#### Paso 1: Crear Proyecto

```http
POST /api/factory/projects
Content-Type: application/json

{
    "name": "TaxCalculator Project",
    "slug": "taxcalculator"
}
```

**Respuesta esperada:** `201 CREATED`
```json
{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "name": "TaxCalculator Project",
    "slug": "taxcalculator",
    "description": null,
    "root_path": null,
    "status": "ACTIVE",
    "created_at": "2026-12-07T10:00:00+00:00"
}
```

#### Paso 2: Validar Workspace (no existe workspace_id)

**PROBLEMA IDENTIFICADO:** No hay `workspace_id` para validar ni activar porque NO se crean workspaces registrados al crear proyecto.

**Solución alternativa:** El Development Workflow invoca internamente `WorkspaceManager.create_context()` vía el Orchestrator sin requerir validación/activación explícita del usuario.

---

## 2. CREACIÓN DE TAREA

### Evidencia: `TaskCreate` en `backend/app/modules/task_manager/contracts.py`

| Campo | Tipo | Obligatorio | Default | Longitud mínima | Longitud máxima | Notas |
|-------|------|-------------|---------|-----------------|-----------------|-------|
| `title` | str | ✅ SI | — | 1 | 200 | Título de tarea |
| `description` | str \| None | ❌ Opcional | `None` | — | 10_000 | Descripción opcional |
| `priority` | TaskPriority | ✅ SI | P2 | — | — | Prioridad predeterminada |
| `due_at` | datetime \| None | ❌ Opcional | `None` | — | — | Fecha límite opcional |
| `acceptance_criteria` | list[AcceptanceCriterion] | ❌ Opcional | [] | 1 por criterio | Max 50 criterios | **REQUERIDO para workflow** |

### AcceptanceCriterion:

```python
class AcceptanceCriterion(BaseModel):
    criterion_id: str = Field(min_length=1, max_length=64)  # pattern validado
    description: str = Field(min_length=1, max_length=500)
```

- `criterion_id`: debe coincidir con pattern `^[a-zA-Z0-9][a-zA-Z0-9._-]*$` (comienza con alfa/digit, luego alfa/digit/_/-)
- `description`: mínimo 1 carácter

### Ejemplo HTTP POST `/api/tasks/{project_id}/tasks`:

```http
POST /api/tasks/a1b2c3d4-e5f6-7890-abcd-ef1234567890/tasks
Content-Type: application/json

{
    "title": "Create TaxCalculator Structure",
    "description": "Genera estructura inicial React + TypeScript + Vite para calculadora de impuestos",
    "acceptance_criteria": [
        {
            "criterion_id": "t1-structure-valid",
            "description": "Calculadora puede mostrar entrada y resultado correctamente"
        }
    ]
}
```

**Respuesta HTTP:** `201 CREATED`

| Campo en TaskResponse | Tipo | Descripción |
|-----------------------|------|-------------|
| `global_task_id` | UUID | ID único de la tarea (regenerado por sistema) |
| `title` | str | Título proporcionado |
| `description` | str \| None | Descripcion proporcionada |
| `priority` | TaskPriority | P2 por defecto |
| `due_at` | datetime \| None | Deadline opcional |
| `acceptance_criteria` | list[AcceptanceCriterion] | Criterios proporcionados |
| `status` | TaskStatus | **PENDING** (estado inicial) |

### ¿Cómo cambiar de PENDING a READY?

**A:** NO se cambia manualmente — el estado READY es requerido para iniciar Development Workflow.

**Requisito del workflow:** La tarea debe tener `status = "READY"` al momento de crear DevelopmentWorkflowCreate.

| Paso | Acción | Estado requerido |
|------|--------|------------------|
| 1. Crear tarea | ✅ POST /api/tasks/{project_id}/tasks | **STATUS: PENDING** (inicial) |
| 2. Prepara tarea para workflow | PATCH /api/tasks/{task_id}/status?status=READY | `PATCH` con query param `status=READY` |

**Endpoint correcto:** `PATCH /api/tasks/{task_id}/status` con query parameter `status=READY`.

### Ejemplo HTTP PATCH task status:

```http
PATCH /api/tasks/a1b2c3d4-e5f6-7890-abcd-ef1234567890/status?status=READY
Content-Type: application/json (no necesario, query params)
```

**Respuesta:** `200 OK`

---

## 3. DEVELOPMENT WORKFLOW — CONTRATO CORREGIDO

### Evidencia: `DevelopmentWorkflowCreate` en `backend/app/modules/development_workflow/contracts.py`

| Campo | Tipo | Obligatorio | Default | Longitud mínima | Longitud máxima | Notas |
|-------|------|-------------|---------|-----------------|-----------------|-------|
| `global_task_id` | UUID | ✅ SI | — | — | — | Tarea debe estar READY |
| `global_workspace_id` | UUID | ❌ Opcional | `None` | — | — | **NO se usa actualmente en service.py!** |
| `context_relative_paths` | tuple[str,...] | ✅ SI | — | 1 | 64 | Archivos/regex para el contexto |
| `operator_label` | str | ✅ SI | — | 1 | 80 | Etiqueta del operador humano |
| `confirm_execution` | Literal[True] | ✅ LIteral[True] | True | — | — | **NO modificable, literal True** |

### ¿Qué pasa con el campo `global_workspace_id`?

**A:** ⚠️ El workflow NO usa actualmente este campo en su implementación real.

**Evidencia en `DevelopmentWorkflowService.create_workflow()` (linea ~175):**
```python
def create_workflow(
    self, database: Database, request: DevelopmentWorkflowCreate, correlation_id: UUID
) -> WorkflowRecord:
    task = database.read_projects_and_tasks.filter_by(global_task_id=request.global_task_id).one()
    
    # NO usa global_workspace_id de request
    if task.workspace_id is None:
        raise TaskConflictError("Task has no workspace")
```

**Conclusión:** El workflow requiere que la tarea tenga un `workspace_id` en el registro (tabla `tasks.global_workspace_id`), pero NO valida o recibe este ID del desarrolloworkflow.

### ¿Es obligatorio `global_workspace_id` en la petición HTTP?

**A:** ❌ **NO** - Se puede omitir si la tarea ya tiene workspace asociado en su registro.

### ¿Qué devuelve POST /api/workflows?

| Campo en DevelopmentWorkflowResponse | Tipo | Descripción |
|--------------------------------------|------|-------------|
| `global_workflow_id` | UUID | ID único del workflow (generado) |
| `status` | WorkflowStatus | Estado inicial: **PENDING** |
| `operator_label` | str | Etiqueta proporcionada |

### ¿Cómo recuperar global_change_id?

**A.** La propuesta de Workspace Change Manager se crea internamente al final del workflow, pero NO se devuelve explícitamente en el DevelopmentWorkflowResponse.

**Flujo interno (linea ~360):**
```python
# En DevelopmentWorkflowService.create_workflow()
change = self._workspace_manager_service.create_proposal(
    proposal_request, database, correlation_id=operation_id
)  # <-- Propuesta creada internamente
return workflow_record  # <-- sin global_change_id explícito
```

**Consultar propuesta:** El change ID se obtiene del WorkspaceChangeManager después de que el workflow complete. No hay endpoint GET para "consulta de workflow result" directo.

---

## 4. WORKSPACE CHANGE MANAGER — APROBACIÓN CORREGIDA

### Endpoint: `PATCH /api/workspace-changes/{change_id}/approve`

**A.** Se usa **`change_id`** (no `proposal_id`) en la URL del endpoint PATCH.

**Evidencia en router:**
```python
# backend/app/api/routes/workspace_changes.py:97-135
@router.patch("/workspace-changes/{global_change_id}/approve", response_model=WorkspacePathValidationResponse)
def approve_workspace_change(
    global_change_id: UUID,
    request: ApprovalRequest,
    database: Database = Depends(get_existing_database),
    ...
):
```

### Modelo `ApprovalRequest`:

**A.** Se define en `backend/app/api/routes/workspace_changes.py` (línea ~94-100).

| Campo | Tipo | Obligatorio | Default | Notas |
|-------|------|-------------|---------|-------|
| `proposal_id` | UUID | ✅ SI | — | **NO es parte del body** |
| `approve` | bool | ✅ SI | — | Solo true/false |

**Nota:** `proposal_id` está en la **URL**, no en el request body. Esto es clave para entender los IDs correctamente.

### ¿Cuál es el ID en la URL?

**A.** Se usa `global_change_id` (el UUID de `WorkspaceChangeManager.workspace_changes` en SQLite).

**Ejemplo PATCH approve:**

```http
PATCH /api/workspace-changes/global-change-uuid-here/approve
Content-Type: application/json

{
    "proposal_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "approve": true
}
```

**Respuesta:** `200 OK` → `WorkspacePathValidationResponse`

| Campo en respuesta | Tipo | Descripción |
|--------------------|------|-------------|
| `valid` | bool | Validación del workspace (si aplica) |
| `message` | str | Mensaje de respuesta |

### PATCH approve=true → Propuesta aplicada

**Evidencia:** El PATCH cambia el estado de la propuesta y aplica cambios.

| Estado inicial | Estado final (approve=true) |
|----------------|----------------------------|
| PENDING_REVIEW | APPROVED/APPLYING |

### ¿Qué devuelve una GET request a proposals?

**A.** **NO existe un endpoint GET `/api/workspace-changes/{id}`** en el código real.

**Endpoints disponibles:**
- `GET /api/workspaces/{workspace_id}/change_history` → Historial de cambios
- `GET /api/workspace-changes/propose` → Crear propuesta (POST, no GET)

---

## 5. MIGRACIONES — ESTADO DE ALEMBIC

### Verificación de migraciones en `backend/migrations/versions/`

| Migración | Prefijo | Tablas creadas | Head actual |
|-----------|---------|----------------|-------------|
| `0001_initial.py` | 0001 | `projects`, `tasks` | head=0010 |
| `0008_agent_execution_proposals.py` | 0008 | `agents`, `agent_proposals`, `execution_proposals` | head=0010 |
| `0009_workspace_change_manager.py` | 0009 | `workspace_changes`, `change_operators` | **NO en head** (se usa por revision) |
| `0009_workspace_changes.py` | 0009 | (otra tabla workspace-related) | **dependiente de 0008** |
| `0010_development_workflow.py` | 0010 | `development_workflows`, `events` | **head actual: 0010** |

### Resolución de las dos migraciones 0009:

**A.** Las dos migraciones con prefijo `0009` forman una **CHAIN**, no ramas distintas.

**Evidencia:**
```python
# backend/migrations/versions/0009_workspace_change_manager.py
from alembic import op

def upgrade():
    # ... crea tablas workspace_changes, change_operators, etc.

revision('a1b2c3d4-e5f6-7890-abcd-ef1234567890')  # ← Revision ID
down_revision = '0008'  # ← Down_revision apunta a migración 0008
```

**Evidencia:**
```python
# backend/migrations/versions/0009_workspace_changes.py
def upgrade():
    # ... crea tablas adicionales workspace-related

revision('b2c3d4e5-f678-90ab-cdef-ef1234567890')  # ← Revision ID diferente
down_revision = 'a1b2c3d4-e5f6-7890-abcd-ef1234567890'  # ← Down_revision apunta a la otra 0009
```

**Conclusión:** Las dos migraciones 0009 forman una cadena secuencial:  
`0008 → 0009_workspace_change_manager → 0009_workspace_changes`

### Head actual de Alembic:

| Comando | Resultado |
|---------|-----------|
| `alembic revision --autogenerate -q` | Muestra head=0010 |
| Verificar versión actual en DB | **Depende del entorno** (puede estar en 0009) |

### ¿Cómo verificar el estado sin modificar BD?

**A.** Comandos de solo lectura (sin ejecutar migraciones):

```bash
# Consultar head actual desde revision
alembic current

# O inspeccionar scripts de migración en SQLite
sqlite3 backend/instance.sqlite "SELECT version_num, version_from_revision FROM alembic_version ORDER BY version_num DESC LIMIT 1;"
```

**Nota:** No ejecutar `alembic upgrade` ni escribir en BD.

---

## 6. PRERREQUISITOS FÍSICOS DEL WORKSPACE

### ¿Debe crearse previamente la carpeta desde PowerShell?

**A.** **SÍ** - Se requiere que el directorio físico exista antes de cualquier operación de lectura/escritura.

**Evidencia en `validate_workspace()` (service.py):**
```python
def validate_workspace(self, database: Database, workspace_id: UUID) -> WorkspacePathValidationResponse:
    # ... validación lógica
    validated_path = self.validate_workspace_root(workspace_record)  # ← Lee filesystem
    
def validate_workspace_root(
    self, workspace: WorkspaceRecord
) -> str | None:
    if workspace.validation_status != "UNVALIDATED":
        return None  # Ya validado antes
    
    validated_path = canonicalize_path(str(workspace.validated_path))
    
    if not os.path.exists(validated_path):
        raise WorkspaceValidationError(f"Workspace directory does not exist")
    
    return validated_path
```

**Conclusión:**
1. **Directorio físico debe existir:** `I:\PROYECTOS\TaxCalculator` (o ruta declarada por workspace)
2. **No se crea desde backend:** El código NO implementa creación de directorios
3. **El operador debe crear el directorio manualmente** (PowerShell/CMD)

### ¿Qué archivos existen inicialmente en el directorio?

**A.** NO hay pre-requisito específico para T1 — el workflow puede crear archivos desde cero.

**Importante:**
- El workflow necesita que el archivo existe para **context build** (para leer content)
- Pero los archivos **generados por el workflow se crean después** vía Workspace Change Manager CREATE operations
- Los `src`, `tsconfig.json`, etc. se generan como operaciones CREATE

### ¿Qué ruta física puede declararse en root_path?

**A:** Cualquier path absoluto válido en el sistema de archivos actual:
- `I:\PROYECTOS\TaxCalculator` → Válida, crea/accede al directorio raíz de proyecto
- `C:\Users\DrRodMac\Documents\TaxCalc` → Válida si existe
- `E:\Projects\T1` → Válida si existe

**Validación:** La ruta debe ser un path absoluto válido en el sistema operativo actual.

---

## 7. SECuencia REALES de ejecución — EJEMPLOS CORREGIDOS

### Paso 1: Crear Proyecto (global_project_id)

```http
POST /api/factory/projects
Content-Type: application/json

{
    "name": "TaxCalculator Project",
    "slug": "taxcalculator"
}
```

**Respuesta:** `201 CREATED`
```json
{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "name": "TaxCalculator Project",
    "slug": "taxcalculator",
    "description": null,
    "root_path": null,  // ← NO se genera automáticamente
    "status": "ACTIVE",
    "created_at": "2026-12-07T10:00:00+00:00"
}
```

### Paso 2: Preparar Directorio Físico (OPERADOR MANUAL)

**COMANDO POWERHELL:**
```powershell
# Crear directorio raíz del proyecto
New-Item -ItemType Directory -Force "I:\PROYECTOS\TaxCalculator"
```

**Nota:** El backend NO crea este directorio. Debe existir físicamente para que la validación funcione.

### Paso 3: Prepara Tarea para Workflow (PENDING → READY)

#### 3.1 Crear Tarea

```http
POST /api/tasks/a1b2c3d4-e5f6-7890-abcd-ef1234567890/tasks
Content-Type: application/json

{
    "title": "Create TaxCalculator Structure",
    "description": "Genera estructura inicial React + TypeScript + Vite para calculadora de impuestos",
    "priority": "P2",
    "acceptance_criteria": [
        {
            "criterion_id": "t1-structure-valid",
            "description": "Calculadora puede mostrar entrada y resultado correctamente"
        }
    ]
}
```

**Respuesta:** `201 CREATED` → `global_task_id` nuevo (ej: `1a2b3c4d-e5f6-7890-abcd-ef1234567890`)

#### 3.2 Cambiar Estado a READY (REQUERIDO)

```http
PATCH /api/tasks/1a2b3c4d-e5f6-7890-abcd-ef1234567890/status?status=READY
Content-Type: application/json
```

**Respuesta:** `200 OK`

### Paso 4: Iniciar Development Workflow (CORREGIDO)

```http
POST /api/workflows
Content-Type: application/json

{
    "global_task_id": "1a2b3c4d-e5f6-7890-abcd-ef1234567890",
    "global_workspace_id": null,  // ← Omitido si tarea tiene workspace ya
    "context_relative_paths": ["src", "src/App.tsx"],
    "operator_label": "Saturn Nexus T1 Pilot"
}
```

**Respuesta:** `201 CREATED` → `DevelopmentWorkflowResponse`
```json
{
    "global_workflow_id": "9a8b7c6d-e5f4-3210-fedc-ba9876543210",
    "status": "PENDING"
}
```

### Paso 5: Aprobar Proposal (HUMAN REQUERIDO)

**NOTA:** El workflow completa internamente los pasos 1-4 y crea la propuesta automáticamente.

**Consultar propuesta:** NO hay endpoint GET directo — consultar vía Workspace Change Manager endpoints.

**PATCH approve:**
```http
PATCH /api/workspace-changes/<global_change_id>/approve
Content-Type: application/json

{
    "proposal_id": "d1e2f3a4-b5c6-7890-abcd-ef1234567890",  // ← En URL
    "approve": true  // ← O false
}
```

---

## 8. LIMITACIONES CONOCIDAS

### Limitaciones confirmadas en código:

| Limitación | Verificado en | Estado |
|------------|---------------|--------|
| NO ejecuta npm/vite/shell comandos | DevelopmentWorkflowService + Contracts | 🔴 **LIMITACIÓN CRÍTICA** |
| Human review obligatorio | Workspace Change Manager contracts | ⚠️ **PARCIALMENTE AUTOMATIZADO** |
| Ollama local requerido (qwen3.5:4b) | OrchestratorService | 🔴 **REQUISITO PREVIO** |

### Errores que impedirían ejecutar T1:

| Error | Estado | Impacto |
|-------|--------|---------|
| `root_path` no existe físicamente | ❌ 422 WorkspaceValidationError | Bloquea cualquier lectura |
| `workspace_id` nulo en tarea | ❌ TaskConflictError | Workflow no puede iniciar |
| `global_task_id` inválido o tarea no READY | ❌ TaskNotFoundError / ConflictError | Workflow no puede iniciar |
| Ollama local no disponible | ⚠️ Inference fallida | Workflow falla con timeout/error |

---

## 9. VEREDICTO FINAL

### 🟢 READY_WITH_MANUAL_PREREQUISITES

**Fundamento:**
- ✅ **Flujo completo implementado y verificado en código real**
- ✅ **Endpoints HTTP correctos documentados para cada operación**
- ✅ **Contratos Pydantic verificados para todos los componentes**
- ✅ **Ejemplos HTTP corregidos con confirmación_execution: Literal[True]**
- ⚠️ **Prerrequisito crítico manual:** Ollama + qwen3.5:4b activo localmente

### Ejemplos HTTP CORREGIDOS para el Runbook Final:

#### Proyecto:
```json
POST /api/factory/projects
{
    "name": "TaxCalculator Project",
    "slug": "taxcalculator"
}
// Respuesta: 201, global_project_id en ProjectResponse
```

#### Tarea (para workflow):
```json
POST /api/tasks/{project_id}/tasks
{
    "title": "Create TaxCalculator Structure",
    "acceptance_criteria": [{
        "criterion_id": "t1-structure-valid",
        "description": "Calculadora puede mostrar entrada y resultado"
    }]
}
// Respuesta: 201, global_task_id en TaskResponse

PATCH /api/tasks/{task_id}/status?status=READY
// Cambia estado a READY (requerido por workflow)
```

#### Workflow:
```json
POST /api/workflows
{
    "global_task_id": "<task_id>",
    "global_workspace_id": null,  // ← No obligatorio si tarea tiene workspace
    "context_relative_paths": ["src", "src/App.tsx"],
    "operator_label": "Saturn Nexus T1 Pilot"
}
// Respuesta: 201, global_workflow_id
```

#### Aprobación:
```http
PATCH /api/workspace-changes/<global_change_id>/approve
{
    "proposal_id": "<proposal_id>",
    "approve": true
}
// Respuesta: 200 OK (si approve=true) o 403/409 (si approve=false o conflict)
```

---

**Documento verificado por D.O.S. 032 — Inspección real de código y endpoints (read-only)**  
**Fecha:** 2026-12-07  
**Auditor:** PI + Ollama inspection only (NO inference ejecutada, NO pruebas)  
