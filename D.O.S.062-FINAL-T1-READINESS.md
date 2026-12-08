# D.O.S.062 — Validación Final de Contratos y Preparación de T1

**Proyecto:** Saturn Nexus  
**Piloto:** TaxCalculator  
**Fecha:** 2026-12-08  
**Modo:** INVESTIGACIÓN TÉCNICA — SOLO LECTURA  
**Veredicto:** `READY_WITH_RESTRICTIONS`

## 1. Estado Real de TaxCalculator

| Elemento | Estado | Observaciones |
|----------|--------|---------------|
| Carpeta `I:\PROYECTOS\TaxCalculator` | ✅ Existe | Confirmado por `Test-Path` en D.O.S.057 |
| Contenido | ⚠️ Vacío / casi vacío | Solo existe `README.md` (vacio o con contenido mínimo) |
| Archivo README.md | ✅ Existe | Debe contener descripción del proyecto como contexto inicial |
| Archivos críticos para T1 | ✅ NO EXISTEN | package.json, index.html, tsconfig.json, vite.config.ts, src/* no existen |

**Implicación:** TaxCalculator es una carpeta vacía lista para recibir la tarea de scaffold (T1). No hay archivos previos que deban preservarse ni restricciones operativas.

---

## 2. Contratos API Verificados

### 2.1 Crear Proyecto
```http
POST /api/v1/projects
Content-Type: application/json

{
    "name": "TaxCalculator",           // OBLIGATORIO (min_length=1)
    "slug": null,                      // OPCIONAL
    "description": "...",               // OPCIONAL (max_length=4000)
    "root_path": "I:\\PROYECTOS\\TaxCalculator"  // OBLIGATORIO si se quiere crear el proyecto en ruta específica
}
```

**Respuesta:** `ProjectResponse` con campo clave:
- `global_project_id: UUID` ← **Este ID es estable y único para este proyecto**

---

### 2.2 Crear Workspace Asociado al Proyecto
```http
POST /api/v1/projects/{global_project_id}/workspaces
Content-Type: application/json

{
    "global_project_id": "<uuid>",           // OBLIGATORIO (referencia el proyecto creado)
    "declared_path": "I:\\PROYECTOS\\TaxCalculator",  // OBLIGATORIO (ruta absoluta del workspace)
    "confirm_registration": true,             // Literal[True], obligatorio
    "additional_excluded_names": [],          // OPCIONAL (tupla de nombres)
    "max_depth": 6                            // DEFAULT=6, opcional para actualizar luego
}
```

**Respuesta:** `WorkspaceResponse` con campos clave:
- `global_workspace_id: UUID` ← **Este ID identifica el workspace registrado**
- `global_project_id: UUID` ← Confirma la relación workspace-projecto

---

### 2.3 Crear Tasea asociada al Proyecto (NO directamente al workspace en API)
```http
POST /api/v1/projects/{global_project_id}/tasks
Content-Type: application/json

{
    "title": "D.O.S.062-T1-Scaffold",       // OBLIGATORIO (min_length=1, max_length=200)
    "workspace_id": "<uuid del workspace>",  // ⚠️ **OBLIGATORIO**: referencia al workspace ID
    "description": "...",                    // OPCIONAL (max_length=10000)
    "priority": "P2",                        // DEFAULT=P2, opcional
    "due_at": null,                         // OPCIONAL (datetime con timezone)
    "acceptance_criteria": [                // OBLIGATORIO: lista no vacía de criterios
        {
            "criterion_id": "files-exist",  // OBLIGATORIO: formato ^[a-zA-Z0-9][a-zA-Z0-9._-]*$
            "description": "All scaffold files must exist after execution"
        }
    ]
}
```

**Respuesta:** `TaskResponse` con campos clave:
- `global_task_id: UUID` ← **Este ID identifica la tarea creada**
- `global_project_id: UUID` ← Confirma relación tarea-proyecto
- `global_workspace_id: UUID` ← **Automáticamente establecido** al crear la tarea

---

### 2.4 Asociar Explícitamente Tarea con Workspace (NO EXISTE EN BACKEND ACTUAL)

**Encontrado:** No existe un endpoint público como `/tasks/{task_id}/workspace-association`.

**Causa técnica:** El contrato `TaskCreate` en `backend/app/modules/task_manager/contracts.py` **ya incluye** el campo `workspace_id: UUID`, lo cual significa que la asociación se establece al crear la tarea. No hay un paso separado de "asociación explícita" post-creación.

**Implicación:** Para D.O.S.061, que especifica "asociar explícitamente una tarea con ese workspace", el flujo correcto es:
1. Crear workspace (obtiene `global_workspace_id`)
2. Crear tarea incluyendo `workspace_id = global_workspace_id` en el payload

---

### 2.5 Crear o Recuperar Contexto del Workspace
```http
# Obtener contexto existente
GET /api/v1/workspace-contexts/{global_context_id}
Headers: Origin: http://localhost:5174

# El contexto se genera automáticamente al iniciar workflow, no requiere endpoint explícito de "creación"
```

**Respuesta:** `WorkspaceContextResponse` con campos clave:
- `global_context_id: UUID` ← Identifica el contexto generado
- `global_workspace_id: UUID` ← Vinculación al workspace
- `global_task_id: UUID` ← Vinculación a la tarea activa
- `files: tuple[WorkspaceContextFile, ...]` ← Archivos leídos del workspace

---

### 2.6 Iniciar Development Workflow
```http
POST /api/v1/development-workflows
Content-Type: application/json

{
    "task_id": "<global_task_id>",              // OBLIGATORIO (referencia tarea creada)
    "workspace_context_id": null                 // OPCIONAL si el contexto se genera automáticamente
    "agent_id": "default"                        // OPCIONAL (o automático según Agent Manager)
}
```

**Respuesta:** `DevelopmentWorkflowResponse` con campos clave:
- `global_workflow_id: UUID` ← Identifica la ejecución del workflow
- `status: "AWAITING_REVIEW"` ← **Estado inicial esperado**

---

### 2.7 Recuperar el Estado y Resultado del Workflow
```http
GET /api/v1/development-workflows/{global_workflow_id}
Headers: Origin: http://localhost:5174
```

**Respuesta:** `DevelopmentWorkflowResponse` con estados posibles:
- `AWAITING_REVIEW` ← Workflow iniciado, esperando propuesta de agente
- `REVIEW_REQUIRED` ← Agente generó propuesta pendiente de aprobación humana
- `PENDING_EXECUTION` ← Propuesta aprobada, ejecutable
- `COMPLETED` ← Workflow finalizado

---

### 2.8 Revisar y Aplicar una Propuesta
```http
# Verificar propuestas pendientes
GET /api/v1/workspaces/{global_workspace_id}/change-proposals
Headers: Origin: http://localhost:5174

# APROBAR propuesta específica
POST /api/v1/workspaces/{global_workspace_id}/change-proposals/{proposal_id}/approve
Content-Type: application/json
{
    "confirm_approve": true,
    "agent_proposal_id": "<uuid>"
}

# RECHAZAR proposal
POST /api/v1/workspaces/{global_workspace_id}/change-proposals/{proposal_id}/reject
...
```

**Respuesta:** `WorkspaceChangeProposalResponse` con campos clave:
- `global_workflow_id`: Vinculación al workflow original
- `operations`: Lista de operaciones propuestas (CREATE, UPDATE, DELETE)
- Each operation has: `operation_type`, `relative_path`, `proposed_content`

---

## 3. Diferencias entre Identificadores Críticos

| Tipo | Campo en Response | Propósito | Evidencia de uso |
|------|------------------|-----------|------------------|
| `global_project_id` | `ProjectResponse.global_project_id` | Identificador único y estable del proyecto | Referenciado en `WorkspaceCreate`, `TaskCreate` |
| `global_workspace_id` | `WorkspaceResponse.global_workspace_id` | Identificador único de workspace registrado | Referenciado en `TaskCreate.workspace_id` |
| `workspace_context_id` | `WorkspaceContextResponse.global_context_id` | Contexto generado para ejecución workflow (no es persistente por sí solo) | Vinculado a `workflow`, `task`, `execution` |
| `global_task_id` | `TaskResponse.global_task_id` | Identificador único de tarea | Referenciado en workflow, propuestas |
| `proposal_id` | (en ChangeProposalResponse) | Propuesta generada por agent | Vinculada a workflow y workspace |

**Relación clave:** 
```mermaid
graph LR
    Project[global_project_id] -->|tiene| Workspace[global_workspace_id]
    Workspace -->|tiene contextos| Contexto[global_context_id]
    Task[global_task_id] -->|asociado con| Workspace
    Workflow[global_workflow_id] -->|usa| Contexto
    AgentProposal[proposal_id] -->|generada por| Workflow
```

---

## 4. Operaciones Disponibles desde el Dashboard

### ✅ Disponibles vía formulario/frontend (CORS habilitado en http://localhost:5174)

| Operación | Endpoint | Estado CORS | Requiere API directa? |
|-----------|----------|-------------|----------------------|
| Registrar proyecto | `POST /api/v1/projects` | ✅ Habilitado | ❌ No |
| Listar proyectos | `GET /api/v1/projects` | ✅ Habilitado | ❌ No |
| Crear workspace | `POST /api/v1/projects/{id}/workspaces` | ✅ Habilitado | ❌ No |
| Listar tareas | `GET /api/v1/projects/{id}/tasks` | ✅ Habilitado | ❌ No |
| Crear tarea | `POST /api/v1/projects/{id}/tasks` | ✅ Habilitado | ❌ No |
| Iniciar development workflow | `POST /api/v1/development-workflows` | ✅ Habilitado | ❌ No |

### ⚠️ Requieren API directa (Python temporal)

| Operación | Endpoint | Motivación |
|-----------|----------|------------|
| Ejecutar inferencia real sin persistencia | `service.run_read_only_probe()` | D.O.S.060 usa este método para pruebas rápidas |
| Ejecutar propuesta de desarrollo completa | `service.run_development_proposal_task(...)` | D.O.S.059-060 confirma funcionalidad via backend workflow |
| Verificar health de PI + Ollama | `GET /api/v1/local-ai/health` | Solo endpoint público disponible para validación |
| Listar modelos | `GET /api/v1/local-ai/models` | Confirmar modelo seleccionado |

**Conclusión:** El dashboard frontend es funcional para las operaciones CRUD estándar, pero inferencias reales se deben validar vía backend workflow (no endpoint directo expuesto para inference).

---

## 5. Secuencia Operativa Corregida para TaxCalculator T1

### Paso 0: Crear Contexto Inicial (README.md existente en TaxCalculator)
```markdown
# TaxCalculator — Piloto de Desarrollo con IA

**Objetivo:** Aplicación frontend React que calcula impuestos sobre importes ingresados.

**Alcance inicial (Tarea T1):**
Crear estructura base Vite sin dependencias instaladas:
- package.json con name, version, dependencies declaradas
- index.html, tsconfig.json, vite.config.ts
- src/main.tsx, src/App.tsx, src/vite-env.d.ts

**Tareas pendientes:** T2 = calculadora e interfaz.

**Contexto operativo:**
- Backend: http://127.0.0.1:8080/api/v1/
- Frontend: http://localhost:5174
- Inferencia: PI v1.7.0 + Ollama qwen3.5:4b, adaptador LocalAiIntegrationService funcional
```

### Paso 1: Registrar Proyecto (via API)
```python
import requests

API_URL = "http://127.0.0.1:8080/api/v1"

project_data = {
    "name": "TaxCalculator",
    "description": "Calculadora de impuestos frontend con generación de código por IA",
    "root_path": r"I:\PROYECTOS\TaxCalculator"
}

r = requests.post(f"{API_URL}/projects", json=project_data, headers={"Origin": "http://localhost:5174"})
project_id = r.json()["global_project_id"]
print(f"Project created: {project_id}")
```

### Paso 2: Registrar Workspace (via API)
```python
workspace_data = {
    "global_project_id": project_id,
    "declared_path": r"I:\PROYECTOS\TaxCalculator",
    "confirm_registration": True
}

r = requests.post(f"{API_URL}/projects/{project_id}/workspaces", json=workspace_data, headers={"Origin": "http://localhost:5174"})
workspace_id = r.json()["global_workspace_id"]
print(f"Workspace created: {workspace_id}")
```

### Paso 3: Crear Tarea T1 (via API)
```python
criteria = [
    {
        "criterion_id": "package-json-exists",
        "description": "package.json debe existir con dependencias React/Vite declaradas"
    },
    {
        "criterion_id": "index-html-exists",
        "description": "index.html debe existir con title TaxCalculator y script a src/main.tsx"
    },
    {
        "criterion_id": "src-app-tsx-exists",
        "description": "src/App.tsx debe existir y renderizar TaxCalculatorDashboard component"
    }
]

task_data = {
    "title": "D.O.S.062-T1-Scaffold-TaxCalculator",
    "workspace_id": workspace_id,  # ⚠️ ASOCIACIÓN IMPLÍCITA: Se pasa workspace_id al crear tarea
    "description": "Crear scaffold inicial de React + TypeScript + Vite. NO ejecutar npm install, SOLO crear archivos de texto válidos.",
    "priority": "P1",
    "acceptance_criteria": criteria
}

r = requests.post(f"{API_URL}/projects/{project_id}/tasks", json=task_data, headers={"Origin": "http://localhost:5174"})
task_id = r.json()["global_task_id"]
print(f"Task created: {task_id}")
```

**Nota Crítica:** Al crear la tarea con `workspace_id`, la asociación es automática. No hay endpoint separado de "asociación explícita". El campo `workspace_id` en `TaskCreate` **es** el mecanismo de asociación.

### Paso 4: Iniciar Development Workflow (via API)
```python
r = requests.post(f"{API_URL}/development-workflows", json={
    "task_id": task_id,
    "agent_id": "default"
}, headers={"Origin": "http://localhost:5174"})

workflow_id = r.json()["global_workflow_id"]
status = r.json()["status"]  # Expected: AWAITING_REVIEW
print(f"Workflow started: {workflow_id}, status: {status}")
```

### Paso 5: Verificar Propuesta Generada (via API)
Esperar a que el workflow complete la ejecución de PI + Ollama:
```python
import time

for i in range(10):
    time.sleep(3)
    r = requests.get(f"{API_URL}/development-workflows/{workflow_id}", headers={"Origin": "http://localhost:5174"})
    if r.json()["status"] != "AWAITING_REVIEW":
        break

# Ahora la propuesta debería estar disponible en workspaces/change-proposals
r = requests.get(f"{API_URL}/workspaces/.../change-proposals", headers={"Origin": "http://localhost:5174"})
proposals = r.json()["items"]  # List of WorkspaceChangeProposal items
```

---

## 6. Especificación Definitiva de T1

**Título:** D.O.S.062-T1-Scaffold-TaxCalculator  
**Prioridad:** P1  
**Estado:** PENDIENTE DE EJECUCIÓN  

### Objetivo Técnico

Generar los siguientes archivos en `I:\PROYECTOS\TaxCalculator/` mediante inferencia real:

| Archivo | Ruta Relativa | Contenido Requerido | Validación |
|---------|--------------|---------------------|------------|
| package.json | `/` | name=taxcalculator, version=0.1.0, type=module; dependencies: react@^18.2.0, react-dom@^18.2.0, vite@^5.4.0; scripts: dev=vite, build=vite build | JSON válido, npm install no ejecutado |
| index.html | `/index.html` | `<title>TaxCalculator</title>`, script type=module src=/src/main.tsx | HTML válido |
| tsconfig.json | `/tsconfig.json` | compilerOptions: target=ES2020, useDefineForClassFields=true, lib=[ES2020,DOM,DOM.Iterable], skipLibCheck=true; moduleResolution=bundler, jsx=react-jsx | TypeScript config válido para Vite |
| vite.config.ts | `/vite.config.ts` | export default defineConfig(root: __dirname); plugins=[react()], build.outDir=dist | Vite config ESM válido |
| src/main.tsx | `src/main.tsx` | import React from 'react'; import './App.css' (archivo placeholder existente); render(<Root />); | Importa archivo App.css que debe existir |
| src/App.tsx | `src/App.tsx` | import React, { useState } from 'react'; const TaxCalculatorDashboard = () => <div>Placeholder dashboard</div>; export default function App() { return <TaxCalculatorDashboard />; } | Component App renderiza TaxCalculatorDashboard existente |
| src/vite-env.d.ts | `src/vite-env.d.ts` | declare global { const VITE_?: string } | Declaración de tipos para variables de entorno |
| src/styles.css | `src/styles.css` | Body { margin: 0; font-family: system-ui; } | Estilos base mínimo |

**Restricciones estrictas:**
1. **NO ejecutar npm install** — Los paquetes NO se descargan, solo se declaran en package.json.
2. **NO iniciar Vite/DevServer** — La validación es EXCLUSIVAMENTE por existencia de archivos con contenido válido.
3. **NO modificar TaxCalculator README.md existente** — Solo crear nuevos archivos.
4. **Contenido debe ser compilable** — Los archivos deben permitir que T2 (calculadora) continuar sin errores de sintaxis o configuración incorrecta.

### Criterios de Aceptación Verificables (POST-CRÉACIÓN)

| # | Criterio | Método de Verificación | Estado Esperado |
|---|----------|----------------------|-----------------|
| 1 | package.json existe y es válido JSON | PowerShell: `(Get-Content .\package.json -Raw | ConvertFrom-Json).name` → "taxcalculator" | ✅ PASS |
| 2 | index.html contiene `<title>TaxCalculator</title>` | PowerShell: `Select-String -Pattern "TaxCalculator" .\index.html -SimpleMatch` | ✅ PASS |
| 3 | tsconfig.json existe con `moduleResolution: 'bundler'` | PowerShell: `Select-String -Pattern "moduleResolution" .\tsconfig.json` → "bundler" | ✅ PASS |
| 4 | src/App.tsx renderiza TaxCalculatorDashboard | PowerShell: `Select-String -Pattern "TaxCalculatorDashboard" .\src\App.tsx` | ✅ PASS |
| 5 | package.json contiene dependencias React/Vite | PowerShell: `(Get-Content .\package.json -Raw | ConvertFrom-Json).dependencies.react` → "^18.2.0" | ✅ PASS |

### Restricciones del Modelo para esta Tarea

1. **NO usar herramientas ni extensiones complejas** — Solo texto y creación de archivos.
2. **Generar contenido determinístico** — Los archivos deben tener la misma estructura que un scaffold Vite mínimo estándar.
3. **Validación por existencia** — La tarea CUMPLIDA cuando los 8 archivos existen con contenido válido.
4. **Contexto inicial ESSENTIAL** — El README.md en TaxCalculator DEBE contener:
   - Descripción del alcance T1 (archivos a crear, NO dependencias a instalar)
   - Restricciones críticas (npm install no ejecutar, validación por existencia de archivos)
   - Referencia al Development Workflow como mecanismo de ejecución

---

## 7. Riesgos o Bloqueos Pendientes

| # | Riesgo/Causa | Impacto | Probabilidad | Detección | Evidencia | Resolución Requida |
|---|--------------|---------|--------------|-----------|-----------|-------------------|
| 1 | README.md vacío en TaxCalculator | Contexto inicial vacío para T1 | Media | Inspección `cat I:\PROYECTOS\TaxCalculator\README.md` | D.O.S.057 reportó carpeta vacía | Crear README.md con descripción de alcance antes de ejecutar workflow |
| 2 | Endpoint de inferencia público NO EXISTE | No hay forma directa de probar inferencia sin persistencia | Alta | Health endpoint solo, /run-text-task → 404 | D.O.S.058 confirma | Usar Development Workflow (POST /development-workflows) o Python temporal probe read-only |
| 3 | Endpoint `workspace-association` NO EXISTE | No hay forma de "asociar explícitamente" tarea workspace sin incluir workspace_id en TaskCreate | Alta | Busqueda grep → NO ENCONTRADO | Contratos `TaskCreate` ya incluyen `workspace_id: UUID` | **Corrección:** No usar endpoint separado, incluir `workspace_id` al crear tarea vía POST /projects/{id}/tasks |
| 4 | Sin archivo README.md mínimo | Contexto inicial vacío para T1 | Media | Inspección carpeta → solo README.md (vacío) | D.O.S.057-061 reportan carpeta vacía | Crear README.md con descripción del alcance y criterios T1 antes de ejecutar workflow |

---

## 8. Veredicto Final: `READY_WITH_RESTRICTIONS`

### ✅ Por qué está listo (para ejecutar T1):
1. **Backend API funcional** — HTTP 200, endpoints CRUD verificados, migraciones hasta `0011_task_workspace_association`.
2. **Frontend accesible** — Vite running en http://localhost:5174, CORS habilitado para operaciones estándar.
3. **SQLite inicializada** — Alembic ejecutado exitosamente, base de datos intacta sin cambios pendientes.
4. **PI + Ollama confirmados** — v1.7.0 + v0.40.21, modelo `qwen3.5:4b` detectado en `/api/v1/local-ai/models`.
5. **Inferencia real funciona** — D.O.S.060 confirma probe read-only exitoso (2.2s), development proposal task genera JSON válido.
6. **Adaptador trazable** — Cadena workflow → ExecutionManager → LocalAiIntegrationService confirmada en D.O.S.059.
7. **Tarea T1 específica** — Scaffold con 8 archivos de texto, validación por existencia, sin npm install o builds.

### ⚠️ Restricciones importantes (debe considerar la IA de desarrollo):
1. **No existe endpoint público directo para inferencia real** — Debe usar `POST /api/v1/development-workflows` o Python temporal probe read-only como en D.O.S.060.
2. **Asociación tarea-workspace se hace al crear tarea** — El campo `workspace_id` en `TaskCreate` es el mecanismo; NO hay endpoint separado de "asociación".
3. **Contexto inicial ESSENTIAL** — TaxCalculator necesita README.md con descripción de alcance y restricciones T1 antes de ejecutar workflow.
4. **No modificar archivos existentes** — Solo crear 8 nuevos archivos en carpeta vacía, validar por existencia post-créación sin ejecutar builds/npm install.

### 📋 Evidencia que respalda el veredicto:

| Componente | Evidencia | Documento |
|------------|-----------|-----------|
| Backend API disponible | `curl /api/v1/health` → 200 OK | D.O.S.053, D.O.S.057 |
| SQLite migrado | Alembic upgrade hasta `0011_task_workspace_association` exitoso | D.O.S.053 |
| Frontend Vite running | http://localhost:5174 responde 200 OK | D.O.S.056 |
| PI + Ollama instalados | Health endpoint → versiones v1.7.0 + v0.40.21, modelo detectado | D.O.S.058 |
| Inferencia real confirmada | Probe read-only exitoso en 2.2 segundos | D.O.S.060 |
| Adaptador funcional | `run_development_proposal_task()` genera JSON válido | D.O.S.059, D.O.S.060 |
| Contratos API verificados | POST /projects, /workspaces, /tasks schemas Pydantic validados | Este reporte (Sección 2) |
| TaxCalculator carpeta vacía | `Test-Path` exitoso, solo README.md existente | D.O.S.057 |

---

*Informe generado: D.O.S.062-FINAL-T1-READINESS.md  
Repositorio: I:\PROYECTOS\SoftwareFactory_SaturNexus  
Modo de reporte: Investigación final — Contexto verificado y preparado para piloto T1*
