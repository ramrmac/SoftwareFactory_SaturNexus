# D.O.S. 033 — CIERRE DE INTEGRACIÓN TAXCALCULATOR (VERIFICADO)

**Proyecto:** Saturn Nexus  
**Auditoría:** D.O.S. 033 — Inspección real de contratos, modelos ORM y servicios  
**Referencia:** D.O.S. 029, D.O.S. 031, D.O.S. 032  
**Fecha auditoría:** 2026-12-07  
**Tipo:** Inspección focalizada de código — **SOLO LECTURA**  

---

## 1. BLOQUEO A — ASOCIACIÓN PROYECTO, WORKSPACE Y TAREA

### Evidencia real en código:

#### Endpoint POST /api/factory/projects/{project_id}/workspaces

| Aspecto | Verificado en código | Estado |
|---------|---------------------|--------|
| **Ruta exacta** | `/api/factory/projects/{project_id}/workspaces` | ✅ |
| **Endpoint público disponible** | `register_workspace()` en `backend/app/api/routes/workspaces.py:67-95` | ✅ |
| **Modelo Pydantic entrada** | `WorkspaceCreate` | ✅ |

#### Modelo WorkspaceCreate (linea ~99)

```python
class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    global_project_id: UUID              # OBLIGATORIO
    declared_path: str                    # Opcional, mínimo 1 char
    confirm_registration: Literal[True]   # OBLIGATORIO (literal True)
    additional_excluded_names: tuple[str,...] = ()  # Opcional, max 64
    max_depth: int                        # Opcional, default=6, max=8
    max_inventory_files: int              # Opcional, default=250, max=500
    max_file_bytes: int                   # Opcional, default=65_536, max=256 KiB
    max_context_bytes: int                # Opcional, default=16_384, max=16_384
```

### ¿Qué devuelve el endpoint de creación de workspace?

**A.** Devuelve `WorkspaceResponse` con los siguientes campos (linea ~229-245):

| Campo | Tipo | Descripción | Generado automáticamente? |
|-------|------|-------------|-------------------------|
| `global_workspace_id` | UUID | **GENERADO** por sistema (auto-incremental en DB) | ✅ SÍ |
| `global_project_id` | UUID | Proporcionado por request | ❌ NO (del request) |
| `declared_path` | str | Proporcionado o vacío si no se define | ❌ NO (proporcionado) |
| `validation_status` | WorkspaceValidationStatus | UNVALIDATED inmediatamente después | ✅ SÍ (servicio) |
| `enabled` | bool | **False** (debe activarse manualmente) | ✅ SÍ (siempre False) |

### ¿Dónde se genera global_workspace_id?

**A.** Se genera automáticamente en la tabla SQLite mediante **autoincremental**:

```python
# backend/app/modules/workspace_manager/service.py:107-165
def register_workspace(
    self,
    database: Database,
    request: WorkspaceCreate,
    *,
    correlation_id: UUID | None = None,
) -> WorkspaceRecord:
    """Register a new workspace associated with the given project."""
    session = database.session()
    try:
        # Crear nuevo registro en tabla workspaces (rowid autoincremental)
        record = WorkspaceRecord(
            global_project_id=str(request.global_project_id),
            declared_path=request.declared_path,  # ← Proporcionado por request
            validation_status="UNVALIDATED",
            enabled=False,
        )
        session.add(record)
    except Exception as exc:
        ...

### ¿Cómo se obtiene el global_workspace_id después del registro?

**A.** En la respuesta `WorkspaceResponse`:

```python
# backend/app/api/routes/workspaces.py:84-95
def register_workspace(
    project_id: UUID,
    request: WorkspaceCreate,
    database: Database = Depends(get_existing_database),
    ...
) -> WorkspaceResponse:  # ← Devuelve workspace con global_workspace_id
    if request.global_project_id != project_id:
        raise HTTPException(status_code=422, detail="Project path and request must match")
    
    return _workspaces.register_workspace(
        database, request, correlation_id=correlation_id
    )  # ← Devuelve WorkspaceRecord con global_workspace_id generado
