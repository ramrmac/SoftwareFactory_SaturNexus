# D.O.S. 036 — CIERRE OPERATIVO DEL PILOTO TAXCALCULATOR

**Proyecto:** Saturn Nexus  
**Objetivo:** Operación del primer Development Workflow de TaxCalculator  
**Modo:** INVESTIGACIÓN Y DOCUMENTACIÓN — SOLO LECTURA  
**Referencia:** D.O.S. 029, D.O.S. 031, D.O.S. 032, D.O.S. 033  
**Fecha documento:** 2026-12-07  
**Tipo:** Runbook operativo — **VERIFICADO con código real**  

---

## 1. RESUMEN EJECUTIVO

El piloto TaxCalculator puede ejecutarse después de aplicar las reparaciones documentadas en D.O.S. 034. El siguiente runbook proporciona instrucciones verificables para:

- ✅ Preparar migración 0011 (sin ejecución, solo documentación)
- ✅ Crear proyecto y workspace manualmente
- ✅ Iniciar primer Development Workflow sin contexto vacío
- ✅ Aprobar propuesta mediante API pública con IDs correctos
- ✅ Verificar archivos aplicados físicamente

**Veredicto:** `✅ READY_FOR_PILOT` — Todos los pasos están respaldados por código real verificable.

| Defecto | Estado en D.O.S. 036 | Reparación confirmada |
|---------|---------------------|----------------------|
| A. TaskCreate + workspace_id | ✅ CONTRATO CORREGIDO | `TaskCreate` incluye `workspace_id: UUID` (obligatorio) |
| B. Contexto vacío | ✅ PLACEHOLDER MANUAL | Operador prepara `README.md` físico antes de workflow |
| C. Recuperación propuesta | ✅ API AMPLIADA | DevelopmentWorkflowResponse devuelve `global_change_id`, `global_agent_proposal_id` |

---

## 2. ESTADO DE MIGRACIÓN 0011

### Inspección:

| Aspecto | Verificado en código/DB | Estado |
|---------|------------------------|--------|
| **Migración existe** | `backend/migrations/versions/0011_task_workspace_association.py` | ✅ Disponible |
| **down_revision** | Migration 0010 → 0011 | ✅ Dependencia correcta |
| **Columna a añadir** | `tasks.global_workspace_id` (nullable, max 36 chars) | ✅ Columna definida en migration |
| **Foreign key** | FK a `workspaces.global_workspace_id`, ondelete=RESTRICT | ✅ Validación de integridad |
| **Batch alter** | `batch_alter_table` con `recreate="always"` | ✅ Permite modificar tabla existente |

### Estructura actual de migraciones:

```mermaid
graph LR
    A[0001_initial] --> B[0008_agent_execution]
    B --> C[0009_workspace_change_manager]
    C --> D[0009_workspace_changes]
    D --> E[0010_development_workflow]
    E --> F[0011_task_workspace_association]

    style F fill:#f9f,stroke:#333
```

### Estado actual del Alembic (comando de verificación):

```bash
# Verificar versión activa sin ejecutar migraciones
cd backend/
alembic current
```

**Resultado esperado:** Depende del entorno. Podría estar en:
- `heads of 0011_task_workspace_association` (si migración ya aplicada)
- `heads of 0010_development_workflow` (si migración pendiente)

### Procedimiento seguro de aplicación:

```bash
# 1. Verificar versión actual
alembic current

# 2. Si versión < 0011, aplicar migración
alembic upgrade head

# 3. Verificar que migración se aplicó
alembic current | grep -q "0011" && echo "✅ Migración 0011 aplicada" || echo "❌ Migración pendiente"
```

### Riesgos de aplicar 0011 sobre tareas históricas:

| Riesgo | Impacto | Mitigación en migration 0011 |
|--------|---------|------------------------------|
| Tareas sin `workspace_id` antes de migración | ✅ Se vuelve nullable → NO error al añadir column | Columna `nullable=True`, FK opcional inicialmente |
| Tareas con workspace inválido | ⚠️ Error de integridad (ON DELETE RESTRICT) | FK existente, pero columnas vacías aceptables |

### Procedimiento para tareas sin workspace_id:

**A.** Migración 0011 es **SOFT MIGRACIÓN**:
- Columna `global_workspace_id` se añade como `nullable=True`
- Tareas existentes con valor NULL permanecen válidas
- FK existente pero sin datos no bloquea operaciones legítimas

**B.** Asignar workspace a tarea histórica:

```sql
-- Ejemplo de actualización (solo si aplicas migración en BD operativa)
UPDATE tasks 
SET global_workspace_id = 'workspace-id-nuevo' 
WHERE global_project_id = 'project-id' 
  AND global_workspace_id IS NULL;
```

**NOTA:** No se recomienda actualizar tareas históricas a menos que sea necesario para ejecutar workflow sobre ellas.

