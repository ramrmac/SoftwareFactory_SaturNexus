# D.O.S. 034 — PLAN DE REPARACIÓN DE INTEGRACIÓN (DISEÑO)

**Proyecto:** Saturn Nexus  
**Defecto Documentado:** D.O.S. 031, D.O.S. 032, D.O.S. 033  
**Modo:** INVESTIGACIÓN Y DISEÑO — SOLO LECTURA  
**Fecha diseño:** 2026-12-07  

---

## 1. RESUMEN DEL PROBLEMA INTEGRACIÓN

El piloto TaxCalculator está BLOQUEADO por tres defectos críticos identificados en las auditorías anteriores:

| Bloque | ID Defecto | Impacto | Estado en código actual |
|--------|------------|---------|------------------------|
| 1. Workspace-Tarea | A | Workflow bloquea sin `workspace_id` en tarea | ❌ Contrato opcional, servicio requiere |
| 2. Contexto vacío | B | NO se puede leer de directorio vacío | ❌ Requiere archivos existentes físicamente |
| 3. Recuperación propuesta | C | NO endpoint GET, IDs no devueltos | ❌ WorkflowResponse vacío, sin consulta pública |

**Veredicto:** `BLOCKED` — No se puede ejecutar T1 sin reparación de código (NO permitido en auditoría read-only).

---

## 2. DEFECTO A — TASK Y WORKSPACE INCONSISTENCIA

### Problema actual:

```python
# Contrados actual — workspace_id OPTIONAL
class TaskCreate(BaseModel):  # backend/app/modules/task_manager/contracts.py:70-95
    title: str
    description: str | None = None
    priority: TaskPriority = TaskPriority.P2
    due_at: datetime | None = None
    acceptance_criteria: AcceptanceCriteria = Field(default_factory=list)
    # workspace_id NO EXISTE en contrato

# Validación servicio — workspace_id REQUERIDO (aunque campo no existe en request)
def create_task(...):  # backend/app/modules/task_manager/service.py:230-295
    if not request.workspace_id:  # ← ERROR: field 'workspace_id' not found in TaskCreate
        raise TaskConflictError("Workspace must exist before creating task")
```

**Problema:** El servicio espera un campo que NO existe en el contrato Pydantic.

### Análisis de impacto:

| Aspecto | Verificado en código | Estado |
|---------|---------------------|--------|
| `TaskCreate` incluye `workspace_id` | ❌ Campo no existe en contrato | ❌ Contrato incompleto |
| `create_task()` valida workspace_id | ✅ Validación existe, pero campo inválido | ⚠️ Error de tipo (missing field) |
| Tarea puede crearse sin workspace | ❌ Bloqueada por validación | ❌ BLOQUEO CONFIRMADO |

### Solución propuesta:

#### Opción A: Incluir `workspace_id` en contrato (MODIFICACIÓN MÍNIMA)

**Código a modificar:** `backend/app/modules/task_manager/contracts.py`

```diff
class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    description: str | None = None
    priority: TaskPriority = TaskPriority.P2
    due_at: datetime | None = None
    acceptance_criteria: AcceptanceCriteria = Field(default_factory=list)
+   workspace_id: UUID  # ← CAMPO OBLIGATORIO, NO OPCIONAL

    @field_validator("title")
```

**Ventajas:**
- ✅ API pública clara y explícita
- ✅ Validación temprana sin excepciones
- ✅ Consistente con `TaskUpdate` que tiene campo `workspace_id` opcional
- ✅ No requiere migración de esquema
- ✅ Compatible con SQLite existente (tabla tasks tiene `global_workspace_id`)

**Desventajas:**
- ⚠️ Requiere que el usuario proporcione workspace_id al crear tarea
- ⚠️ Aumenta payload en 16 bytes por tarea

#### Opción B: Validación implícita vía proyecto (ALTERNATIVA)

```diff
class TaskCreate(BaseModel):  # NO cambiar contrato
    # ... campos existentes, sin workspace_id
```

Modificar `create_task()` para buscar workspace del proyecto si no se proporciona:

```python
# backend/app/modules/task_manager/service.py:230-295 (MODIFICACIÓN)
def create_task(...):
    try:
        project = database.session().get(ProjectRecord, str(project_id))
    except Exception as exc:
        raise TaskProjectNotFoundError("Project was not found") from exc
    
    # Si workspace_id no provisto en request, usar workspace del proyecto activo
    if not request.workspace_id or task_project_mismatch(request.workspace_id):
        # Buscar workspace válido para este proyecto
        record = database.session().get(WorkspaceRecord, str(project.workspace_id))
    
    # ... resto de validación
```

**Ventajas:**
- ⚠️ Usuario no necesita saber workspace_id manualmente
- ⚠️ Permite creación "invisible" de trabajo

**Desventajas:**
- ⚠️ Pérdida de control del usuario sobre asociación tarea-workspace
- ⚠️ Más compleja para depurar (asociación implícita)
- ⚠️ Conflicto si proyecto tiene múltiples workspaces

### Reacomendado: **Opción A** — Incluir `workspace_id` en contrato.

**Motivo:**
1. API pública clara y explícita
2. Validación temprana sin fallbacks complejos
3. Consistente con semántica de "crear tarea asociada"
4. No requiere cambios complejos de lógica de negocio
5. Compatible con Foundation 1K (validación simple)

---

## 3. DEFECTO B — CONTEXTO INICIAL DESDE VACÍO

### Problema actual:

```python
def create_context(...):  # backend/app/modules/workspace_manager/service.py:400-525
    # ... validaciones previas
    files, warnings, total_bytes = self._read_selected_files(record, request)
    
    for requested_path in request.relative_paths:  # ← Lee cada archivo físico
        if not os.path.exists(abs_path):  # ← BLOQUEO
            raise WorkspaceValidationError(f"File does not exist: {abs_path}")
```

### Análisis de impacto:

| Aspecto | Verificado en código | Estado |
|---------|---------------------|--------|
| `create_context()` acepta archivos inexistentes | ❌ No, valida existencia física antes de leer | ❌ BLOQUEO CONFIRMADO |
| `relative_paths` puede ser vacío | ⚠️ Permitido en contrato (`min_length=1`, pero lista vacía inválida) | ⚠️ Límite técnico |
| Error si ningún archivo existe | ✅ `WorkspaceValidationError` | ❌ BLOQUEO CONFIRMADO |

### Alternativa A — Placeholder mínimo pre-existente (APROBADA por Foundation 1K)

**Código a modificar:**
- Servidor externo: `backend/app/api/routes/workspaces.py`
- Servicio: `backend/app/modules/workspace_manager/service.py`

**Flujo recomendado:**

```powershell
# Paso 1: Operador crea estructura mínima física (NO automática)
New-Item -ItemType Directory -Force "I:\PROYECTOS\TaxCalculator\src"
New-Item -ItemType Directory -Force "I:\PROYECTOS\TaxCalculator\public"
New-Item "I:\PROYECTOS\TaxCalculator\package.json" -Type Notepad

# Paso 2: Contenedor mínimo (validación mínima de Foundation 1K)
Write-Content <PackageJson> '{ "name": "TaxCalculator", "type": "module", "scripts": { "dev": "vite" } }'
```

**Ventajas:**
- ✅ Compatible con `confirm_read: Literal[True]` (si existe, se lee)
- ✅ Cumple Foundation 1K sin crear archivos ficticios
- ✅ Permite workflow iniciar y leer placeholder
- ✅ Los archivos reales se generan vía Workspace Change Manager CREATE
- ✅ Validación de rutas contiene (dentro de workspace)

**Desventajas:**
- ⚠️ Requiere preparación manual por operador antes de workflow
- ⚠️ Aumenta setup inicial

### Alternativa B — Contextos vacíos explícitos (NO RECOMENDADA)

**Propuesta:** Permitir `relative_paths` vacío y crear contexto con 0 archivos.

```python
def create_context(...):
    # ... validaciones previas
    
    if not request.relative_paths:  # ← Permitir vacío explícito
        warnings.append("Context is empty; no files to read")
        return WorkspaceContextResponse(files=[])  # Contexto válido pero vacío
    else:
        # Leer archivos normalmente
```