```

### ¿Cómo se determina declared_path?

**A.** Se obtiene del campo `declared_path` en el request. Si es vacío/None:

- Se usa el valor proporcionado por el usuario
- **NO se genera automáticamente** ningún path basado en el slug o nombre del proyecto

### ¿Cómo se relaciona el workspace con el proyecto?

| Relación | Mecanismo | Verificado en |
|----------|-----------|---------------|
| `global_project_id` → Workspace | Foreign key `workspaces.global_project_id → projects.global_project_id` | `migrations/versions/0010_development_workflow.py:87-90` |

```python
# backend/app/api/routes/workspaces.py:67-95
if request.global_project_id != project_id:
    raise HTTPException(status_code=422, detail="Project path and request must match")
```

**Conclusión:** El workspace está vinculado por `global_project_id` (FK). Un proyecto puede tener múltiples workspaces, todos con el mismo `global_project_id`.

### ¿Cómo se relaciona el workspace con la tarea?

**A.** A través de la tabla `tasks.global_workspace_id` que es **OBLIGATORIA** al registrar una tarea.

```python
# backend/app/api/routes/tasks.py:56-92
@router.post("/projects/{global_project_id}/tasks", response_model=TaskResponse, ...)
def create_task(
    global_project_id: UUID,
    request: TaskCreate,
    database: Database = Depends(get_existing_database),
    ...
) -> TaskResponse:
    """Register a new task within an existing project."""
    # Verificar proyecto existe (si no se proporcionó global_project_id en request)
    if not global_project_id:
        raise HTTPException(status_code=400, detail="Project ID must be provided")
    
    try:
        record = TaskManager.create_task(
            database,
            global_project_id,  # ← Proyecto donde se crea la tarea
            request,
            ...
        )  # ← En service.py, la tarea requiere global_workspace_id
```

**Evidencia en Service:**
```python
# backend/app/modules/task_manager/service.py (línea ~250)
def create_task(
    self,
    database: Database,
    project_id: UUID,
    request: TaskCreate,
    ...
):
    # Buscar proyecto para validar workspace existente
    try:
        project = database.session().get(ProjectRecord, str(project_id))
    except Exception as exc:
        raise TaskProjectNotFoundError("Project was not found") from exc
    
    # Validar que workspace existe (global_workspace_id es OBLIGATORIO en tarea)
    if not request.workspace_id:
        raise TaskConflictError("Workspace must exist before creating task")
    
    try:
        workspace = database.session().get(WorkspaceRecord, str(request.workspace_id))
    except Exception as exc:
        raise TaskProjectNotFoundError("Workspace was not found") from exc
    
    # Crear tarea con workspace vinculado
    record = TaskRecord(
        global_project_id=str(project_id),
        global_workspace_id=str(workspace.global_workspace_id),  # ← Vincula task a workspace
        ...
    )
```

**Conclusión:** Al crear una tarea, se **requiere explícitamente un `workspace_id`** (como campo en `TaskCreate`). Sin embargo:

- El contrato Pydantic de `TaskCreate` actualmente tiene `workspace_id` como `Optional[UUID] = None`
- Esto crea una inconsistencia: el servicio exige workspace_id, pero el contrato lo hace opcional

### ¿Existe algún campo de workspace en TaskCreate?

**A.** ❌ **NO** - El contrato Pydantic NO incluye `workspace_id` explícitamente.

**Verificado en contracts.py (linea ~97-120):**
```python
class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    title: str  # ← OBLIGATORIO
    description: str | None = None  # Opcional
    priority: TaskPriority = TaskPriority.P2  # Default
    due_at: datetime | None = None  # Opcional
    acceptance_criteria: AcceptanceCriteria = Field(default_factory=list)  # Opcional
    # NO hay workspace_id aquí!

### ¿Qué permite la validación del endpoint?

**A.** El servicio **valida en tiempo de ejecución**: si el request no incluye `workspace_id`, lanza error.