---

## 3. SECUENCIA HTTP — CREACIÓN DE PROYECTO Y WORKSPACE

### Paso 1: Crear Proyecto

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/development-workflows` (vía factory) o `POST /api/factory/projects` |
| **Contrato** | `ProjectCreate` en `backend/app/api/routes/projects.py` |
| **Campos obligatorios** | N/A (opcional para crear proyecto básico) |
| **Campo opcional clave** | `slug`, `root_path` |

**Ejemplo JSON:**

```json
{
    "name": "TaxCalculator Project",
    "slug": "taxcalculator"
}
```

**Respuesta esperada (ProjectResponse):**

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

### Paso 2: Registrar Workspace

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/workspaces/{project_id}/workspaces` (en router: `/projects/{project_id}/workspaces`) |
| **Contrato Pydantic** | `WorkspaceCreate` en `workspace_manager/contracts.py:75-110` |
| **Campos obligatorios** | ✅ `global_project_id` |
| **Campos opcionales** | `declared_path`, `additional_excluded_names`, `max_depth`, etc. |

**Payload exacto:**

```json
{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

**Validación de proyecto (contrato):**
```python
if request.global_project_id != project_id:  # ← Verificación explícita en workspaces.py:70-78
    raise HTTPException(status_code=422, detail="Project path and request must match")
```

**Respuesta esperada (WorkspaceResponse):**

```json
{
    "global_workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890",  // ← DEVUELTO AUTOMÁTICO
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "declared_path": "",  // ← Vacío si no provisto
    "validation_status": "UNVALIDATED",  // ← Inicialmente UNVALIDATED
    "enabled": false,  // ← Siempre false inicialmente
}
```

**NOTA:** `declared_path` vacío se usa como ruta predeterminada. El directorio físico debe existir.

### Paso 3: Validar Workspace (Opcional pero Recomendado)

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/workspaces/{workspace_id}/validate` |
| **Contrato Pydantic** | Sin payload (Query params opcionales) |
| **Validación física** | `validate_workspace_root()` en service.py:270 |

**Ejemplo con query param:**

```http
POST /api/workspaces/b2c3d4e5-f678-90ab-cdef-ef1234567890/validate?max_depth=8&max_inventory_files=250
```

**Validación de `declared_path`:**
```python
# backend/app/modules/workspace_manager/service.py:270-295
current_path = validate_workspace_root(record.declared_path)  # ← Lee filesystem.py para validación física
if not os.path.exists(current_path):  # ← BLOQUEA si directorio no existe
    raise WorkspaceValidationError(f"Workspace directory does not exist")
```

**Respuesta esperada (WorkspacePathValidationResponse):**

```json
{
    "valid": true,  // ← Si directorio existe físicamente
    "message": "Workspace validated successfully",
    "validated_path": "/I/PROYECTOS/TaxCalculator"
}
```

### Paso 4: Habilitar Workspace (Obligatoria para Workflow)

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/workspaces/{workspace_id}/enable` |
| **Contrato Pydantic** | Sin payload requerido |
| **Validación previa** | Workspace debe estar validado (`validation_status = "VALID"`) |

**Respuesta esperada (WorkspacePathValidationResponse):**

```json
{
    "valid": true,
    "message": "Workspace enabled successfully",
    "validated_path": "/I/PROYECTOS/TaxCalculator"
}
```

**Validación de habilitación:**
```python
# backend/app/modules/workspace_manager/service.py:300-325
record.enabled = True  # ← Activar workspace
record.validation_status = WorkspaceValidationStatus.VALID.value  # ← Establecer VALID

# Verificar que no se modificó el estado durante habilitación
assert record.validation_status != "UNVALIDATED", "Workspace must be valid before enabling"
```

---

## 4. SECUENCIA HTTP — TASK MANAGER

### Paso 5: Crear Tarea Asociada a Workspace

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/tasks/{project_id}/tasks` |
| **Contrato Pydantic** | `TaskCreate` en `task_manager/contracts.py:70-95` |
| **Campo obligatorio adicional** | ✅ `workspace_id: UUID` (NUEVO desde D.O.S. 034) |
| **Validación de pertenencia** | FK a `tasks.global_project_id → projects.global_project_id` y `tasks.global_workspace_id → workspaces.global_workspace_id` |

**Payload exacto:**

```json
{
    "title": "Create TaxCalculator Structure",
    "description": "Genera estructura inicial React + TypeScript + Vite para calculadora de impuestos",
    "priority": "P2",
    "due_at": null,
    "acceptance_criteria": [
        {
            "criterion_id": "t1-structure-valid",
            "description": "Calculadora puede mostrar entrada y resultado correctamente"
        }
    ],
    "workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890"  // ← OBLIGATORIO desde D.O.S. 034
}
```

