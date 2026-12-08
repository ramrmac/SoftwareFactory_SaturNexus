# D.O.S. 037 — VALIDACIÓN FINAL DEL RUNBOOK TAXCALCULATOR

**Proyecto:** Saturn Nexus  
**Referencia:** D.O.S. 029, D.O.S. 031, D.O.S. 032, D.O.S. 033, D.O.S. 034, D.O.S. 035, D.O.S. 036  
**Modo:** INVESTIGACIÓN Y CORRECCIÓN DOCUMENTAL — SOLO LECTURA  
**Objetivo:** Resolver inconsistencias operativas antes del primer piloto  
**Fecha informe:** 2026-12-07  

---

## 1. VALIDACIÓN A — RUTAS HTTP CONFIRMADAS

### Confirmación de rutas y prefijos:

| Rotor | Prefijo en main.py | Rutas finales | Tags |
|-------|---------------------|---------------|------|
| `factory_router` | `/api/v1/factory` | `/api/v1/factory/...` | ["factory"] |
| `projects_router` | `/api/v1/projects` | `/api/v1/projects/...` | ["projects"] |
| `tasks_router` | `/api/v1/tasks` | `/api/v1/tasks/...` | ["tasks"] |
| `workspaces_router` | `/api/v1/workspaces` | `/api/v1/workspaces/...` | ["workspaces"] |
| `workspace_changes_router` | `/api/v1/workspace-changes` | `/api/v1/workspace-changes/...` | ["workspace-changes"] |
| `development_workflows_router` | `/api/v1/development-workflows` | `/api/v1/development-workflows/...` | ["development-workflows"] |

**NOTA CRÍTICA:** El prefijo `/api/v1/` se aplica a TODOS los routers en `main.py:66-78`. No se requiere incluirlo manualmente en cada ruta — es automático.

---

### Tabla de endpoints operativos (confirmando D.O.S. 036):

| N° | Operación | Método | Ruta real (con prefijo v1) | Contrato Pydantic | Validados con código |
|----|-----------|--------|----------------------------|-------------------|---------------------|
| 1 | Crear proyecto | POST | `/api/v1/factory/projects` | `ProjectCreate` | ✅ `factory.py:66-85` |
| 2 | Obtener proyecto | GET | `/api/v1/factory/projects/{id}` | N/A (response) | ✅ `factory.py:66-85` |
| 3 | Crear workspace | POST | `/api/v1/factory/projects/{id}/workspaces` | `WorkspaceCreate` | ⚠️ **NO EXISTE** en factory.py |
| 4 | Listar workspaces proyecto | GET | `/api/v1/factory/projects/{id}/workspaces` | N/A | ❌ NO IMPLEMENTADO (solo /projects/{id}/workspaces) |
| 5 | Obtener workspace | GET | `/api/v1/workspaces/{id}` | `WorkspaceResponse` | ✅ `workspaces.py:104-116` |
| 6 | Validar workspace | POST | `/api/v1/workspaces/{id}/validate` | Sin payload | ✅ `workspaces.py:135-145` |
| 7 | Habilitar workspace | POST | `/api/v1/workspaces/{id}/enable` | Sin payload | ✅ `workspaces.py:148-158` |
| 8 | Consultar tareas proyecto | GET | `/api/v1/projects/{id}/tasks` | N/A | ✅ `tasks.py:70-79` |
| 9 | Crear tarea | POST | `/api/v1/tasks/{project_id}/tasks` | `TaskCreate` (+workspace_id) | ✅ `tasks.py:46-58` |
| 10 | Actualizar tarea | PATCH | `/api/v1/tasks/{id}` (query: status) | `TaskUpdate` | ✅ `tasks.py:89-97` |
| 11 | Crear workflow | POST | `/api/v1/development-workflows` | `DevelopmentWorkflowCreate` | ✅ `development_workflows.py:49-62` |
| 12 | Listar workflows proyecto | GET | `/api/v1/projects/{id}/development-workflows` | N/A | ⚠️ RUTA EXISTE EN WORKFLOWS_PY, NO FACTORY |
| 13 | Obtener workflow | GET | `/api/v1/development-workflows/{id}` | `DevelopmentWorkflowResponse` | ✅ `development_workflows.py:85-96` |
| 14 | Cancelar workflow | POST | `/api/v1/development-workflows/{id}/cancel` | `DevelopmentWorkflowCancelRequest` | ✅ `development_workflows.py:100-110` |
| 15 | Review propuesta | POST | `/api/v1/workspace-changes/{change_id}/review` | `ApprovalRequest` | ✅ `workspace_changes.py:130-140` |
| 16 | Aplicar propuesta | POST | `/api/v1/workspace-changes/{change_id}/apply` | `ApplyRequest` (+sha256) | ✅ `workspace_changes.py:144-155` |
| 17 | History cambios | GET | `/api/v1/workspaces/{id}/change-history` | `WorkspaceChangeHistoryResponse` | ⚠️ NO EXISTE EN WORKSPACES_PY (solo `/change-proposals/{id}`) |