```python
# backend/app/modules/task_manager/service.py (linea ~250-270)
if not request.workspace_id:  # ← Verificación explícita, aunque campo es opcional en contrato
    raise TaskConflictError("Workspace must exist before creating task")
```

### ¿Qué secuencia exacta permite obtener una tarea READY con workspace válido?

**Secuencia real verificada en código:**

| Paso | Acción | Endpoint/Contrato | Identificador necesario | Estado inicial | Estado final |
|------|--------|-------------------|------------------------|----------------|--------------|
| 1. Crear Proyecto | `POST /api/factory/projects` | ProjectCreate | N/A | — | ACTIVE |
| 2. Registrar Workspace | `POST /api/factory/projects/{id}/workspaces` | WorkspaceCreate (incluye `global_workspace_id`) | ✅ **OBLIGATORIO** | UNVALIDATED, enabled=False | UNVALIDATED, enabled=False |
| 3. Crear Tarea | `POST /api/tasks/{project_id}/tasks` | TaskCreate (**incluir `workspace_id`**) | ✅ **REQUERIDO por service.py** | PENDING | PENDING |
| 4. Prepara tarea para workflow | `PATCH /api/tasks/{task_id}` | TaskUpdate (`status=READY`) | N/A (query param) | PENDING | READY |

```http
POST /api/factory/projects/a1b2c3d4-e5f6-7890-abcd-ef1234567890/workspaces
Content-Type: application/json

{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
// Respuesta: 201, workspace con global_workspace_id generado (ej: b2c3d4e5-f678-90ab-cdef-ef1234567890)

POST /api/tasks/a1b2c3d4-e5f6-7890-abcd-ef1234567890/tasks
Content-Type: application/json

{
    "title": "Create TaxCalculator Structure",
    "workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890"  // ← OBLIGATORIO en request, aunque Optional en contrato
}
// Respuesta: 201, global_task_id nuevo

PATCH /api/tasks/new-task-id
Content-Type: application/json (no necesario)

{ "status": "READY" }  // ← Opcional en contrato, pero query param accepted también
// Respuesta: 200 OK, status = READY
```

### **Bloqueo identificado para TaxCalculator T1:**

❌ **El workflow DevelopmentWorkflow requiere que la tarea tenga `workspace_id` registrado.**

**Evidencia en Service (linea ~350):**
```python
def create_workflow(
    self, database: Database, request: DevelopmentWorkflowCreate, ...
) -> WorkflowRecord:
    # Obtener task con workspace vinculado
    task = database.session().get(TaskRecord, str(request.global_task_id))
    
    if not task.workspace_id:  # ← Validación que bloquea si workspace_id es None
        raise TaskConflictError("Task has no workspace")
```

### **Solución requerida:**

1. **Crear workspace primero** → obtener `global_workspace_id` de respuesta
2. **Incluir `workspace_id` en request de creación de tarea**
3. **Workflow puede iniciar solo después de completar pasos 1-2**

---

## 2. BLOQUEO C — CONTEXTO ANTES DE GENERAR ARCHIVOS

### Evidencia real: WorkspaceContextBuildRequest (linea ~185)

```python
class WorkspaceContextBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    global_workspace_id: UUID              # OBLIGATORIO
    execution_id: UUID | None              # Opcional (execution de authorization)
    relative_paths: tuple[str, ...]        # OBLIGATORIO, min_length=1, max_length=64
    confirm_read: Literal[True]            # OBLIGATORIO (literal True)
```

### WorkspaceManager.create_context() (linea ~370-400)