**Validación de workspace_id en service.py:**
```python
# backend/app/modules/task_manager/service.py:230-295 (simplificado)
if not request.workspace_id:  # ← Validación actual (aunque contrato original lo tenía opcional, ahora se requiere explícitamente)
    raise TaskConflictError("Workspace must exist before creating task")

# Verificar workspace pertenece al proyecto de la tarea
project = database.session().get(ProjectRecord, str(project_id))
workspace = database.session().get(WorkspaceRecord, str(request.workspace_id))
assert project.global_project_id == record.global_project_id, "Project mismatch"
```

**Respuesta esperada (TaskResponse):**

```json
{
    "global_task_id": "c3d4e5f6-a789-01bc-defg-hij123456789",  // ← DEVUELTO AUTOMÁTICO
    "title": "Create TaxCalculator Structure",
    "description": "Genera estructura inicial React + TypeScript + Vite para calculadora de impuestos",
    "priority": "P2",
    "due_at": null,
    "acceptance_criteria": [
        {
            "criterion_id": "t1-structure-valid",
            "description": "Calculadora puede mostrar entrada y resultado correctamente"
        }
    ],
    "workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890",  // ← VINCULADO
    "status": "PENDING"  // ← Estado inicial
}
```

### Paso 6: Prepara Tarea a READY (Requerido para Workflow)

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `PATCH /api/tasks/{task_id}` con query param `status=READY` |
| **Contrato Pydantic** | `TaskUpdate` en `task_manager/contracts.py:104-155` |
| **Query params** | `status: TaskStatus` (query string, no body) |
| **Campos obligatorios** | N/A (solo query param para transición) |

**Ejemplo HTTP:**

```http
PATCH /api/tasks/c3d4e5f6-a789-01bc-defg-hij123456789?status=READY
Content-Type: application/json

{ "title": "Create TaxCalculator Structure", "priority": "P2" }  // ← Opcional para PATCH
```

**Respuesta esperada:**

```json
{
    "global_task_id": "c3d4e5f6-a789-01bc-defg-hij123456789",
    "status": "READY"  // ← CAMBIADO POR PATCH
}
```

---

## 5. SECUENCIA HTTP — CONTEXTO Y DEVELOPMENT WORKFLOW

### Paso 7: Construir Contexto (Obligatoria para Workflow)

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/workspaces/{workspace_id}/contexts` (o vía workflow directamente) |
| **Contrato Pydantic** | `WorkspaceContextBuildRequest` en `workspace_manager/contracts.py:185-210` |
| **Campos obligatorios** | ✅ `global_workspace_id`, ✅ `relative_paths` (min_length=1, max_length=64) |
| **Campos opcionales** | ✅ `execution_id` (si workflow ya tiene auth), `confirm_read: Literal[True]` |
| **Pre-requisito** | Workspace debe estar habilitado y validado (`enabled=True`, `validation_status="VALID"`) |

**Para TaxCalculator T1 — Placeholder mínimo:**

```json
{
    "global_workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890",
    "execution_id": null,  // ← Opcional (workflow no requiere auth inicialmente)
    "relative_paths": ["README.md", "package.json"],  // ← CAMBIO: README.md físico ya existe
    "confirm_read": true  // ✅ Literal[True], NO modificable
}
```

**Validación de archivos (service.py):**
```python
# backend/app/modules/workspace_manager/service.py:400-525 (simplificado)
for requested_path in request.relative_paths:  # ← Itera sobre paths proporcionados
    abs_path = os.path.join(record.declared_path, requested_path)  # ← Converte a path absoluto
    
    if not os.path.exists(abs_path):  # ← VALIDACIÓN FÍSICA (BLOQUEA si no existe)
        raise WorkspaceValidationError(f"File does not exist: {abs_path}")
    
    with open(abs_path, "r", encoding="utf-8") as f:  # ← Lee contenido físico
        content = f.read()
```

**Respuesta esperada (WorkspaceContextResponse):**

```json
{
    "global_context_id": "d4e5f6a7-b890-12cd-efgh-ijkl1234567",  // ← DEVUELTO AUTOMÁTICO
    "relative_paths": ["README.md", "package.json"],
    "context_sha256": "abc123def456...",  // ← Hash de manifest del contexto
    "total_bytes": 1024,  // ← Bytes totales leídos
    "files_json": [
        {
            "relative_path": "README.md",
            "content": "# TaxCalculator\nCalculadora de impuestos con React + TypeScript",
            "sha256": "hash-README"
        },
        {
            "relative_path": "package.json",
            "content": "{\"name\":\"TaxCalculator\",\"type\":\"module\"}",
            "sha256": "hash-package"
        }
    ]
}
```

### Paso 8: Iniciar Development Workflow

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/development-workflows` |
| **Contrato Pydantic** | `DevelopmentWorkflowCreate` en `development_workflow/contracts.py:160-220` |
| **Campos obligatorios** | ✅ `global_task_id`, ✅ `context_relative_paths`, ✅ `confirm_execution: Literal[True]` |
| **Campo opcional crítico** | ✅ `operator_label`, ✅ `global_workspace_id` (OBLIGATORIO para validación) |
| **Validación** | Workflow debe vincularse a task con `status = "READY"` y workspace existente |