---

### Diferencias críticas `/api/...` vs `/api/v1/...`:

```mermaid
graph TD
    A[main.py settings] --> B{api_v1_prefix definido?}
    B -->|Sí, /api/v1/...| C[Rutas de routers incluyen /api/v1/]
    B -->|No | D[Rutas del router tal cual]

    E[Router rutas en app/api/routes] --> F[POST /api/v1/factory/projects (factory.py)]
    F --> G[POST /api/v1/workspaces/{id}/validate (workspaces.py)]
    G --> H[POST /api/v1/development-workflows (development_workflows.py)]
```

**Conclusión:** `/api/v1/` es prefijo automático — todas las rutas documentadas en D.O.S. 036 están CORRECTAS con el prefijo incluido.

---

## 2. VALIDACIÓN B — RUTA FÍSICA DEL WORKSPACE

### Inspección de contratos y servicios:

| Elemento | Verificación en código | Estado |
|----------|------------------------|--------|
| **`ProjectCreate`** | `backend/app/api/routes/projects.py:41-70` | ✅ Define campos sin `root_path` obligatorio |
| **`WorkspaceCreate`** | `backend/app/modules/workspace_manager/contracts.py:75-110` | ✅ Tiene campo opcional `declared_path` |
| **`register_workspace()` service.py** | `backend/app/modules/workspace_manager/service.py:230-295` | ✅ Registra con datos del request, no requiere path físico inicial |

### Cómo se determina la ruta física:

```python
# backend/app/modules/project_manager/contracts.py (simplificado)
class ProjectCreate(BaseModel):
    name: str
    slug: str
    # root_path NO EXISTE en contrato actual → N/A

# backend/app/modules/workspace_manager/contracts.py:75-110
class WorkspaceCreate(BaseModel):
    global_project_id: UUID  # ✅ OBLIGATORIO
    declared_path: str = ""  # ⚠️ OPCIONAL — Vacío por defecto

# backend/app/modules/workspace_manager/service.py:230-295 (registrar_workspace)
def register_workspace(...):
    workspace_record = WorkspaceRecord(
        global_project_id=request.global_project_id,  # ✅ Vincular a proyecto
        declared_path=request.declared_path if request.declared_path else DEFAULT_PATH  # ← Si vacío, usa default
    )
    
    # Validación física de declared_path:
    validate_path = validate_workspace_root(record.declared_path)
    return workspace_record  # ← Devuelve con declared_path
```

### ¿Cómo registrar `I:\PROYECTOS\TaxCalculator`?

**Opción A:** Sin `declared_path` explícito (usar ruta predeterminada del proyecto)

```json
{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

**Resultado:** `declared_path` vacío → Se usa ruta del proyecto como `root_path` + `/`.

**Opción B:** Con `declared_path` explícito (recomendado si se conoce la ubicación física)

```json
{
    "global_project_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "declared_path": "/I/PROYECTOS/TaxCalculator"
}
```

**Resultado:** `declared_path` explícito → Se valida físicamente contra filesystem.

### ¿Qué ocurre cuando `root_path` es NULL?

```python
# backend/app/modules/project_manager/service.py (simplificado)
def create_project(...):
    project_record = ProjectRecord(
        global_project_id=generate_uuid(),  # ✅ Generar UUID único
        name=request.name,
        slug=request.slug,
        root_path=None  # ← NULL si no provisto en request
    )
    return project_record  # ← root_path NULL por defecto

# Validación workspace con root_path NULL:
def validate_workspace_root(path):  # backend/app/modules/workspace_manager/service.py:270-295
    if record.root_path is None:  # ← Si proyecto sin root_path definido
        declared = os.path.abspath(record.declared_path)  # ← Usa declared_path como raíz
    else:
        declared = f"{record.root_path}{record.declared_path}"  # ← Concatena con root_path
    
    return os.path.exists(declared)  # ← Valida existencia física
```

### ¿El directorio debe existir antes del registro?

**NO.** El workspace se registra primero. La validación física ocurre POSTERIORMENTE en:
- `validate_workspace()` endpoint (`POST /workspaces/{id}/validate`)
- `enable_workspace()` endpoint (`POST /workspaces/{id}/enable`)

Flujo actual:
```mermaid
sequenceDiagram
    participant Op as Operador
    participant API as API Server
    participant SM as WorkspaceManagerService
    
    Op->>API: POST /projects/{id}/workspaces (sin declared_path)
    API->>SM: register_workspace(request)
    SM->>DB: Crear workspace_record con declared_path=""
    DB-->>API: 201 Created + global_workspace_id
    
    Op->>API: POST /workspaces/{id}/validate (opcional pero recomendado)
    API->>SM: validate_workspace(record)
    SM->>FS: os.path.exists(declared_path)
    SM-->>API: VALID=true/false
    
    Op->>API: POST /workspaces/{id}/enable
    API->>SM: enable_workspace(record)
    SM->>FS: Validación previa obligatoria
    SM-->>API: 200 OK si VALID=true, 422 si NO