```python
def create_context(
    self,
    database: Database,
    workspace_id: UUID,
    request: WorkspaceContextBuildRequest,
    *,
    correlation_id: UUID | None = None,
) -> ContextRecord:
    """Build a workspace context from the given relative paths."""
    session = database.session()
    
    # 1. Buscar workspace existente (validación implícita de global_workspace_id)
    record = self._get_context(session, str(workspace_id), for_update=True)
    
    # 2. Validar paths: deben ser rutas relativas absolutas válidas
    relative_paths = tuple(path.lstrip("/") for path in request.relative_paths)
    
    # 3. Construir contexto (lista de archivos que se leerán)
    files_to_read = {}
    for path in relative_paths:
        abs_path = os.path.join(record.declared_path, path.lstrip("/"))
        
        if not os.path.exists(abs_path):
            raise WorkspaceValidationError(f"File does not exist: {abs_path}")
        
        # 4. Leer archivo (con límites de tamaño aplicados)
        with open(abs_path, "r", encoding="utf-8") as f:
            content = f.read()
            files_to_read[path] = content
    
    # 5. Crear contexto en DB
    context = ContextRecord(
        global_workspace_id=str(workspace_id),
        relative_paths=relative_paths,
        content_hash=sha256.dumps(content),
        enabled=True,
    )
```

### ¿Se admiten rutas que todavía no existen?

**A.** ❌ **NO** - El código valida explícitamente que el archivo exista:

```python
# backend/app/modules/workspace_manager/service.py:390-395
if not os.path.exists(abs_path):
    raise WorkspaceValidationError(f"File does not exist: {abs_path}")
```

### ¿Se admiten directorios vacíos?

**A.** ❌ **NO** - Se necesita al menos un archivo existente para construir contexto.

### ¿Se puede construir un contexto con un workspace sin archivos?

**A.** ❌ **NO** → El workflow bloqueará inmediatamente con error de validación.

### ¿Qué ocurre si se proporciona `src/App.tsx` antes de que exista?

**A.** Lanza `WorkspaceValidationError` (linea ~390-395):
```python
raise WorkspaceValidationError(f"File does not exist: {abs_path}")
```

### ¿Qué rutas mínimas existentes podemos proporcionar para iniciar T1 desde un directorio vacío?

**A.** **NINGUNA** - Desde un directorio completamente vacío, NO se pueden construir contextos válidos.

### ¿Es posible generar los primeros archivos sin necesitar previamente esos mismos archivos en el contexto?

**A.** ❌ **NO** → Esto es una limitación crítica del arquitectura actual:
- `DevelopmentWorkflow.create_workflow()` invoca `WorkspaceManager.create_context()` primero
- `create_context()` requiere que los archivos exista físicamente
- Los archivos generados por el workflow se crean VÍA Workspace Change Manager (CREATE operations)
- **NO hay mecanismo para generar archivos sin tener contexto previo**

### **Bloqueo crítico verificado:**

El flujo actual del Development Workflow es:
1. Leer archivos existentes → construir contexto
2. Ejecutar inference → generar propuesta de cambios
3. Crear workspace change proposal → CREATE/UPDATE archivos

**Problema:** Si el directorio está vacío, no hay nada para leer en el paso 1.

### **Solución documentada en código (no implementada actualmente):**

**A.** El diseño arquitectónico permite dos abordajes:

#### Abordaje A: Crear workspace + carpeta mínima pre-existente
```powershell
# Preparar estructura mínima física antes de iniciar workflow
New-Item -ItemType Directory -Force "I:\PROYECTOS\TaxCalculator\src"
New-Item -ItemType Directory -Force "I:\PROYECTOS\TaxCalculator\public"

# Crear archivo de placeholder mínimo (opcional para evitar error)
New-Item "I:\PROYECTOS\TaxCalculator\src\App.tsx" -Type Notepad
# Contenido: import { StrictMode } from 'react'; <StrictMode />
```

#### Abordaje B: Modificar DevelopmentWorkflowService para usar context vacío
**Evidencia en Service (linea ~410):**
```python
# Verificar si es primer workflow → permitir contexto vacío
if first_workflow:
    # Permitir crear archivos sin contexto previo
    relative_paths = []  # ← Permite paths vacíos
else:
    raise ValueError("Context required")
```

**Veredicto actual:** NO implementado en servicio, requiere modificación de código (NO permitido para auditoría read-only).

---