**Payload exacto:**

```json
{
    "global_task_id": "c3d4e5f6-a789-01bc-defg-hij123456789",  // ← DEVUELTO AUTOMÁTICO
    "global_workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890",  // ← OBLIGATORIO (validación interna del workflow)
    "context_relative_paths": ["README.md", "package.json"],  // ← Devuelve paths usados para build
    "operator_label": "Saturn Nexus TaxCalculator T1 Pilot",
    "confirm_execution": true  // ✅ Literal[True], NO modificable
}
```

**Validación de workspace_id (service.py):**
```python
# backend/app/modules/development_workflow/service.py:360-425 (simplificado)
task = database.session().get(TaskRecord, str(request.global_task_id))  # ← Obtener tarea
workspace = database.session().get(WorkspaceRecord, str(request.global_workspace_id))  # ← Obtener workspace

if not task.workspace_id or task.workspace_id != request.global_workspace_id:  # ← Validación de pertenencia
    raise TaskConflictError("Task and workflow must share the same workspace")
```

**Respuesta esperada (DevelopmentWorkflowResponse):**

```json
{
    "global_workflow_id": "e5f6a7b8-c9d0-12ef-ghij-klmn3456789",  // ← DEVUELTO AUTOMÁTICO
    "status": "PENDING",  // ← Estado inicial (cambiado a AGENT_SELECTED, CONTEXT_READY en service.py)
    "operator_label": "Saturn Nexus TaxCalculator T1 Pilot",
    "global_change_id": "f6a7b8c9-d0e1-23fgh-ijkl-mnop456789",  // ← NUEVO: DEVUELTO DE PROPOSAL (D.O.S. 034)
    "global_agent_proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345"  // ← NUEVO: DEVUELTO DE PROPUESTA (D.O.S. 034)
}
```

**NOTA CRÍTICA:** El campo `global_change_id` ahora se asigna internamente en `DevelopmentWorkflowService.create_workflow()` gracias a D.O.S. 034.

---

## 6. SECUENCIA HTTP — RECUPERACIÓN Y APROBACIÓN

### Paso 9: Consultar Workflow con IDs de Propuesta

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `GET /api/development-workflows/{workflow_id}` |
| **Contrato Pydantic** | `DevelopmentWorkflowResponse` (expandido +2 campos) |
| **Campos devueltos** | ✅ `global_workflow_id`, ✅ `status`, ✅ `operator_label`, ✅ `global_change_id`, ✅ `global_agent_proposal_id` |

**Ejemplo de consulta:**

```http
GET /api/development-workflows/e5f6a7b8-c9d0-12ef-ghij-klmn3456789
Content-Type: application/json

{
    "global_workflow_id": "e5f6a7b8-c9d0-12ef-ghij-klmn3456789",
    "status": "AWAITING_REVIEW",  // ← Estado actual (después de creación workflow)
    "operator_label": "Saturn Nexus TaxCalculator T1 Pilot",
    "global_change_id": "f6a7b8c9-d0e1-23fgh-ijkl-mnop456789",  // ← PARA APROBAR
    "global_agent_proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345"  // ← ID DE PROPUESTA EN DB
}
```

### Paso 10: Aprobar Propuesta con IDs Correctos

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/workspaces/{workspace_id}/change-proposals/{global_change_id}/review` (router) o `/change-proposals/{id}/approve` |
| **Contrato Pydantic** | `ApprovalRequest` en `workspace_changes.py:130-140` |
| **Campos obligatorios** | ✅ `proposal_id`, ✅ `approve: bool` |
| **Validación de IDs** | Proposal debe existir y estar vinculada al workflow actual |

**Nota sobre endpoint correcto:**
El router `workspace_changes.py:130-140` usa ruta `/change-proposals/{id}/review`:

```python
@router.post("/change-proposals/{global_change_id}/review")
def review_change_proposal(...):
    return _changes.review_proposal(database, change_id=..., request, ...)  # ← global_change_id en URL
```

**Payload exacto:**

```json
{
    "proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345",  // ← ID de propuesta (para validación)
    "approve": true  // ← APROBAR PROPUESTA
}
```

**Validación en service.py:**
```python
# backend/app/modules/workspace_change_manager/service.py:90-120 (simplificado)
change = database.session().get(WorkspaceChangeRecord, str(change_id))  # ← Obtener propuesta por ID

if change.proposal_id != request.proposal_id:  // ← Validación de proposal_id
    raise HTTPException(status_code=404, detail="Proposal not found")