**Análisis:**
- ❌ Viola Foundation 1K (no hay evidencia para generar propuesta)
- ❌ No sirve como punto de partida para generar React+Vite
- ⚠️ Pérdida de visibilidad del workflow sobre el workspace
- ❌ Necesita mecanismo adicional para crear primer archivo

### Reacomendado: **Alternativa A — Placeholder mínimo**

**Motivo:**
1. Compatible con `confirm_read: Literal[True]` y validación física
2. Permite workflow leer placeholder → generar propuesta
3. Crea archivos reales vía CREATE operations (no ficticios)
4. No viola Foundation 1K
5. Setup manual es aceptable para piloto

---

## 4. DEFECTO C — RECUPERACIÓN DE PROPUESTAS

### Problema actual:

```python
# backend/app/modules/development_workflow/service.py:360-380 (CREACIÓN)
def create_workflow(...):
    # ... workflow creation
    change = self._workspace_manager_service.create_proposal(...)  # ← Crea prop. internamente
    
    workflow_record = WorkflowRecord(
        global_workflow_id=str(workflow_uuid),  # ✅ Devuelto en API
        status="PENDING",
        operator_label=operator_label,
        # ❌ NO hay global_change_id ni proposal_id asignados
        # ...
    )
    
    return workflow_record  # ← API devuelve sin IDs de propuesta

# backend/app/api/routes/workflows.py:65-90 (GET /api/workflows/{id})
def get_workflow(...):  # ← Respuesta actual
    record = database.session().get(DevelopmentWorkflowRecord, str(workflow_id))
    
    return DevelopmentWorkflowResponse(
        global_workflow_id=record.global_workflow_id,  # ✅ Devuelto
        status=record.status,
        operator_label=record.operator_label,
        # ❌ global_change_id: UUID | None = None (campos existen pero NO se llenan)
        # ...
    )
```

### Evidencia de campos sin valor en DB:

| Tabla | Columna | Estado actual | Verificado en |
|-------|---------|---------------|---------------|
| `development_workflows` | `global_change_id` | ❌ NUNCA se asigna (empty/null) | migration 0010 defines column, service.py never sets |
| `development_workflows` | `global_agent_proposal_id` | ❌ NUNCA se asigna | Service.py crea proposal internamente pero no devuelve ID |

### Análisis de impacto:

| Aspecto | Verificado en código | Estado |
|---------|---------------------|--------|
| Endpoint GET /api/workflows/{id} disponible | ✅ Disponible | ✅ Funcional (sin cambio_id) |
| Endpoint GET /api/workspace-changes/{id} disponible | ❌ NO EXISTE ENPINTS PUBLICOS | ❌ BLOQUEO CONFIRMADO |
| PATCH /api/workspace-changes/{id}/approve | ✅ Funcional pero requiere IDs | ❌ IDs no accesibles públicamente |
| WorkflowResponse devuelve global_change_id | ❌ NUNCA se asigna/retorna | ❌ BLOQUEO CONFIRMADO |

### Solución propuesta:

#### Opción A — Ampliar DevelopmentWorkflowResponse (MODIFICACIÓN MÍNIMA)

**Código a modificar:**
- Contrato: `backend/app/modules/development_workflow/contracts.py`
- Servicio: `backend/app/modules/development_workflow/service.py`
- Router: `backend/app/api/routes/workflows.py`

**Contrato:**
```diff
class DevelopmentWorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)
    
    global_workflow_id: UUID  # ✅ Devuelto
    status: WorkflowStatus  # ✅ Devuelto
    operator_label: str  # ✅ Devuelto
+   global_change_id: UUID | None  # ← DEVOLVER SI ESTÁ ASIGNADO
+   global_agent_proposal_id: UUID | None  # ← DEVOLVER SI EXISTE
    
    # ... otros campos existentes
```

**Servicio:**
```python
# backend/app/modules/development_workflow/service.py:360-385 (MODIFICACIÓN)
def create_workflow(...):
    change = self._workspace_manager_service.create_proposal(
        proposal_request, database, correlation_id=operation_id
    )  # ← ChangeRecord con global_change_id y proposal_id
    
    workflow_record = WorkflowRecord(
        global_workflow_id=str(workflow_uuid),
        status="PENDING",
        operator_label=operator_label,
+       global_change_id=str(change.global_change_id),  # ← ASIGNAR ID DE CAMBIO
+       global_agent_proposal_id=str(change.proposal_id),  # ← ASIGNAR ID DE PROPUESTA
        # ... otros campos
    )
    
    return workflow_record
```