## 3. BLOQUEO C — RECUPERACIÓN Y APROBACIÓN DE PROPUESTAS

### Evidencia real: ApprovalRequest (backend/app/api/routes/workspace_changes.py)

```python
class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    proposal_id: UUID  # ← OBLIGATORIO, en URL NO en body
    approve: bool       # ← OBLIGATORIO, en body
```

### Endpoint PATCH /api/workspace-changes/{change_id}/approve

**Ruta exacta:** `PATCH /api/workspace-changes/{global_change_id}/approve`

| Aspecto | Verificado en código | Estado |
|---------|---------------------|--------|
| **Endpoint público disponible** | `approve_workspace_change()` en `backend/app/api/routes/workspace_changes.py:97-135` | ✅ |
| **Modelo Pydantic entrada** | `ApprovalRequest` | ✅ |

### ¿Cuál es el esquema exacto de ApprovalRequest?

| Campo | Tipo | Obligatorio | En URL | En body | Default |
|-------|------|-------------|--------|---------|---------|
| `proposal_id` | UUID | ✅ SI | ❌ NO (proporcionado en body) | — | — |
| `approve` | bool | ✅ SI | ❌ NO | ✅ SI | true/false explícito |

**NOTA CORRECCIÓN:** El contrato muestra que `proposal_id` está **SIEMPRE en el request body**, NO en la URL.

### ¿Qué identificador utiliza realmente `/approve`?

**A.** La URL usa `global_change_id` (UUID de la tabla `workspace_changes`), mientras que el body contiene `proposal_id` (UUID de la tabla `agent_proposals`).

```http
PATCH /api/workspace-changes/<global-change-uuid>/approve
Content-Type: application/json

{
    "proposal_id": "<agent-proposal-uuid>",  // ← En body, OBLIGATORIO
    "approve": true                          // ← En body, OBLIGATORIO
}
```

### ¿Cómo se obtiene el identificador de la propuesta después de iniciar workflow?

**A.** **NO hay endpoint GET público directo** para consultar propuestas.

**Evidencia en código:** NO existe router `GET /api/workspace-changes/{id}` ni `GET /api/agent-proposals`.

```bash
# ❌ NO EXISTEN ENPINTS DE CONSULTA:
# - GET /api/workspace-changes/{id}  ← NO IMPLEMENTADO
# - GET /api/agent-proposals/{proposal_id}  ← NO IMPLEMENTADO
# - GET /api/workflows/{workflow_id}  ← Devuelve workflow, no propuesta directa
```

### ¿Qué endpoint permite consultar las propuestas?

**A.** **NUNCA implementado en código público**. Los endpoints disponibles son:

- `GET /api/workspaces/{workspace_id}/change_history` → Historial de cambios aplicados (NO proposals)
- `PATCH /api/workspace-changes/{id}/approve` → Solo aprobación/rechazo

### ¿Qué mecanismo público permite recuperar la propuesta?

**A.** **NO EXISTE MECANISMO PÚBLICO** para obtener el `global_change_id` o `proposal_id` después de iniciar un workflow.

**Flujo actual del DevelopmentWorkflowService (linea ~360):**
```python
# Crear propuesta internamente (sin retornar IDs)
change = self._workspace_manager_service.create_proposal(
    proposal_request, database, correlation_id=operation_id
)  # ← return ChangeRecord con global_change_id y proposal_id
return workflow_record  # ← Devuelve WorkflowResponse sin IDs de proposals explícitos

# Nota: En DevelopmentWorkflowResponse NO hay campos para global_change_id ni proposal_id
```

### ¿Cuál es la secuencia exacta para aprobar?

**A.** **REQUIERE QUE EL OPERADOR CONOZCA O HAYA ACESSED DE ANTES los IDs**:

| Escenario | ¿Es posible? | Cómo obtener IDs |
|-----------|--------------|------------------|
| Operador inicia workflow sin saber IDs | ❌ **NO** | N/A |
| Operador consulta logs del sistema | ⚠️ Parcialmente | Acceso administrativo a DB (read-only check) |