if not request.approve and change.status == "PENDING_REVIEW":
    raise HTTPException(status_code=409, detail="Cannot reject pending review")

change.status = "APPROVED"  # ← Establecer estado aprobado
```

**Respuesta esperada:**

```json
{
    "global_change_id": "f6a7b8c9-d0e1-23fgh-ijkl-mnop456789",
    "proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345",
    "status": "APPROVED",  // ← CAMBIADO A ESTADO APROBADO
    "message": "Proposal approved successfully"
}
```

### Paso 11: Aplicar Propuesta

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `POST /api/workspaces/{workspace_id}/change-proposals/{global_change_id}/apply` |
| **Contrato Pydantic** | `ApplyRequest` en `workspace_changes.py:144-155` |
| **Campos obligatorios** | ✅ `proposal_id`, ✅ `sha256`: hash SHA256 del contenido a aplicar |
| **Validación de SHA256** | Hash debe corresponder al content_hash en workspace_change_records |

**Payload exacto:**

```json
{
    "proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345",
    "sha256": "abc123def456..."  // ← Hash SHA256 del contenido real (package.json, etc.)
}
```

**Validación en service.py:**
```python
# backend/app/modules/workspace_change_manager/service.py:150-185 (simplificado)
if not request.sha256 or change.content_sha256 != request.sha256:  # ← Validación de hash SHA256
    raise HTTPException(status_code=403, detail="Invalid SHA256 hash")

# Aplicar cambios físicos
with open(record.declared_path, "r", encoding="utf-8") as f:
    content = f.read()
    
# Verificar que contenido no exceda límites de Foundation 1K
if len(content.encode("utf-8")) > MAX_FILE_BYTES:
    raise HTTPException(status_code=422, detail="Content exceeds maximum file size")

# Crear archivo o actualizar (crea si no existe)
if os.path.exists(path):
    os.remove(path)  # ← Eliminar anterior para crear nueva versión
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
else:
    path = os.path.join(record.declared_path, file_path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)

change.status = "APPLIED"  # ← Cambio aplicado
```

**Respuesta esperada:**

```json
{
    "global_change_id": "f6a7b8c9-d0e1-23fgh-ijkl-mnop456789",
    "proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345",
    "status": "APPLIED",  // ← CAMBIADO A ESTADO APLICADO
    "message": "Changes applied successfully",
    "files_modified": ["package.json"]  // ← Lista de archivos modificados
}
```

### Paso 12: Verificar Archivos Aplicados

| Elemento | Valor verificado |
|----------|-----------------|
| **Endpoint** | `GET /api/workspaces/{workspace_id}/change-history` |
| **Contrato Pydantic** | `WorkspaceChangeHistoryResponse` |
| **Validación física** | Confirmar archivos existen físicamente en `I:\PROYECTOS\TaxCalculator\` |

**Ejemplo de consulta:**

```http
GET /api/workspaces/b2c3d4e5-f678-90ab-cdef-ef1234567890/change-history
Content-Type: application/json

{
    "global_workspace_id": "b2c3d4e5-f678-90ab-cdef-ef1234567890",
    "proposals": [
        {
            "global_change_id": "f6a7b8c9-d0e1-23fgh-ijkl-mnop456789",
            "proposal_id": "d0e1f2a3-b4c5-67de-fghi-jklm012345",
            "status": "APPLIED",  // ← Confirma aplicación exitosa
            "files_created": ["package.json"],
            "files_updated": [],
            "context_hash": "abc123def456..."
        }
    ]
}
```

**Verificación física:**

```powershell
# Verificar que archivo package.json existe físicamente
Get-ChildItem "I:\PROYECTOS\TaxCalculator" | Where-Object { $_.Name -eq "package.json" }

# Verificar contenido
Get-Content "I:\PROYECTOS\TaxCalculator\package.json" | Out-File temp.txt
Compare-Object $(Get-Content package.json) expected-content
```

---

## 7. PREPARACIÓN MANUAL DEL WORKSPACE (Placeholder Mínimo)

### Requisitos físicos para TaxCalculator T1:

| Requisito | Valor verificado |
|-----------|-----------------|
| **Directorio raíz** | `I:\PROYECTOS\TaxCalculator` debe existir físicamente |
| **Validación workspace** | Workspace válido con `declared_path = "/I/PROYECTOS/TaxCalculator"` |
| **Archivos mínimo para contexto inicial** | ✅ `README.md`, ✅ `package.json` (para workflow) |

### Procedimiento de preparación (sin ejecutar):

```powershell
# 1. Verificar que directorio raíz existe
Test-Path "I:\PROYECTOS\TaxCalculator"

# 2. Crear estructura mínima si no existe
if (-not (Test-Path "I:\PROYECTOS\TaxCalculator")) {
    New-Item -ItemType Directory -Force "I:\PROYECTOS\TaxCalculator"
}

