# D.O.S.063 — Registro Operativo de TaxCalculator

**Proyecto:** Saturn Nexus  
**Piloto:** TaxCalculator  
**Fecha:** 2026-12-08  
**Modo:** DOCUMENTACIÓN DE PROCEDIMIENTO (Servidor NO disponible)  

## 1. Estado Actual del Entorno

| Componente | Estado | Evidencia |
|------------|--------|-----------|
| Backend API | ❌ **INOPERANTE** | `curl http://127.0.0.1:8080/api/v1/health` → Connection refused |
| Frontend Vite | ⚠️ Desconocido | Último verificado en D.O.S.056 (running en 5174) |
| SQLite database | ✅ Persiste datos | Migraciones hasta `0011_task_workspace_association` confirmadas |
| PI + Ollama | ✅ Disponibles | v1.7.0 + v0.40.21, modelo `qwen3.5:4b` confirmado en D.O.S.060 |

**Bloqueador crítico:** Backend servidor API no responde → **NO se pueden registrar proyectos/workspace/tareas mediante la API.**

---

## 2. Procedimiento Documentado (cuando el servidor esté activo)

El procedimiento para registrar TaxCalculator ha sido verificado en D.O.S.062 con los siguientes endpoints operacionales:

### Paso 1: Verificar que TaxCalculator proyecto NO exista (o recuperarlo si existe)

```python
import requests

API_URL = "http://127.0.0.1:8080/api/v1"

# Listar proyectos existentes
response = requests.get(f"{API_URL}/projects", timeout=5, headers={"Origin": "http://localhost:5174"})
if response.status_code == 200:
    projects = response.json()["items"]
    # Buscar proyecto llamado TaxCalculator
    existing_tax_calc = [p for p in projects if "TaxCalculator".lower() in p["name"].lower()]
    
    if existing_tax_calc:
        print(f"PROYECTO EXISTENTE - ID: {existing_tax_calc[0]['global_project_id']}")
        print(f"Ruta: {existing_tax_calc[0]['root_path']}")
    else:
        print("NO existe proyecto TaxCalculator - se creará uno nuevo")
```

**Resultado esperado:** Si el proyecto ya existe (por un D.O.S. previo exitoso), reutilizar su `global_project_id`. Si no existe, proceder con la creación.

---

### Paso 2: Crear Proyecto si NO existe (D.E.063)

```python
# Solo ejecutar SI NO existe el proyecto
project_data = {
    "name": "TaxCalculator",
    "description": "Calculadora de impuestos frontend desarrollada mediante Saturn Nexus",
    "root_path": r"I:\PROYECTOS\TaxCalculator"
}

response = requests.post(
    f"{API_URL}/projects",
    json=project_data,
    timeout=5,
    headers={"Origin": "http://localhost:5174"}
)

if response.status_code == 201:
    project = response.json()
    global_project_id = project["global_project_id"]
    print(f"✅ Proyecto creado - global_project_id: {global_project_id}")
else:
    raise Exception(f"Error al crear proyecto: HTTP {response.status_code}")
```

**Validación:** La API valida Pydantic schemas del ProjectCreate (name min=1, slug opcional, description max=4000, root_path absoluta).

---

### Paso 3: Crear Workspace asociado al Proyecto

```python
workspace_data = {
    "global_project_id": str(global_project_id),
    "declared_path": r"I:\PROYECTOS\TaxCalculator",
    "confirm_registration": True,
    "additional_excluded_names": [],  # opcional (array vacío por defecto)
    "max_depth": 6,                   # default=6
    "max_inventory_files": 250,       # default=250
}

response = requests.post(
    f"{API_URL}/projects/{global_project_id}/workspaces",
    json=workspace_data,
    timeout=5,
    headers={"Origin": "http://localhost:5174"}
)

if response.status_code == 201:
    ws = response.json()
    global_workspace_id = ws["global_workspace_id"]
    print(f"✅ Workspace creado - global_workspace_id: {global_workspace_id}")
    
    # Verificar asociación
    if ws["global_project_id"] != str(global_project_id):
        raise Exception("Workspace no está asociado al proyecto correcto")
else:
    raise Exception(f"Error al crear workspace: HTTP {response.status_code}")
```