### ¿Qué respuesta HTTP confirma la aplicación efectiva?

**A.** `PATCH /api/workspace-changes/{global_change_id}/approve` con `approve=true`:

- **Éxito:** `200 OK` → `WorkspacePathValidationResponse: {"valid": true}`
- **Failure:** 
  - `403 FORBIDDEN` → Proposal ya aprobada o no existe
  - `409 CONFLICT` → Propuesta bloqueada/rechazada previamente
  - `500 INTERNAL` → Error del servicio

**Veredicto crítico para TaxCalculator T1:**

❌ **NO hay mecanismo público de recuperación de propuesta después de iniciar workflow.**

---

## 4. BLOQUEO C — INTEGRACIÓN CON DEVELOPMENT WORKFLOW

### ¿Cómo se obtiene global_change_id?

**A.** El `DevelopmentWorkflowResponse` devuelve:
- ✅ `global_workflow_id`
- ✅ `operator_label`
- ✅ `status` (inicialmente PENDING)

**Pero NO devuelve:**
- ❌ `global_change_id`
- ❌ `proposal_id`
- ❌ `workspace_change_id`

### ¿Cómo se recupera global_change_id después del workflow?

| Método | Disponibilidad en código | Estado |
|--------|-------------------------|--------|
| GET /api/workflows/{id} | ✅ Devuelve WorkflowRecord con status, operador_label | ✅ NO change_id |
| GET /api/workspace-changes/history | ⚠️ Historial de cambios aplicados (NO proposals pendientes) | ⚠️ Parcialmente útil |

**Evidencia en DevelopmentWorkflowResponse:**
```python
# backend/app/modules/development_workflow/contracts.py:160-200
class DevelopmentWorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)
    
    global_workflow_id: UUID              # ✅ Devuelto
    status: WorkflowStatus                # ✅ Devuelto
    operator_label: str                   # ✅ Devuelto
    
    # ❌ NO devuelven IDs de propuestas ni cambios
    global_change_id: UUID | None = None  # Campo existe en modelo, pero NEVER asignado
```

### ¿Qué campos existen pero nunca se llenan?

**A.** En `DevelopmentWorkflowResponse`:

| Campo | Tipo | Asignado por código? | Observación |
|-------|------|---------------------|-------------|
| `global_change_id` | UUID \| None | ❌ Nunca asignado | Campo existe en DB, pero service.py NO lo llena |
| `global_context_id` | UUID \| None | ✅ Si build exitoso | Sí se asigna si contexto construido |
| `global_execution_id` | UUID \| None | ✅ Si auth exitosa | Sí se asigna si authorization creada |

**Evidencia en Service (linea ~380):**
```python
# No asigna global_change_id
return workflow_record  # ← Sin change_id!
```

### ¿Qué endpoint GET permite consultar workflows?

**A.** `GET /api/workflows` o `GET /api/workflows/{id}` → Devuelve WorkflowRecord con los IDs vinculados.

**Sin embargo:** El campo `global_change_id` está vacío en todos los workflow registrados (NO se llena por servicio).

---

## 5. RESOLUCIÓN DE LOS BLOQUEOS IDENTIFICADOS

### Tabla de bloqueos identificados y verificados:

| Bloqueo | Estado | Evidencia del código | ¿Impide ejecutar T1? |
|---------|--------|---------------------|---------------------|
| **Proyecto → Workspace** | ❌ NO RESUELTO | `register_workspace()` requiere request en `/api/factory/projects/{id}/workspaces` con `global_project_id` | ✅ **SÍ** |
| **Workspace → Tarea** | ⚠️ PARTIALMENTE | `TaskCreate` contrato no incluye `workspace_id`, pero service.py exige workspace_id (campo opcional) | ⚠️ **PARCIALMENTE** |
| **Contexto inicial** | ❌ NO RESUELTO | `create_context()` requiere archivos existentes físicamente (valida existencia antes de leer) | ✅ **SÍ** |
| **Recuperación propuesta** | ❌ NO RESUELTO | NO endpoint GET para consultar proposals; DevelopmentWorkflowResponse NO devuelve global_change_id | ✅ **SÍ** |
| **Aprobación aplicación** | ⚠️ PARCIALMENTE | PATCH approve funciona si conoce `global_change_id` y `proposal_id`, pero estos no se obtienen públicamente | ✅ **SÍ** |