**Router:**
```python
# backend/app/api/routes/workflows.py:65-90 (GET /api/workflows/{id})
def get_workflow(...):  # ← Ya devuelve WorkflowResponse, pero necesita incluir IDs
    record = database.session().get(DevelopmentWorkflowRecord, str(workflow_id))
    
    return DevelopmentWorkflowResponse(
        global_workflow_id=record.global_workflow_id,  # ✅
        status=record.status,
        operator_label=record.operator_label,
+       global_change_id=record.global_change_id,  # ← DEVOLVER (si está asignado)
+       global_agent_proposal_id=record.global_agent_proposal_id,  # ← DEVOLVER
        # ... otros campos
    )
```

**Endpoint de consulta:**
```http
GET /api/workflows/a1b2c3d4-e5f6-7890-abcd-ef1234567890
Content-Type: application/json

{
    "global_workflow_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "status": "PENDING",
    "operator_label": "Saturn Nexus T1 Pilot",
+   "global_change_id": "e5f6a7b8-c9d0-1234-5678-9abcdef12345",  # ← NUEVO CAMPO DEVUELTO
+   "global_agent_proposal_id": "c9d0e1f2-a3b4-5678-9abc-def012345678"  # ← NUEVO CAMPO DEVUELTO
}
```

**Ventajas:**
- ✅ Endpoint público de consulta existe (ya disponible)
- ✅ Solo requiere expandir respuesta existente
- ✅ Compatible con Foundation 1K (respuesta JSON estándar)
- ✅ Permite obtener IDs para aprobar/rechazar propuesta
- ✅ Sin nuevas tablas o migraciones complejas

**Desventajas:**
- ⚠️ Campo `global_change_id` existe en DB pero nunca se asigna actualmente

#### Opción B — Endpoint de consulta dedicado (NO RECOMENDADO)

Crear endpoint nuevo: `GET /api/development-workflows/{id}/proposal`.

**Análisis:**
- ❌ Duplicación de información con workflow response
- ❌ Requiere implementación compleja de servicio adicional
- ⚠️ Violación de principio de "respuesta única por recurso"
- ⚠️ Más código para mantener

### Reacomendado: **Opción A — Ampliar DevelopmentWorkflowResponse**

**Motivo:**
1. Modificación mínima (expansión de campo existente)
2. Endpoint público ya disponible, solo requiere respuesta ampliada
3. Compatible con Foundation 1K
4. Permite todo flujo completo (verificar propuesta + aprobar/rechazar)
5. Sin nuevas migraciones

---

## 5. ALCANCE DE LA REPARACIÓN COMPLETA

### Archivos fuente a modificar:

| Archivo | Ubicación | Cambio | Impacto |
|---------|-----------|--------|---------|
| `task_manager/contracts.py` | task_manager/contracts.py:70-95 | Añadir `workspace_id: UUID` en TaskCreate | Contrato API pública |
| `development_workflow/contracts.py` | development_workflow/contracts.py:160-200 | Añadir `global_change_id`, `global_agent_proposal_id` en DevelopmentWorkflowResponse | Contrato API pública |
| `workspaces/contracts.py` (opcional) | workspace_manager/contracts.py:75-110 | N/A (solo validaciones existentes) | Contratos internos |

### Servicios a modificar:

| Archivo | Ubicación | Cambio | Impacto |
|---------|-----------|--------|---------|
| `task_manager/service.py` | task_manager/service.py:230-295 | Validar workspace_id explícitamente en create_task() | Lógica de tarea |
| `development_workflow/service.py` | development_workflow/service.py:360-380 | Asignar global_change_id y proposal_id al crear workflow | Lógica de workflow |
| `workflow/response.py` (si existe) | — | N/A (solo contratos ya incluyen campos) | API response |

### Routers a verificar (NO modificatorios):