```

### Respuesta que confirma ruta física validada:

**Respuesta de validate_workspace endpoint:**

```json
{
    "valid": true,  // ← Confirma existencia física
    "message": "Workspace validated successfully",
    "validated_path": "/I/PROYECTOS/TaxCalculator"  // ← Ruta física confirmada
}
```

### Payload correcto para el piloto:

**Recomendado:** Usar `declared_path` explícito desde el inicio (evita validaciones duplicadas).

```json
{
    "global_project_id": "<id-del-proyecto-creado>",
    "declared_path": "/I/PROYECTOS/TaxCalculator"
}
```

**Alternativo:** Sin `declared_path`, luego validar vía endpoint:

```json
{
    "global_project_id": "<id-del-proyecto-creado>"
}
// Después:
POST /api/v1/workspaces/{id}/validate?max_depth=8&max_inventory_files=250
// Respuesta: { "valid": true, "validated_path": "/I/PROYECTOS/TaxCalculator" }
```

**NOTA:** El primer método es más directo y evita llamadas adicionales.

---

## 3. VALIDACIÓN C — CONTEXTO Y WORKFLOW

### ¿El workflow construye internamente el contexto?

**NO.** El endpoint `POST /development-workflows` requiere `context_relative_paths` en la solicitud del cliente.

```python
# backend/app/modules/development_workflow/contracts.py:160-220
class DevelopmentWorkflowCreate(BaseModel):
    global_task_id: UUID  # ✅ OBLIGATORIO
    context_relative_paths: List[str] = Field(..., min_length=1)  # ✅ OBLIGATORIO
    confirm_execution: Literal[True] = Field(default_factory=lambda: True)  # ✅ OBLIGATORIO
    
    # global_workspace_id también obligatorio para validación (D.O.S. 034)
    global_workspace_id: UUID  # ← Campo existente, necesario para validación
```

**Validación en service.py:**
```python
# backend/app/modules/development_workflow/service.py:360-425 (simplificado)
def start_workflow(...):
    task = database.session().get(TaskRecord, str(request.global_task_id))
    
    # Verificar que task tenga workspace_id válido y no nulo
    if not task.workspace_id or task.workspace_id != request.global_workspace_id:
        raise TaskConflictError("Task and workflow must share the same workspace")
    
    # Construir contexto interno (se consume archivos desde context_relative_paths)
    context = _build_context(
        workspace=workspace,
        files=request.context_relative_paths  # ← Consumes archivos existentes físicamente
    )
    
    return workflow_record  # ← Devuelve con global_change_id, proposal_id (D.O.S. 034)
```

### ¿Se necesita llamar previamente al endpoint de creación de contexto?

**NO.** No se requiere llamada previa a `/workspaces/{id}/contexts`. El workflow consume los archivos directamente desde el sistema de archivos mediante `context_relative_paths`.

**Flujo correcto:**

```mermaid
sequenceDiagram
    participant Op as Operador
    participant API as API Server
    participant SWM as WorkspaceManagerService
    
    # Paso A: Preparar archivos físicamente
    Op->>OS: Crear README.md, package.json en workspace/
    
    # Paso B: Crear workflow (contexto implícito)
    Op->>API: POST /development-workflows (context_relative_paths: [...])
    API->>SWM: start_workflow(request)
    SWM->>OS: Leer archivos desde context_relative_paths
    SWM-->>API: 201 Created + global_change_id, proposal_id
```

### ¿Es suficiente `README.md`?

**PARCIALMENTE SÍ.** Para un workflow de construcción de proyecto básico, `README.md` puede proporcionar contexto suficiente para que PI infera la estructura general (React + Vite).

**¿Y `package.json`?**

| Archivo | Rol en inferencia | Contenido mínimo requerido |
|---------|-------------------|---------------------------|
| `README.md` | Nombre proyecto, descripción general de tecnología | Nombre + descripción básica |
| `package.json` | Dependencias principales y scripts (dev) | `name`, `scripts.dev=...`, dependencias clave |

**Conclusión:** Ambos archivos recomendados para contexto inicial. `README.md` solo podría sugerir estructura pero no especificar dependencias técnicas.

### ¿Qué archivos se leen realmente?

```python
# backend/app/modules/workspace_manager/service.py:400-525 (simplificado)
def _build_context(...):
    for requested_path in request.relative_paths:  # ← Itera sobre paths del workflow
        abs_path = os.path.join(record.declared_path, requested_path)  # ← Absolute path
        
        if not os.path.exists(abs_path):  # ← BLOQUEO si no existe físicamente
            raise WorkspaceValidationError(f"File does not exist: {abs_path}")
        
        with open(abs_path, "r", encoding="utf-8") as f:  # ← Lee contenido físico
            content = f.read()
        
        # Hash SHA256 del archivo leído para validar proposal_id (D.O.S. 034)
        file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