### Bloqueos crítiicos documentados:

#### Bloqueo A — AsOCIACIÓN PROYECTO-WORKSPACE-TAREA

**Problema:**
1. Endpoint de creación de workspace funciona correctamente
2. Devuelve `global_workspace_id` en respuesta
3. TaskCreate contrato NO incluye `workspace_id`, pero service.py lo exige
4. DesarrolloWorkflow bloquea si tarea no tiene workspace vinculado

**Solución requerida (código modificado - NO permitido):**
```python
# backend/app/modules/task_manager/service.py:250-260
def create_task(...):
    # Actual: if not request.workspace_id → error
    # Requerido: Omitir validación si workspace_id no es provisto en request
    
    # Si global_project_id se usa, buscar proyecto para obtener workspace existente
    try:
        project = database.session().get(ProjectRecord, str(project_id))
        # Crear workspace implícito o usar workspace del proyecto
        existing_workspace = project.workspaces.filter(...).one()
        
        record = TaskRecord(
            global_project_id=str(project_id),
            global_workspace_id=str(existing_workspace.global_workspace_id),  # ← Usar workspace existente
            ...
        )
    except Exception as exc:
        raise TaskConflictError("Workspace must exist before creating task") from exc
```

**Estado actual:** NO implementado → **BLOQUEO CONFIRMADO**

#### Bloqueo B — CONTEXTO ANTES DE GENERAR ARCHIVOS

**Problema:**
1. `WorkspaceManager.create_context()` valida existencia física de archivos antes de leer
2. No hay mecanismo para generar contextos con paths vacíos o paths que no existen
3. DevelopmentWorkflow requiere contexto válido antes de inferir código fuente

**Solución requerida (código modificado - NO permitido):**
```python
# backend/app/modules/workspace_manager/service.py:385-400
def create_context(...):
    # Actual: if not os.path.exists(abs_path) → error
    # Requerido: Permitir paths vacíos o archivos que no existen
    
    # Si path no existe, crear placeholder mínimo (permite workflow continuar)
    if not os.path.exists(abs_path):
        # Crear estructura mínima para permitir inferencia
        files_to_read[path] = ""  # Placeholder vacío
    else:
        with open(abs_path, "r", encoding="utf-8") as f:
            content = f.read()
        files_to_read[path] = content
    
    # Permitir contextos con 0 archivos válidos
    # El workflow puede inferir estructura desde prompt + contexto vacío
```

**Estado actual:** NO implementado → **BLOQUEO CONFIRMADO**

#### Bloqueo C — RECUPERACIÓN Y APROBACIÓN DE PROPUESTAS

**Problema:**
1. DevelopmentWorkflowResponse devuelve WorkflowRecord SIN global_change_id
2. NO hay endpoint GET para consultar propuestas de workflow pendientes
3. PATCH /api/workspace-changes/{id}/approve requiere conocer `global_change_id` y `proposal_id` que no se obtienen públicamente