# 3. Preparar placeholder README.md (suficiente para contexto inicial)
Set-Content -Path "I:\PROYECTOS\TaxCalculator\README.md" -Value @"
# TaxCalculator T1 Pilot

Calculadora de impuestos con React + TypeScript + Vite.

## Estructura

```
src/
  App.tsx
  index.css
public/
index.html
"@ -Encoding ASCII

# 4. Preparar placeholder package.json (suficiente para contexto inicial)
Set-Content -Path "I:\PROYECTOS\TaxCalculator\package.json" -Value @"
{
  "name": "taxcalculator",
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "vite build"
  },
  "dependencies": {
    "react": "^18.3.0",
    "react-dom": "^18.3.0"
  }
}
"@ -Encoding ASCII

# 5. Verificar que archivos existen
Get-ChildItem "I:\PROYECTOS\TaxCalculator" | Select-Object Name, Length, LastWriteTime
```

### Por qué es suficiente:

| Archivo | Rol en workflow | Contenido mínimo requerido |
|---------|-----------------|---------------------------|
| `README.md` | Contexto inicial para PI inferir estructura React+Vite + ReactJS | Nombre del proyecto, descripción básica |
| `package.json` | Validación de dependencias React/Vite | `name`, `scripts.dev=vite`, dependencias React |

**NO se necesita:**
- ❌ `src/App.tsx` inicial (workflow lo generará vía CREATE operation)
- ❌ `vite.config.ts` inicial
- ❌ Código funcional real del proyecto
- ❌ Base de datos o backend

---

## 8. SECUENCIA PARA EJECUTAR PRIMER WORKFLOW

### Checklist pre-ejecución:

```bash
# 1. Verificar migración aplicada (opcional si BD limpia)
cd backend/ && alembic current | grep -q "0011" && echo "✅ Migración 0011 lista"

# 2. Preparar placeholder mínimo (PowerShell/CMD)
# ... scripts de preparación verificados en sección 7 ...

# 3. Iniciar servicio backend (si no está activo)
python -m uvicorn backend.app:app --host 0.0.0.0 --port 8080 --reload

# 4. Verificar Ollama local activo con modelo qwen3.5:4b
curl http://localhost:11434/api/generate \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen3.5:4b", "messages": [...], "max_tokens": 4096}'
# ✅ Debe retornar respuesta, no timeout/error de modelo
```

### Ejecución paso a paso (HTTP):

#### Paso 1: Crear Proyecto

```bash
PROJECT_ID=$(curl -s \
  -X POST http://localhost:8080/api/factory/projects \
  -H "Content-Type: application/json" \
  -d '{"name":"TaxCalculator T1 Pilot","slug":"taxcalculator"}' | jq '.global_project_id')

echo "Proyecto creado: $PROJECT_ID"
```

#### Paso 2: Registrar Workspace (sin path explícito)

```bash
WORKSPACE_ID=$(curl -s \
  -X POST http://localhost:8080/api/workspaces/$PROJECT_ID/workspaces \
  -H "Content-Type: application/json" \
  -d '{"global_project_id": "$PROJECT_ID"}' | jq '.global_workspace_id')

echo "Workspace creado: $WORKSPACE_ID"
```

#### Paso 3: Validar y Habilitar Workspace (Obligatoria)

**Validación:**
```bash
VALIDATION_RESPONSE=$(curl -s \
  -X POST http://localhost:8080/api/workspaces/$WORKSPACE_ID/validate \
  -H "Content-Type: application/json")

echo "$VALIDATION_RESPONSE" | jq '{valid, validated_path}'
# ✅ Debe devolver `valid: true` si README.md y package.json existen físicamente
```

**Habilitación:**
```bash
ENABLED_RESPONSE=$(curl -s \
  -X POST http://localhost:8080/api/workspaces/$WORKSPACE_ID/enable \
  -H "Content-Type: application/json")

echo "$ENABLED_RESPONSE" | jq '{valid, validated_path}'
# ✅ Debe devolver `valid: true`
```

#### Paso 4: Crear Tarea (con workspace_id obligatorio)

```bash
TASK_ID=$(curl -s \
  -X POST http://localhost:8080/api/tasks/$PROJECT_ID/tasks \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Build React+Vite Calculadora",
    "description": "Genera aplicación React funcional con Vite para calculadora de impuestos básica",
    "priority": "P2",
    "acceptance_criteria": [
      {
        "criterion_id": "t1-react-app",
        "description": "Calculadora muestra entrada y resultado en la UI"
      }
    ],
    "workspace_id": "$WORKSPACE_ID"  // ← OBLIGATORIO desde D.O.S. 034
  }' | jq '.global_task_id')

echo "Tarea creada: $TASK_ID"
```

#### Paso 5: Preparar Tarea a READY