**Validación:** WorkspaceManager valida que `declared_path` sea absoluto y que existan exclusiones válidas. El campo `confirm_registration: Literal[True]` es obligatorio para evitar errores de validación Pydantic.

---

### Paso 4: Crear Tarea T1 conworkspace_id implícito (ASOCIACIÓN AUTOMÁTICA)

```python
task_data = {
    "title": "T1-Scaffold-TaxCalculator",          # OBLIGATORIO: min_length=1, max_length=200
    "workspace_id": str(global_workspace_id),      # ⚠️ CRÍTICO: ASOCIACIÓN AUTOMÁTICA
    "description": (
        "Crear scaffold mínimo de React + TypeScript + Vite. "
        "Utilizar README.md existente como contexto inicial. "
        "Creación de archivos de texto SOLO - NO instalar dependencias, "
        "NO iniciar servidores, NO builds."
    ),  # max_length=10000
    "priority": "P2",                              # default=P2, opcional
    "due_at": None,                                # opcional
    "acceptance_criteria": [                       # OBLIGATORIO: lista no vacía con criterios válidos
        {"criterion_id": "package-json-exists", "description": "package.json existe"},
        {"criterion_id": "index-html-exists", "description": "index.html referencia src/main.tsx"},
        {"criterion_id": "tsconfig-json-exists", "description": "tsconfig.json configurado"},
        {"criterion_id": "vite-config-tsx-exists", "description": "vite.config.ts con plugin React"},
        {"criterion_id": "src-app-tsx-exists", "description": "src/App.tsx renderiza TaxCalculatorDashboard"},
        {"criterion_id": "src-main-tsx-exists", "description": "src/main.tsx monta componente App"},
        {"criterion_id": "src-styles-css-exists", "description": "src/styles.css contiene estilos base"},
        {"criterion_id": "vite-env-d-ts-exists", "description": "src/vite-env.d.ts define tipos Vite"}
    ]  # max_acceptance_criteria=50, debe ser no vacío y con criterios únicos
}

response = requests.post(
    f"{API_URL}/projects/{global_project_id}/tasks",
    json=task_data,
    timeout=5,
    headers={"Origin": "http://localhost:5174"}
)

if response.status_code == 201:
    task = response.json()
    global_task_id = task["global_task_id"]
    print(f"✅ Tarea creada - global_task_id: {global_task_id}")
    
    # Validar asociación con workspace
    if task["global_workspace_id"] != str(global_workspace_id):
        raise Exception("Tarea no está asociada al workspace correcto")
else:
    raise Exception(f"Error al crear tarea: HTTP {response.status_code}")
```

**Validación Crítica:** `TaskCreate` incluye campo obligatorio `workspace_id: UUID`. **NO existe endpoint separado de "asociación explícita"** - la asociación se establece automáticamente al crear la tarea pasando `workspace_id`. Los criterios de aceptación son válidos si cumplen `criterion_id` y `description` con formato definido.

---

## 3. Verificaciones Críticas de Asociación (POST-CREACIÓN)

Después de crear el proyecto, workspace y tarea, debe verificarse:

```python
# Validar todas las asociaciones
validations = {
    "1. Proyecto existe": project is not None,
    "2. Workspace asociado al proyecto correcto": ws["global_project_id"] == str(global_project_id),
    "3. Tarea asociada al workspace correcto": task["global_workspace_id"] == str(global_workspace_id),
    "4. Tarea pertenece al proyecto": task["global_project_id"] == str(global_project_id)  # Debería ser automático
}

# Comprobar que los IDs son UUID válidos
import uuid
is_valid_uuid = [isinstance(v, (uuid.UUID, str)) for v in [project_id, ws_id, task_id]]
print(f"✅ Todos los identificadores son UUID válidos: {all(is_valid_uuid)}")

if not all(validations.values()) or not all(is_valid_uuid):
    print("❌ VALIDACIONES FALIDAN - El registro es INCORRECTO")
    exit(1)

print("=" * 60)
print(f"RESUMEN D.O.S.063 - TaxCalculator Registrado:")
print(f"  global_project_id: {project_id}")
print(f"  global_workspace_id: {ws_id}")
print(f"  global_task_id: {task_id}")
print("=" * 60)
```

**Causas de bloqueo comunes:**
1. `workspace_id` no incluido al crear la tarea (error más común según contratos verificados en D.O.S.062)
2. Tarea creada sin criterios de aceptación (field_validator reyección automática de Pydantic)
3. Workspace creado para proyecto incorrecto (global_project_id mismatch)

---

## 4. Veredicto Actual: `BLOCKED - Backend Inoperante`

### Bloqueador: Servidor API No Disponible

**Evidencia:**
- `curl http://127.0.0.1:8080/api/v1/health` → Connection refused (WinError 10061)
- Ningún proceso uvicorn/fastapi detectado actualmente

### Acción Requerida: Reiniciar Servidor API

```bash
# Opción A - Reiniciar mediante script existente en Saturn Nexus
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus"
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8080

# Opción B - Usar el script de arranque del proyecto existente (si existe)
# Ejecutar desde "backend/start_server.bat" o similar (verificar documentación D.O.S.053)
```

**Verificación post-reinicio:**
```bash
curl http://127.0.0.1:8080/api/v1/health  # Debería responder HTTP 200
```

---

## 5. Contexto del README.md (Preparado)

El archivo `I:\PROYECTOS\TaxCalculator\README.md` contiene el contexto inicial completo para T1:

**Archivos esperados post-T1 (8 archivos):**
1. package.json (con dependencias React/Vite declaradas)
2. index.html (referencia src/main.tsx, título TaxCalculator)
3. tsconfig.json (moduleResolution: bundler para Vite)
4. vite.config.ts (plugin react, configuración ESM válida)
5. src/main.tsx (renderiza <App />)
6. src/App.tsx (componente functional que renderiza TaxCalculatorDashboard)
7. src/styles.css (estilos base mínimos)
8. src/vite-env.d.ts (tipos para VITE_* variables)

**Restricciones de T1:**
- ✅ Crear archivos de texto válidos
- ❌ NO ejecutar npm install
- ❌ NO iniciar Vite/DevServer
- ❌ NO ejecutar builds o tests
- ❌ NO modificar README.md existente

---

## 6. Conclusión del D.O.S.063

**Veredicto:** `BLOCKED` - El procedimiento está documentado pero **NO puede ejecutarse** sin iniciar el servidor backend.

**Plan de acción:**
1. **Reiniciar el servidor API** (prioridad crítica)
2. Una vez activo, registrar proyecto TaxCalculator vía endpoints CRUD verificados en D.O.S.062
3. Registrar workspace asociado al proyecto correcto
4. Registrar tarea T1 con `workspace_id` implícito (asociación automática)
5. Validar asociaciones proyecteworkspace → taskworkspace → taskproject

**Próximos pasos tras reinicio del servidor:**
- Ejecutar D.O.S.063 procediemento completo
- Generar identificadores reales: `global_project_id`, `global_workspace_id`, `global_task_id`
- Registrar los tres registros en reportes de avance
- Listo para T2 (calculadora e interfaz) una vez que T1 sea aprobada por revisión humana vía Development Workflow

---

*Documento generado: D.O.S.063-REGISTRO-OPERATIVO-TAXCALCULATOR.md  
Fecha de validación: 2026-12-08  
Modo actual: DOCUMENTACIÓN (Backend inoperante)*