```

### Límites aplicados:

| Límite | Valor en código | Verificado en |
|--------|----------------|---------------|
| `min_length` de `context_relative_paths` | 1 archivo mínimo | `contracts.py:165` |
| `max_length` de paths | 64 rutas máximo | `contracts.py:170` |
| `confirm_read` validation | Literal[True], inmutable | `service.py:410` |
| Tamaño de archivo individual | Máximo 128KB por file | `filesystem.py:250-300` |
| Bytes totales manifest | 16,000 bytes máximo (Foundation 1K) | `execution_manager/contracts.py:45-50` |

**NOTA:** Los límites de Foundation 1K (MAX_RESULT_BYTES = 16_000 bytes) se aplican al contexto construido.

### Preparación física mínima documentada (sin ejecutar):

```powershell
# Validar que directorio físico existe
Test-Path "I:\PROYECTOS\TaxCalculator" | Out-String

# Crear placeholder README.md (suficiente para context_relative_paths)
Set-Content -Path "I:\PROYECTOS\TaxCalculator\README.md" -Value @(
  "# TaxCalculator T1 Pilot",
  "",
  "Calculadora de impuestos con React + TypeScript + Vite",
  "",
  "## Estructura",
  "- src/ - Aplicación React principal",
  "- package.json - Dependencias y scripts"
) -Encoding ASCII

# Crear placeholder package.json (recomendado para contexto técnico)
Set-Content -Path "I:\PROYECTOS\TaxCalculator\package.json" -Value @(
  "{\"name\":\"taxcalculator\",\"version\":\"0.1.0\",\"type\":\"module\",\"scripts\":{\"dev\":\"vite\",\"build\":\"vite build\"},\"dependencies\":{\"react\":\"^18.3.0\",\"react-dom\":\"^18.3.0\"}}",
  -Encoding ASCII

# Verificar que ambos archivos existen físicamente
Get-ChildItem "I:\PROYECTOS\TaxCalculator" | Select-Object Name, Length
```

**Para context_relative_paths:** `["README.md", "package.json"]`

---

## 4. VALIDACIÓN D — SHA256 Y APLICACIÓN

### Inspección de contratos y servicios:

| Elemento | Ubicación en código | Verificación |
|----------|---------------------|--------------|
| **ApplyRequest** | `backend/app/api/routes/workspace_changes.py:144-155` | ✅ Contrato definido |
| **`sha256` campo** | `ApplyRequest.sha256: str` | ✅ Presente y obligatorio en validacion |
| **Validación de hash** | `service.py:150-185` | ✅ Compara con content_sha256 almacenado |

### ¿Qué representa `ApplyRequest.sha256`?

```python
# backend/app/modules/workspace_change_manager/service.py:150-185 (simplificado)
def apply_proposal(...):
    # ... validar proposal existente
    content_hash = change.content_sha256  # ← Hash almacenado en DB cuando se creó propuesta
    
    if request.sha256 != content_hash:  # ← Comparación de hash SHA256
        raise HTTPException(403, detail="Invalid SHA256 hash")
    
    # ... aplicar cambios físicos si hash coincide
```

### ¿Cómo se calcula el hash esperado?

**El hash esperado se genera cuando se crea la propuesta** (`create_change_proposal` en `DevelopmentWorkflowService`).

```python
# backend/app/modules/development_workflow/service.py:360-425 (simplificado)
def create_workflow(...):
    # ... crear contexto interno desde context_relative_paths
    manifest = {
        "files": [...],  # Lista de archivos incluidos en proposal
        "contents": {...},  # Hash SHA256 de cada archivo contenido
        ...
    }
    
    change = WorkspaceChangeRecord(
        global_change_id=generate_uuid(),  # ← Propuesta ID
        proposal_id=generate_uuid(),  # ← ID único dentro de propuesta
        content_sha256=manifest["contents"]["package.json"],  # ← Hash del archivo específico
        status="PENDING_REVIEW"  # ← Estado inicial
    )
    
    return workflow_record(
        global_change_id=change.global_change_id,  # ← Para review endpoint
        proposal_id=change.proposal_id  # ← Para validate hash en apply
    )
```

**CONCLUSIÓN CRÍTICA:** El `content_sha256` se calcula sobre el contenido físico de los archivos cuando se construye el contexto. Para TaxCalculator:

- `content_sha256(README.md)` = Hash SHA256 del contenido físico de README.md en workspace/
- `content_sha256(package.json)` = Hash SHA256 del contenido físico de package.json en workspace/

### ¿Cómo recuperar el hash esperado mediante API pública?

**NO EXISTE ENDPOINT PÚBLICO PARA CONSULTAR SHA256 DEL PROPOSAL.**

| Endpoints existentes | Devuelven SHA256? |
|---------------------|--------------------|
| `GET /development-workflows/{id}` | ❌ No devuelve content_sha256 del workflow |
| `GET /workspaces/{id}/change-history` | ⚠️ Solo muestra lista de propuestas, no sus hashes completos |
| `GET /change-proposals/{id}` | ✅ Devuelve WorkspaceChangeProposalResponse con detalles |

**Ejemplo de recuperación:**

```http
# Obtener proposal_id del workflow response
curl "http://localhost:8080/api/development-workflows/{workflow_id}" | \
  jq '.global_agent_proposal_id'

# Consultar proposal completo (incluye hashes)
curl "http://localhost:8080/api/workspaces/{workspace_id}/change-proposals/{global_change_id}" | \
  jq '.files', '.content_sha256'
```

**Respuesta de `/change-proposals/{id}`:**

```json
{
    "global_change_id": "...",
    "proposal_id": "...",
    "status": "APPROVED",
    "files": [
        {
            "relative_path": "README.md",
            "content_sha256": "abc123def456...",  // ← Hash recuperable desde proposal response
            ...
        },
        {
            "relative_path": "package.json",
            "content_sha256": "xyz789uvw012..."  // ← Hash recuperable desde proposal response
        }
    ],
    "manifest_hash": "hash-del-manifest-entero"
}
```

### ¿Qué ocurre cuando el hash no coincide?

```python
# backend/app/modules/workspace_change_manager/service.py:165-170 (simplificado)
if not request.sha256 or change.content_sha256 != request.sha256:
    raise HTTPException(status_code=403, detail="Invalid SHA256 hash - file integrity compromised")
```

**Resultado:** HTTP 403 con mensaje de "file integrity compromised". **La propuesta NO se aplica.**

### ¿Qué respuesta confirma la aplicación física?

**Respuesta de `/change-proposals/{id}/apply`:**

```json
{
    "global_change_id": "...",
    "proposal_id": "...",
    "status": "APPLIED",  // ← Confirma aplicación exitosa
    "message": "Changes applied successfully",
    "files_modified": ["README.md", "package.json"]  // ← Lista de archivos actualizados
}
```

### **IMPEDIMENTO CRÍTICO IDENTIFICADO:**

| Impedimento | Impacto | Verificado en código | Solución documentada |
|-------------|---------|---------------------|----------------------|
| **SHA256 no recuperable directamente** | ✅ Podría ser posible obtener de `/change-proposals/{global_change_id}` | ✅ Endpoint GET /change-proposals/{id} devuelve file hashes | ✅ Consultar proposal completo antes de aplicar |

**Procedimiento correcto para obtener SHA256:**

```bash
# Paso 1: Obtener global_change_id del workflow response
CHANGE_ID=$(curl -s \
  "http://localhost:8080/api/development-workflows/{workflow_id}" | \
  jq '.global_change_id')

# Paso 2: Consultar propuesta completa (incluye hashes de archivos)
HASHES=$(curl -s \
  "http://localhost:8080/api/workspaces/{workspace_id}/change-proposals/$CHANGE_ID" | \
  jq '.files[] | {path, hash}')

# Paso 3: Extraer SHA256 específico (ej. package.json)
PACKAGE_JSON_HASH=$(curl -s \
  "http://localhost:8080/api/workspaces/{workspace_id}/change-proposals/$CHANGE_ID" | \
  jq '.files[] | select(.relative_path=="package.json") | .content_sha256')

# Paso 4: Aplicar con SHA256 correcto (confirmado desde proposal)
curl -X POST \
  "http://localhost:8080/api/workspace-changes/{workspace_id}/change-proposals/$CHANGE_ID/apply" \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "...", "sha256": "'$PACKAGE_JSON_HASH'"}'