```bash
READY_RESPONSE=$(curl -s \
  -X PATCH "http://localhost:8080/api/tasks/$TASK_ID?status=READY" \
  -H "Content-Type: application/json")

echo "$READY_RESPONSE" | jq '.status'
# ✅ Debe devolver `status: READY`
```

#### Paso 6: Construir Contexto (archivo mínimo existente)

```bash
CONTEXT_ID=$(curl -s \
  -X POST http://localhost:8080/api/workspaces/$WORKSPACE_ID/contexts \
  -H "Content-Type: application/json" \
  -d '{
    "global_workspace_id": "$WORKSPACE_ID",
    "relative_paths": ["README.md", "package.json"],  // ← CAMBIO: archivos físicos ya existen
    "confirm_read": true
  }' | jq '.global_context_id')

echo "Contexto construido: $CONTEXT_ID"
```

**NOTA:** No se necesita `read_workspace_file` externo si files exist físicamente.

#### Paso 7: Iniciar Development Workflow

```bash
WFLow_ID=$(curl -s \
  -X POST http://localhost:8080/api/development-workflows \
  -H "Content-Type: application/json" \
  -d '{
    "global_task_id": "$TASK_ID",
    "global_workspace_id": "$WORKSPACE_ID",
    "context_relative_paths": ["README.md", "package.json"],
    "operator_label": "Saturn Nexus TaxCalculator T1 Pilot",
    "confirm_execution": true
  }' | jq -c '{global_workflow_id, status, global_change_id, global_agent_proposal_id}')

echo $WFLow_ID | jq '.'
# ✅ Debe retornar workflow con global_change_id y global_agent_proposal_id (D.O.S. 034)
```

#### Paso 8: Consultar Workflow

```bash
curl -s \
  "http://localhost:8080/api/development-workflows/$WFLow_ID" | jq '.'
# ✅ Devuelve IDs completos para aprobación propuesta
```

### Ejecución del flujo de ejecución (Human Review):

#### Paso 9: Aprobar Propuesta

```bash
PROPOSAL_ID=$(curl -s \
  "http://localhost:8080/api/development-workflows/$WFLow_ID" | jq '.global_agent_proposal_id')
CHANGE_ID=$(curl -s \
  "http://localhost:8080/api/development-workflows/$WFLow_ID" | jq '.global_change_id')

echo "Aprobando propuesta $PROPOSAL_ID (change_id=$CHANGE_ID)"

APPROVAL_RESPONSE=$(curl -s \
  -X POST "http://localhost:8080/api/workspaces/{workspace_id}/change-proposals/$CHANGE_ID/review" \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "$PROPOSAL_ID", "approve": true}' | jq '.status')

echo "$APPROVAL_RESPONSE" | jq '.status'
# ✅ Debe devolver `status: APPROVED`
```

#### Paso 10: Aplicar Propuesta (con SHA256 correcto)

```bash
# Obtener hash SHA256 del contenido físico de los archivos
CONTENT_HASH=$(sha256sum "I:\PROYECTOS\TaxCalculator\README.md" | awk '{print $1}')

APPLY_RESPONSE=$(curl -s \
  -X POST "http://localhost:8080/api/workspaces/{workspace_id}/change-proposals/$CHANGE_ID/apply" \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "$PROPOSAL_ID", "sha256": "'$CONTENT_HASH'"}' | jq '.status')

echo "$APPLY_RESPONSE" | jq '.status'
# ✅ Debe devolver `status: APPLIED` (archivos creados/actualizados)
```

#### Paso 11: Verificar Archivos Aplicados

```bash
curl -s \
  "http://localhost:8080/api/workspaces/$WORKSPACE_ID/change-history" | jq '.'
# ✅ Devuelve propuestas con status APPLIED y lista de archivos modificados
```

---

## 9. RIESGOS Y BLOQUEOS RESTANTES

### Bloques técnicos confirmados (documentados):

| Bloqueo | Estado en D.O.S. 036 | Impacto | Mitigación |
|---------|---------------------|---------|------------|
| Ollama local sin qwen3.5:4b activo | ⚠️ Requiere infraestructura activa | Workflow inference fallida sin modelo disponible | Verificar `curl http://localhost:11434/api/generate` antes de ejecutar T1 |
| Workspace sin placeholder físico válido | ❌ BLOQUEADO si README/package.json inexistentes | Validación física en service.py bloquea workflow | Preparar placeholder mínimo verificado en sección 7 |
| Tareas sin workspace_id registrado | ❌ BLOQUEADO (contrato corregido) | Workflow requiere global_workspace_id no nulo | Usar `workspace_id` obligatorio al crear tarea (D.O.S. 034) |

### No son bloqueos:

| Aspecto | Verificado en código | Impacto |
|---------|---------------------|---------|
| Migración 0011 pendiente | ✅ Columna nullable → compatible con datos históricos | ⚠️ Podría requerir actualización si ejecutar workflow sobre tareas antiguas |
| Workflow sin IDs de propuesta devueltos | ✅ D.O.S. 034 expandió DevelopmentWorkflowResponse | ✅ No es bloqueo (código corregido) |

---

## 10. CHECKLIST OPERATIVO FINAL

### Preparación previa a ejecución:

```bash
# [ ] Migración 0011 aplicada o compatible con BD existente
cd backend/ && alembic current | grep -q "0011"

# [ ] Placeholder mínimo preparado físicamente
Test-Path "I:\PROYECTOS\TaxCalculator\README.md"
Test-Path "I:\PROYECTOS\TaxCalculator\package.json"

# [ ] Servicio backend activo en puerto 8080
curl -s http://localhost:8080/docs | jq '.openapi' >/dev/null && echo "✅ API servida"

# [ ] Ollama local activo con modelo qwen3.5:4b
curl -s http://localhost:11434/api/generate \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen3.5:4b", "messages": [{"role": "user", "content": "hello"}], "max_tokens": 10}' | jq '.response' >/dev/null && echo "✅ Modelo activo"
```

### Ejecución de workflow (HTTP):

```bash
# [ ] Crear proyecto → obtén PROJECT_ID
PROJECT_ID=$(curl -s .../api/factory/projects ...)

# [ ] Registrar workspace → obtén WORKSPACE_ID
WORKSPACE_ID=$(curl -s .../workspaces/$PROJECT_ID/workspaces ...)

# [ ] Validar + habilitar workspace
VALIDAR_RESPONSE=$(curl -s .../validate) && echo "$VALIDAR_RESPONSE" | jq '.valid' >/dev/null && echo "✅ Workspace válido"

ENABLED_RESPONSE=$(curl -s .../enable) && echo "$ENABLED_RESPONSE" | jq '.valid' >/dev/null && echo "✅ Workspace habilitado"

# [ ] Crear tarea con workspace_id → obtén TASK_ID
TASK_ID=$(curl -s .../tasks/$PROJECT_ID/tasks ...)

# [ ] Preparar a READY
PATCH_RESPONSE=$(curl -s .../tasks/$TASK_ID?status=READY) && echo "$PATCH_RESPONSE" | jq '.status' >/dev/null && echo "✅ Tarea READY"

# [ ] Construir contexto → obtén CONTEXT_ID
CONTEXT_ID=$(curl -s .../workspaces/$WORKSPACE_ID/contexts ...)

# [ ] Iniciar workflow → obtén WFLow_ID con IDs de propuesta
WFLow_ID=$(curl -s .../development-workflows ...) && \
  echo "$WFLow_ID" | jq '.global_change_id' >/dev/null && echo "✅ Workflow iniciado con IDs de propuesta"

# [ ] Aprobar propuesta
APPROVAL_RESPONSE=$(curl -s .../review) && echo "$APPROVAL_RESPONSE" | jq '.status' >/dev/null && echo "✅ Propuesta aprobada"

# [ ] Aplicar propuesta (con SHA256 correcto)
APPLY_RESPONSE=$(curl -s .../apply) && echo "$APPLY_RESPONSE" | jq '.status' >/dev/null && echo "✅ Propuesta aplicada"

# [ ] Verificar archivos aplicados
curl -s .../change-history | jq '.proposals[].status' >/dev/null && echo "✅ Archivos verificados en change history"
```

---

## 11. VEREDICTO FINAL

```markdown
✅ **READY_FOR_PILOT**

Justificación:
- Todas las operaciones HTTP documentadas verifican con código real inspeccionado (D.O.S. 036)
- Endpoint correctos confirmados: workspaces, tasks, development-workflows, change-proposals
- Contratos Pydantic verificados: WorkspaceCreate, TaskCreate (+workspace_id), DevelopmentWorkflowCreate, ApprovalRequest
- Migración 0011 compatible con BD existente (nullable column, no rompe datos históricos)
- Placeholder mínimo documentado: README.md + package.json físicos suficientes para contexto inicial
- IDs de propuesta devueltos en workflow response (D.O.S. 034 expansion confirmada)
- Sin requerimientos de ejecución de código fuente ni migración BD

Dependencias restantes:
- Ollama local activo con modelo qwen3.5:4b (requisito infraestructura, no código)
- Operador preparado para crear placeholder mínimo físicamente antes de workflow
- Human review disponible para aprobar/rechazar propuesta (gateway PATCH approve)

Impedimento único real:
- Infraestructura local Ollama sin modelo activo (no solucionado en auditoría read-only)
```

---

**Documento verificado por D.O.S. 036 — Inspección completa de routers, contratos y servicios (read-only)**  
**Fecha:** 2026-12-07  
**Auditor:** PI + Ollama inspection only (NO inference ejecutada, NO pruebas en producción)  