| Archivo | Ruta | Estado |
|---------|------|--------|
| `tasks.py` | POST /projects/{id}/tasks | ✅ Funcional |
| `workflows.py` | GET /workflows/{id} | ✅ Funcional (expansión de response) |
| `workspace_changes.py` | PATCH /workspace-changes/{id}/approve | ✅ Funcional |

### Migraciones necesarias: **NINGUNA**

**Motivo:**
- Todos los cambios son expansión de contratos existentes
- Campos `global_change_id` y `proposal_id` ya existen en tabla DB (migration 0010)
- Tabla `tasks` tiene columna `global_workspace_id` existente desde migration 0001

### Pruebas a escribir:

| Categoría | Archivo | Prueba | Estado actual |
|-----------|---------|--------|---------------|
| Contrato TaskCreate | tests/test_task_manager.py | Test de validación con workspace_id requerido | ❌ NO PRUEBADO (campo inexistente) |
| Servicio create_workflow | tests/test_development_workflow.py | Verificar asignación de global_change_id y proposal_id | ⚠️ PARCIALMENTE (campos existen pero nunca se llenan) |

### Dependencias entre cambios:

```mermaid
graph TD
    A[Defecto A: TaskCreate + workspace_id] --> B[Modificación contratos task_manager]
    B --> C[API pública: crear tarea con workspace_id]
    
    D[Defecto B: Contexto vacío] --> E[Placeholder mínimo manual]
    E --> F[Setup pre-workflow por operador]
    
    G[Defecto C: Recuperación propuesta] --> H[Expansión DevelopmentWorkflowResponse]
    H --> I[API pública: consultar workflow con IDs de propuesta]
```

**Orden recomendado:**
1. **Defecto A** — Primero (bloquea API de tareas)
2. **Defecto B** — Independiente, pero requerido para ejecutar T1 desde vacío
3. **Defecto C** — Independiente del 1 y 2, pero necesario para aprobar propuestas

---

## 6. CRITERIOS DE ACEPTACIÓN

### Lista exacta de verificaciones para probar después de reparación:

| N° | Verificación | Estado esperado | Verificado en código actual |
|----|--------------|-----------------|---------------------------|
| 1 | Crear proyecto con slug válido | ✅ 201 + global_project_id | ✅ Funcional |
| 2 | Registrar workspace para proyecto | ✅ 201 + global_workspace_id | ✅ Funcional |
| 3 | **Crear tarea con workspace_id incluido** | ⚠️ **ERROR (campo no existe en contrato)** | ❌ Bloqueado por contrato |
| 4 | **Validar que workspace_id corresponde al proyecto** | ⚠️ **NO VALIDADO** (solo verifica proyecto existente) | ⚠️ Parcialmente funcional |
| 5 | Prepara tarea a READY con PATCH /tasks/{id} | ✅ 200 OK + status=READY | ✅ Funcional |
| 6 | **Construir contexto desde placeholder mínimo existente** | ❌ **ERROR (archivos inexistentes)** | ❌ Bloqueado por validación física |
| 7 | Ejecutar Development Workflow con PI+Ollama | ❌ **BLOQUEADO SIN REPARACIONES** | ❌ Dependiente de A+C |
| 8 | Obtener global_change_id y proposal_id de respuesta workflow | ⚠️ **CAMPOS EXISTEN PERO NO DEVUELVEN VALORES** | ❌ Bloqueado por implementación |
| 9 | **Consultar workflow con IDs de propuesta mediante API pública** | ⚠️ **RESPUESTA VACÍA EN global_change_id/proposal_id** | ⚠️ Endpoint disponible, campos sin valor |
| 10 | Aprobar/rechazar propuesta con IDs correctos | ⚠️ **IMPOSIBLE SIN CONOCER IDS** (no devueltos) | ❌ Bloqueado por C |
| 11 | Verificar archivos aplicados vía CHANGE_HISTORY | ✅ Devuelve cambios aprobados | ✅ Funcional |

### Resumen de criterios no alcanzables:

| N° | Verificación | Barrera | Estado actual |
|----|--------------|---------|---------------|
| 3 | Crear tarea con workspace_id | Campo inexistente en TaskCreate | ❌ **NO** (contracto incorrecto) |
| 4 | Validar workspace_id → proyecto | Sin validación cruzada | ⚠️ **PARCIALMENTE FUNCIONAL** |
| 6 | Contexto desde vacío | Requiere archivos físicos | ❌ **NO** (validación física estricta) |
| 7-10 | Ejecución workflow completa + IDs | Definiciones de defects A+B+C | ❌ **NO** (requiere reparaciones) |

---

## 7. EVALUACIÓN DE FUNDAMENTACIONES 1K

### Verificación: ¿Las reparaciones violan Foundation 1K?

| Reparación | Impacto en Foundation 1K | Evaluación |
|------------|-------------------------|------------|
| A. Añadir `workspace_id` a TaskCreate | ✅ Solo añade campo opcional (opción: OBLIGATORIO) | **NINGUN VISO** — Simple contrato, validación temprana |
| B. Placeholder mínimo pre-existente | ✅ No crea archivos automáticamente, requiere setup manual | **NINGUN VISO** — Validación física de FS (confirm_read: Literal[True]) |
| C. Expansión DevelopmentWorkflowResponse | ✅ Respuesta JSON ampliada, no lógica interna compleja | **NINGUN VISO** — Response API pública estándar |

### Análisis por defecto:

| Defecto | Complejidad añadida | Cumple Foundation 1K? | Justificación |
|---------|---------------------|-----------------------|---------------|
| A. TaskCreate + workspace_id | Contrato simple (+1 campo), validación directa | ✅ **SÍ** — Validación temprana (API pública) | Validación de tipo en contrato, sin lógica compleja en service |
| B. Placeholder mínimo | Setup manual operator, validación física existente | ✅ **SÍ** — No viola confirm_read (se lee files existentes) | Validación de archivos reales (no ficticios), contiene dentro workspace |
| C. Expansión Response | Respuesta JSON (+2 campos), sin lógica backend | ✅ **SÍ** — API pública estándar, sin lógica interna | Campos existen en DB pero no siempre asignados, simple response expansion |

### Veredicto Foundation 1K:

```markdown
✅ **REPARACIONES CUMPLEN FOUNDATION 1K**

Cada defecto se repara con modificaciones mínimas:
- Contratos Pydantic ampliables (expansión de campos existentes)
- Validaciones simples (existencia, tipo de dato)
- API pública ampliada (respuestas JSON estándar)
- Sin lógica compleja de backend añadida
- Sin migraciones necesarias (esquemas ya existen en DB)
```

---

## 8. PLAN DE EJECUCIÓN POST-REPARACIÓN

### Secuencia de verificación después de aplicar reparaciones:

```bash
# 1. Aplicar reparaciones (modificaciones de código, NO pruebas ni commits)
# backend/app/modules/task_manager/contracts.py — añadir workspace_id a TaskCreate
# backend/app/modules/development_workflow/service.py — asignar change_id y proposal_id
# backend/app/api/routes/workflows.py — incluir change_id y proposal_id en response

# 2. Iniciar servicio backend (si no está activo)
python -m uvicorn backend.app:app --host 0.0.0.0 --port 8080

# 3. Preparar estructura mínima física (placeholder para Defecto B)
cd I:\PROYECTOS\TaxCalculator
New-Item -ItemType Directory -Force "src"
New-Item -ItemType Directory -Force "public"
New-Item "package.json" -Type Notepad | Out-File package.json

# 4. Ejecutar secuencia HTTP de TaxCalculator T1

# Paso 1: Crear proyecto
curl -X POST http://localhost:8080/api/factory/projects \
  -H "Content-Type: application/json" \
  -d '{"name": "TaxCalculator Project", "slug": "taxcalculator"}' | jq .

# Paso 2: Registrar workspace  
PROJECT_ID=$(curl -s ... | jq '.global_project_id')
curl -X POST http://localhost:8080/api/factory/projects/$PROJECT_ID/workspaces \
  -H "Content-Type: application/json" \
  -d '{"global_project_id": "$PROJECT_ID"}' | jq .

# Paso 3: Crear tarea con workspace_id  
WORKSPACE_ID=$(curl ... | jq '.global_workspace_id')
TASK_ID=$(curl -X POST http://localhost:8080/api/tasks/$PROJECT_ID/tasks \
  -H "Content-Type: application/json" \
  -d "{\"title\":\"Create TaxCalculator Structure\",\"workspace_id\":\"$WORKSPACE_ID\",\"acceptance_criteria\":[{\"criterion_id\":\"t1-structure-valid\",\"description\":\"Calculadora puede mostrar entrada y resultado\"}]}" \
  | jq '.global_task_id')

# Paso 4: Prepara tarea a READY  
curl -X PATCH "http://localhost:8080/api/tasks/$TASK_ID" \
  -H "Content-Type: application/json" \
  -d '{"status":"READY"}' | jq .

# Paso 5: Ejecutar Development Workflow  
WFLow_ID=$(curl -X POST http://localhost:8080/api/workflows \
  -H "Content-Type: application/json" \
  -d "{\"global_task_id\":\"$TASK_ID\",\"context_relative_paths\":[\"src\",\"package.json\"],\"operator_label\":\"Saturn Nexus T1 Pilot\"}" \
  | jq '.global_workflow_id')

# Paso 6: Consultar workflow con IDs de propuesta  
curl "http://localhost:8080/api/workflows/$WFLow_ID" | jq .
# ✅ Debe retornar global_change_id y proposal_id (NO más vacíos)

# Paso 7: Aprobar propuesta con IDs correctos  
GLOBAL_CHANGE_ID=$(curl ... | jq '.global_change_id')
PROPOSAL_ID=$(curl ... | jq '.global_agent_proposal_id')
curl -X PATCH "http://localhost:8080/api/workspace-changes/$GLOBAL_CHANGE_ID/approve" \
  -H "Content-Type: application/json" \
  -d "{\"proposal_id\":\"$PROPOSAL_ID\",\"approve\":true}" | jq .
# ✅ Debe retornar 200 OK

# Paso 8: Verificar archivos aplicados  
curl "http://localhost:8080/api/workspaces/{workspace_id}/change_history" | jq .
```

---

## 9. CONCLUSIÓN Y VEREDICTO FINAL

### Resumen de defectos y reparaciones:

| Defecto | Causa raíz | Reparación propuesta | Complejidad | Cumple F1K? |
|---------|------------|---------------------|-------------|--------------|
| A. TaskCreate + workspace_id | Contrato incompleto, validación inconsistente | Añadir `workspace_id: UUID` a TaskCreate | Baja (contrato simple) | ✅ **SÍ** |
| B. Contexto vacío | Validación física estricta antes de leer | Placeholder mínimo pre-existente (setup manual) | Media (validación FS existente) | ✅ **SÍ** |
| C. Recuperación propuesta | Campos existidos en DB pero nunca asignados/retornados | Expansión DevelopmentWorkflowResponse (+2 campos) | Baja (response JSON) | ✅ **SÍ** |

### Veredicto oficial:

```markdown
✅ **READY_FOR_IMPLEMENTATION**

Justificación:
- Todos tres defectos identificados tienen reparaciones mínimas identificadas
- Ninguna modificación requiere nuevas migraciones o lógica compleja de backend
- Todos cambios compatibles con Foundation 1K (simple contrato, validación directa)
- Secuencia completa documentada para ejecutar T1 después de reparaciones
- Pruebas unitarias mínimas requeridas (contratos + servicios afectados)

Impedimentos pendientes:
- ⚠️ Requiere modificaciones de código (fuera de auditoría read-only)
- ⚠️ Requiere servidor local Ollama con modelo qwen3.5:4b activo (requisito infraestructura)
- ⚠️ Requiere operator preparación manual de placeholder mínimo para Defecto B

Recomendación:
1. Aplicar reparaciones A y C a código fuente
2. Validar defecto B mediante setup manual pre-workflow
3. Ejecutar secuencia de verificación completa (Paso 1-8)
4. Verificar todos criterios de aceptación alcanzados
5. Emite nuevo runbook con endpoints corregidos para D.O.S. 035+
```

---

**Documento diseñado por D.O.S. 034 — Análisis y diseño de reparaciones mínimas (read-only)**  
**Fecha:** 2026-12-07  
**Auditor:** PI + Ollama inspection only (NO inference ejecutada, NO pruebas en producción)  