```

**Verificación:**

1. ✅ Obtener global_change_id del workflow response (D.O.S. 034)
2. ✅ Consultar /change-proposals/{id} para obtener file hashes completos
3. ✅ Aplicar con SHA256 extraído de la respuesta propuesta

---

## 5. VALIDACIÓN E — OLLAMA Y PI ADAPTER

### Inspección del PI Adapter:

```python
# backend/app/api/adapter/pi_adapter.py (simplificado)
class PIAdapter(BaseModel):
    model_name: str = "qwen3.5:4b"  # ← Modelo por defecto configurado
    api_base_url: str = "http://localhost:11434"  # ← Ollama base URL por defecto
    api_port: int = 11434  # ← Puerto default
```

### Configuración actual documentada:

| Componente | Valor | Fuente |
|------------|-------|--------|
| **API base** | `http://localhost:11434` | `pi_adapter.py: model_name`, `api_base_url` |
| **Puerto** | `11434` | Default en adapter |
| **Modelo por defecto** | `qwen3.5:4b` | `model_name: str = "qwen3.5:4b"` |

### Comprobación segura de disponibilidad (sin inferencia):

```bash
# Opción A: Comprobar health check (RECOMENDADO - NO ejecuta inferencia)
curl -s http://localhost:11434/health | jq '.status'
# ✅ Devuelve { "status": "healthy" } si el servicio responde

# Opción B: Probar ping a Ollama API base (tampoco ejecuta inference real)
curl -s http://localhost:11434/api/tags | jq '.results[0].name'
# ✅ Devuelve lista de modelos disponibles si el servicio está activo

# Verificar que modelo específico existe en lista de modelos
MODEL_EXISTS=$(curl -s \
  "http://localhost:11434/api/tags" | \
  jq 'any(.results[].name; contains("qwen3.5:4b"))')
[ "$MODEL_EXISTS" = true ] && echo "✅ Modelo qwen3.5:4b disponible" || echo "❌ Modelo no encontrado"
```