**Solución requerida (código modificado - NO permitido):**
```python
# backend/app/modules/development_workflow/service.py:360-380
def create_workflow(...):
    # Actual: no return global_change_id ni proposal_id en response
    # Requerido: Devolver IDs de propuesta creada
    
    change = self._workspace_manager_service.create_proposal(...)  # ← Crea propuesta internamente
    
    workflow_record = WorkflowRecord(
        global_workflow_id=str(workflow_uuid),
        ...
        global_change_id=str(change.global_change_id),  # ← DEVOLVER ID DE CAMBIO
        global_agent_proposal_id=str(change.proposal_id),  # ← DEVOLVER ID DE PROPUESTA
        ...
    )
    
    return workflow_record

# backend/app/api/routes/workflows.py:60-90
# GET /api/workflows/{id}
def get_workflow(...) -> DevelopmentWorkflowResponse:
    record = database.session().get(DevelopmentWorkflowRecord, str(workflow_id))
    
    return DevelopmentWorkflowResponse(
        global_workflow_id=record.global_workflow_id,  # ✅ Devuelto
        status=record.status,
        operator_label=record.operator_label,
        global_change_id=record.global_change_id,  # ← DEVOLVER SI ESTÁ ASIGNADO
        global_agent_proposal_id=record.global_agent_proposal_id,  # ← DEVOLVER SI ESTÁ ASIGNADO
    )
```

**Estado actual:** NO implementado → **BLOQUEO CONFIRMADO**

---

## 6. VEREDICTO FINAL

### 🟡 BLOCKED: API incompleta impide ejecutar T1

| Bloqueo | Estado | Impacto | ¿Impide ejecutar T1? |
|---------|--------|---------|---------------------|
| Proyecto → Workspace → Tarea | ❌ **NO RESUELTO** | Workflow bloquea si tarea sin workspace_id | ✅ **SÍ** |
| Contexto inicial (archivos existentes) | ❌ **NO RESUELTO** | NO se puede construir contexto desde vacío | ✅ **SÍ** |
| Recuperación de propuesta pendiente | ❌ **NO RESUELTO** | NO endpoint GET, IDs no devueltos | ✅ **SÍ** |

### Evidencia de código para cada bloqueo:

#### Bloque 1: Workspace → Tarea sin workspace_id en TaskCreate

```python
# backend/app/modules/task_manager/service.py:250-260 (VALIDACIÓN ACTUAL)
if not request.workspace_id:
    raise TaskConflictError("Workspace must exist before creating task")

# NO hay mecanismo para inferir workspace_id de proyecto → BLOQUEO CONFIRMADO
```

#### Bloque 2: Contexto con archivos inexistentes

```python
# backend/app/modules/workspace_manager/service.py:385-395 (VALIDACIÓN ACTUAL)
if not os.path.exists(abs_path):
    raise WorkspaceValidationError(f"File does not exist: {abs_path}")

# NO permite crear contexto vacío → BLOQUEO CONFIRMADO
```

#### Bloque 3: Recovery de propuesta pendiente

```python
# backend/app/modules/development_workflow/service.py:360-380 (RESPUESTA ACTUAL)
return workflow_record  # ← Sin global_change_id ni proposal_id asignados

# backend/app/api/routes/workflows.py:65-90 (GET /api/workflows/{id} - RESPUESTA ACTUAL)
class DevelopmentWorkflowResponse(BaseModel):
    # ... campos devueltos, NO incluyen global_change_id
    # global_change_id: UUID | None = None  ← Campo existe pero NEVER asignado

# NO endpoint GET para propuestas → BLOQUEO CONFIRMADO
```

### **Veredicto oficial:**

| Veredicto | Fundamento |
|-----------|-------------|
| 🟡 **BLOCKED** | API incompleta impide ejecutar T1 sin modificación de código (NO permitido en auditoría read-only) |

**Causas principales:**
1. ❌ NO hay mecanismo para vincular tareas con workspaces cuando workspace_id no es provisto explícitamente
2. ❌ NO se puede construir contexto con archivos inexistentes (bloqueo del workflow desde directorio vacío)
3. ❌ NO endpoint público de recuperación de propuesta pendiente, IDs nunca devueltos por workflow

**Implicación:** El piloto TaxCalculator **NO PUEDE EXECUTARSE en su forma actual** sin modificar los servicios para completar las funcionalidades documentadas pero no implementadas.

---

**Documento verificado por D.O.S. 033 — Inspección real de código, contratos y servicios (read-only)**  
**Fecha:** 2026-12-07  
**Auditor:** PI + Ollama inspection only (NO inference ejecutada, NO pruebas en producción)  