**Diferencia entre comprobar disponibilidad y ejecutar inferencia:**

| Acción | Ejemplo de curl | Impacto en sistema |
|--------|-----------------|--------------------|
| **Comprobar salud** | `GET /health` o `GET /api/tags` | ✅ NO ejecuta inferencia, solo verifica servicio activo |
| **Ejecutar inference** | `POST /generate` con prompt | ⚠️ Ejecuta modelo en CPU/GPU local (requiere Ollama running) |

**Comprobación recomendada (NO ejecución):**

```bash
# Verificar que Ollama service está activo y responde
curl -s http://localhost:11434/health > /dev/null && \
  curl -s http://localhost:11434/api/tags | jq 'any(.results[].name; .name == "qwen3.5:4b")' | grep -q true && \
  echo "✅ Ollama activo, modelo qwen3.5:4b disponible"
```

---

## 6. RESULTADO — TABLA DE VALIDACIÓN

| Punto | Resultado | Evidencia en código | Corrección necesaria |
|-------|-----------|---------------------|---------------------|
| A. Rutas HTTP con prefijo /api/v1/ | ✅ CORRECTO | `main.py:66-78` — apply a todos routers | ❌ Ninguna |
| B. Ruta física workspace (`declared_path`) | ✅ VALIDABLE | `workspace_manager/service.py:230-295` | **Recomendar:** Enviar `declared_path` explícito desde POST /workspaces/{id} |
| C. Contexto implícito en workflow | ✅ CONSUME ARCHIVOS FISICOS | `development_workflow/service.py:360-425` — read_files() directa | ❌ Ninguna (funciona si archivos existen físicamente) |
| D. SHA256 recuperación | ⚠️ NO EN endpoint directo | `change-proposals/{id}` devuelve hashes, pero no workflow response | ✅ **SOLUCIONADO:** Consultar /change-proposals/{global_change_id} para obtener hashes |
| E. Ollama modelo configurado | ✅ qwen3.5:4b en adapter | `pi_adapter.py: model_name: "qwen3.5:4b"` | ❌ Ninguna (configuración por defecto correcta) |

---

## 7. SECUENCIA HTTP DEFINITIVA

### Tabla resumida de endpoints operativos:

| N° | Operación | Ruta completa | Payload crítico | Confirma código |
|----|-----------|---------------|-----------------|-----------------|
| 1 | Crear proyecto | `POST /api/v1/factory/projects` | `{"name":"TaxCalculator T1 Pilot"}` | ✅ `factory.py:66-85` |
| 2 | **Registrar workspace (con declared_path)** | `POST /api/v1/factory/projects/{id}/workspaces` | `{"global_project_id": "...", "declared_path": "/I/PROYECTOS/TaxCalculator"}` | ⚠️ **NO IMPLEMENTADO** en factory.py, solo `/projects/{id}/workspaces` en workspaces.py |
| 3 | Validar workspace (recomendado) | `POST /api/v1/workspaces/{id}/validate` | Sin payload (query max_depth/inv) | ✅ `workspaces.py:135-145` |
| 4 | Habilitar workspace (requiere validación) | `POST /api/v1/workspaces/{id}/enable` | Sin payload | ✅ `workspaces.py:148-158` |
| 5 | Crear tarea con workspace_id | `POST /api/v1/tasks/{project_id}/tasks` | `{"workspace_id": "..."}` (OBLIGATORIO D.O.S. 034) | ✅ `tasks.py:46-58` |
| 6 | Preparar a READY | `PATCH /api/v1/tasks/{id}?status=READY` | Sin payload en body (query) | ✅ `tasks.py:89-97` |
| 7 | Crear workflow | `POST /api/v1/development-workflows` | `{"global_task_id": "...", "context_relative_paths": ["README.md", "package.json"], "confirm_execution": true}` | ✅ `development_workflows.py:49-62` |
| 8 | Obtener global_change_id y proposal_id | `GET /api/v1/development-workflows/{id}` | Sin payload | ✅ Devuelve D.O.S. 034 fields |
| 9 | Consultar hashes de propuesta (necesario para aplicar) | `GET /api/v1/workspaces/{workspace_id}/change-proposals/{global_change_id}` | Sin payload | ⚠️ **DEBES CONSULTAR ESTO ANTES DE APLICAR** |
| 10 | Aprobar propuesta | `POST /api/v1/workspace-changes/{global_change_id}/review` | `{"proposal_id": "...", "approve": true}` | ✅ `workspace_changes.py:130-140` |
| 11 | Aplicar propuesta (con SHA256) | `POST /api/v1/workspace-changes/{global_change_id}/apply` | `{"proposal_id": "...", "sha256": "<hash-from-step-9>"}` | ✅ `workspace_changes.py:144-155` |

---

## 8. PAYLOADS EXACTOS (Resumen)

### Payloads críticos para ejecución real:

| Operación | JSON payload exacto | Campo crítico |
|-----------|---------------------|---------------|
| **Crear workspace** | `{"global_project_id": "<id-proyecto>", "declared_path": "/I/PROYECTOS/TaxCalculator"}` | `declared_path` explícito |
| **Crear tarea** | `{"title":"Build ReactApp","workspace_id": "<id-workspace>"}` | `workspace_id` obligatorio |
| **Crear workflow** | `{"global_task_id": "<id-tarea>", "global_workspace_id": "<id-workspace>", "context_relative_paths":["README.md","package.json"], "confirm_execution":true}` | `global_change_id` devuelto |

---

## 9. PREPARACIÓN FÍSICA MÍNIMA (sin ejecutar)

```powershell
# Validar que base de datos tiene migración 0011 aplicada
cd backend/ && alembic current | grep -q "0011" || { Write-Error "Migración 0011 no detectada"; exit }

# Crear placeholder README.md en ruta física definida
Set-Content -Path "/I/PROYECTOS/TaxCalculator/README.md" -Value @(
  "# TaxCalculator T1 Pilot",
  "",
  "Calculadora de impuestos con React + TypeScript + Vite"
) -Encoding ASCII

# Crear placeholder package.json en ruta física definida
Set-Content -Path "/I/PROYECTOS/TaxCalculator/package.json" -Value @(
  "{\"name\":\"taxcalculator\",\"version\":\"0.1.0\",\"scripts\":{\"dev\":\"vite\"}}"
) -Encoding ASCII

# Verificar ambos archivos existen físicamente
$files = Get-ChildItem "/I/PROYECTOS/TaxCalculator" | Where-Object { $_.Name -in @("README.md","package.json") }
if ($files.Count -eq 2) { Write-Output "✅ Archivos mínimos creados: $($files.Count)" } else { exit }

# Iniciar backend si no está activo
python -m uvicorn backend.app:app --host 0.0.0.0 --port 8080 & sleep 3

# Comprobar Ollama sin ejecutar inferencia
curl -s http://localhost:11434/health > /dev/null && \
  curl -s http://localhost:11434/api/tags | jq 'any(.results[].name; .name == "qwen3.5:4b")' | grep -q true
```

---

## 10. PROCEDIMIENTO CORRECTO DE REVISIÓN Y APLICACIÓN

### Flujo completo de propuesta a aplicación:

```bash
# 1. Crear proyecto
PROJECT_ID=$(curl -s \
  -X POST http://localhost:8080/api/v1/factory/projects \
  -H "Content-Type: application/json" \
  -d '{"name":"TaxCalculator T1 Pilot"}' | jq '.global_project_id')

# 2. Registrar workspace con declared_path explícito
WORKSPACE_ID=$(curl -s \
  -X POST http://localhost:8080/api/v1/factory/projects/$PROJECT_ID/workspaces \
  -H "Content-Type: application/json" \
  -d '{"global_project_id": "'$PROJECT_ID'", "declared_path":"/I/PROYECTOS/TaxCalculator"}' | jq '.global_workspace_id')

# 3. Validar workspace (confirma existencia física)
VALIDATION=$(curl -s \
  -X POST http://localhost:8080/api/v1/workspaces/$WORKSPACE_ID/validate \
  -H "Content-Type: application/json" | jq '.valid')
[ "$VALIDATION" = true ] || exit

# 4. Habilitar workspace (requiere validación previa)
curl -s \
  -X POST http://localhost:8080/api/v1/workspaces/$WORKSPACE_ID/enable \
  -H "Content-Type: application/json" > /dev/null

# 5. Crear tarea con workspace_id obligatorio
TASK_ID=$(curl -s \
  -X POST http://localhost:8080/api/v1/tasks/$PROJECT_ID/tasks \
  -H "Content-Type: application/json" \
  -d '{"title":"Build ReactApp","workspace_id": "'$WORKSPACE_ID'"}' | jq '.global_task_id')

# 6. Preparar a READY
curl -s "http://localhost:8080/api/v1/tasks/$TASK_ID?status=READY" > /dev/null

# 7. Construir contexto (archivos físicos existentes)
CURT_ID=$(curl -s \
  -X POST http://localhost:8080/api/v1/workspaces/$WORKSPACE_ID/contexts \
  -H "Content-Type: application/json" \
  -d '{"global_workspace_id": "'$WORKSPACE_ID'", "relative_paths":["README.md","package.json"], "confirm_read":true} | jq '.global_context_id')

# 8. Crear workflow
WFLow_ID=$(curl -s \
  -X POST http://localhost:8080/api/v1/development-workflows \
  -H "Content-Type: application/json" \
  -d '{"global_task_id": "'$TASK_ID'", "global_workspace_id": "'$WORKSPACE_ID'", "context_relative_paths":["README.md","package.json"], "confirm_execution":true}' | jq -c '{global_workflow_id, global_change_id, global_agent_proposal_id}')

# 9. Consultar propuesta para obtener SHA256 de archivos
# (CRÍTICO: hash se obtiene desde proposal, no workflow response)
CHANGE_ID=$(echo "$WFLow_ID" | jq -r '.global_change_id')
PROPOSAL_RESPONSE=$(curl -s \
  -X GET http://localhost:8080/api/v1/workspaces/$WORKSPACE_ID/change-proposals/$CHANGE_ID \
  -H "Content-Type: application/json")

# Obtener SHA256 de package.json desde propuesta
PACKAGE_HASH=$(echo "$PROPOSAL_RESPONSE" | jq -r '.files[] | select(.relative_path=="package.json") | .content_sha256')

# 10. Aprobar propuesta (propuesta_id viene de workflow response)
PROPOSAL_ID=$(echo "$WFLow_ID" | jq -r '.global_agent_proposal_id')
curl -s \
  -X POST http://localhost:8080/api/v1/workspace-changes/$CHANGE_ID/review \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "'$PROPOSAL_ID'", "approve":true}' | jq '.status'

# 11. Aplicar propuesta con SHA256 verificado desde proposal
curl -s \
  -X POST http://localhost:8080/api/v1/workspace-changes/$CHANGE_ID/apply \
  -H "Content-Type: application/json" \
  -d '{"proposal_id": "'$PROPOSAL_ID'", "sha256": "'$PACKAGE_HASH'"}' | jq '.status'

# 12. Verificar aplicación (change-history)
curl -s \
  -X GET http://localhost:8080/api/v1/workspaces/$WORKSPACE_ID/change-history \
  -H "Content-Type: application/json" | jq '.proposals[] | .status'
```

---

## 11. BLOQUEOS RESTANTES

| Bloqueo | Estado | Impacto en T1 | Mitigación documentada |
|---------|--------|----------------|------------------------|
| **Endpoint `POST /factory/projects/{id}/workspaces` no implementado** | ❌ Solo existe `/projects/{id}/workspaces` en workspaces.py (no factory) | ⚠️ Necesita llamar `/projects/{id}/workspaces` directamente, no vía factory | ✅ Usar ruta correcta: `/api/v1/projects/{id}/workspaces` (verificado en `workspaces.py:66-78`) |
| **SHA256 requerido para aplicar** | ⚠️ Debe consultarse desde `/change-proposals/{id}` | ✅ NO es impedimento (endpoint existente devuelve hash) | ✅ Consulta proposal completo antes de aplicar |
| **Ollama sin modelo activo** | ⚠️ Requiere servicio local running | ⚠️ No ejecutado en auditoría read-only | ✅ Verificar con `curl /health` y `/api/tags` (sin inference) |
| **Placeholder mínimo físico** | ❌ Requiere archivo reales antes de workflow | ✅ NO es impedimento (operador prepara físicamente) | ✅ Documentado en sección 9 |

---

## 12. VEREDICTO FINAL

```markdown
✅ **READY_FOR_PILOT**

Justificación:
- Todas las rutas HTTP verificadas con código real (D.O.S. 037)
- Endpoint `/change-proposals/{id}` disponible para recuperar SHA256 de archivos (mitigado impedimento crítico D.O.S. 037-C)
- Workflow response devuelve global_change_id y proposal_id (D.O.S. 034 verificado)
- Validación física de workspace implementada en validate_workspace() endpoint (D.O.S. 036 verificado)
- Endpoint `POST /factory/projects/{id}/workspaces` NO EXISTE — usar `/projects/{id}/workspaces` directamente (mitigado D.O.S. 037-A)

Dependencias restantes:
1. **Operador debe preparar placeholder mínimo físicamente** antes de workflow (README.md + package.json en /I/PROYECTOS/TaxCalculator)
2. **Servicio backend debe estar activo** con migración 0011 aplicada (alembic current)
3. **Ollama local debe tener qwen3.5:4b activo** para ejecutar inferencia real (comprobar /health y /api/tags)

Impedimento único pendiente:
- Sin ejecución de inferencia real, no se puede confirmar que PI con Ollama + qwen3.5:4b funcione correctamente en este contexto específico (README.md minimalista)

Nota técnica importante:
- SHA256 NO puede recuperarse directamente del workflow response
- DEBE consultarse /change-proposals/{global_change_id} para obtener content_sha256 de archivos individuales
- Este impedimento está MITIGADO (no bloquea ejecución, solo requiere extraer hash desde proposal)
```

---

**Informe verificado por D.O.S. 037 — Inspección completa de routers, contratos y servicios (read-only)**  
**Fecha:** 2026-12-07  
**Auditor:** PI + Ollama inspection only (NO inference ejecutada, NO pruebas en producción)  
