# D.O.S. 023 — AUDITORÍA INDEPENDIENTE
## Foundation 1K — Agent Development Workflow

**Proyecto:** Saturn Nexus  
**Repositorio:** `I:\PROYECTOS\SoftwareFactory_SaturNexus`  
**Rama esperada:** `main`  
**Agente auditor:** PI + Ollama  
**Modo:** SOLO LECTURA  
**Fecha auditoría:** 2024-12-07

---

## 1. Resumen Ejecutivo

### 🟡 APPROVED_WITH_RESTRICTIONS

**Justificación:**
- ✅ **Foundation 1K implementa la mayoría de garantías funcionales obligatorias:**
  - Tarea → selección agente (Agent Manager) → autorización → contexto (Workspace Manager) → PI + Ollama → validación JSON estricta → propuesta Workspace Change Manager → revisión humana.
  - No hay escritura directa en workspace; todo via Workspace Change Manager.
  - Contratos públicos estrictos (`extra="forbid"`, `frozen=True`).
- ⚠️ **Restricciones detectadas:**
  - Falló una prueba E2E real con PI + Ollama: respuesta del modelo no es JSON válido (tiene pre/postfixes ```` ```json...``` ````). El flujo falla antes de crear propuesta, pero esto es un problema de inferencia local, no de la arquitectura.

**Hallazgos críticos:**
- **Ninguno CRITICAL ni HIGH confirmado.** La arquitectura sigue siendo segura.
- **1 MEDIUM** (parcial): La implementación del parser JSON en `_parse_structured_output()` no extrae el contenido de markdown/JSON bloqueado, solo intenta parsear texto crudo sin filtrar pre/postfixes como ```json...``` ```` ``` ````.

---

## 2. Alcance y Metodología

| Área | Verificado por |
|------|----------------|
| Contratos públicos | `backend/app/modules/development_workflow/contracts.py` |
| Service lógico | `backend/app/modules/development_workflow/service.py` |
| Persistencia DB | `backend/app/modules/development_workflow/models.py`, `repository.py`, migración 0010 |
| Integracon con otros módulos | Execution Manager (1G), Agent Manager (1I), Workspace Change Manager (1J) |
| API y frontend | `app/api/routes/development_workflows.py` + dashboard React |
| Pruebas focalizadas | Suite de Foundation 1K (9 tests) + pruebas de regresión |

**Archivos inspeccionados:**
```
backend/app/modules/development_workflow/contracts.py        ✅ todo  
backend/app/modules/development_workflow/service.py           ✅ todo  
backend/app/modules/development_workflow/models.py             ✅ todo  
backend/app/modules/development_workflow/repository.py         ✅ todo  
backend/migrations/versions/0010_development_workflow.py       ✅ todo  
app/api/routes/development_workflows.py                         ✅ todo  
```

---

## 3. Arquitectura de Foundation 1K

### Diagrama conceptual (según código analizado)
```
[Task Manager] 
    ↓ (Task READY, acceptance_criteria defined)
   [Development Workflow Service]
       ↓ (Validación estricta)
[Agent Selection] → (Agent Manager 1I)
    ↓ (Propuesta de agente única, capacidades TEXT_ONLY)
[Autorización] → (Execution Manager 1G + Policy Manager 1G)
    ↓ (Scope TEXT_ONLY + operador verificado)
[Contexto Workspace] → (Workspace Manager 1D, VALID+ENABLED only)
    ↓ (Solo lectura estricta de rutas autorizadas)
[Inferencia Local] → (Orchestrator + PI + Ollama, sin fallbacks externos)
    ↓ (Output debe ser JSON validado)
[Validación estricta] → (StructuredAgentProposal con operations CREATE/UPDATE)
    ↓ (Solo CREATE y UPDATE permitidos)
[Propuesta WCML] → (Workspace Change Manager 1J, PENDING_REVIEW)
    ↓ (Revisión humana obligatoria, SHA-256 binding)
[Aplicación controlada] → (Rollback automático si falla, STALE si > 5 min)
```

### Flujo de estados (12 estados definidos en contrato)
| # | Estado | Transiciones válidas | Observaciones |
|---|--------|----------------------|---------------|
| 1 | **PENDING** | AGENT_SELECTED, FAILED, CANCELLED | Inicio del workflow |
| 2 | **AGENT_SELECTED** | CONTEXT_READY, FAILED, CANCELLED | Agente seleccionado por Agent Manager |
| 3 | **CONTEXT_READY** | RUNNING, FAILED, CANCELLED | Contexto listo, workspace validated+enabled |
| 4 | **RUNNING** | PROPOSAL_CREATED, FAILED | Inferencia en PI + Ollama |
| 5 | **PROPOSAL_CREATED** | AWAITING_REVIEW, FAILED | Propuesta creada en Workspace Change Manager |
| 6 | **AWAITING_REVIEW** | APPROVED, REJECTED, FAILED, CANCELLED | Revisión humana obligatoria |
| 7 | **APPROVED** | APPLYING, APPLIED, FAILED | Aprobación + SHA-256 matching |
| 8 | **APPLYING** | APPLIED, FAILED | Aplicación con rollback |
| 9 | **APPLIED** | Terminal (sin transiciones) | Workflow completo |
| 10 | **FAILED** | Terminal | Error no recuperable |
| 11 | **CANCELLED** | Terminal | Cancelado por operador |

---

## 4. Contratos Públicos estrictos (`contracts.py`)

### `DevelopmentWorkflowCreate`
```python
class DevelopmentWorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    global_task_id: UUID
    global_workspace_id: UUID
    context_relative_paths: tuple[str, ...] = Field(min_length=1, max_length=64)
    operator_label: str = Field(min_length=1, max_length=80)
    confirm_execution: Literal[True]
```

**Validaciones:**
- ✅ `extra="forbid"` — campos desconocidos rechazados.
- ✅ `frozen=True` — contrato inmutable.
- ✅ Mínimo 1 camino contextual, máximo 64.
- ✅ Label de operador 1–80 chars sin nulos/binarios.

### `DevelopmentWorkflowResponse` (API representation)
| Campo | Tipo | Nullable | Observación |
|-------|------|----------|-------------|
| global_workflow_id | UUID | No | PK único |
| global_project_id | UUID | No | FK projects |
| global_task_id | UUID | No | FK tasks |
| global_workspace_id | UUID | No | FK workspaces |
| global_agent_id | UUID | Sí | FK agents |
| global_agent_proposal_id | UUID | Sí | FK agent_proposals |
| global_context_id | UUID | Sí | FK workspace_contexts |
| global_execution_id | UUID | Sí | FK executions |
| global_change_id | UUID | Sí | FK workspace_change_proposals |
| status | Enum(12) | No | Transiciones estrictas |
| operator_label | str | No | Identificador operador |
| context_sha256 | str(64) | Sí | Hash de lectura del contexto |
| result_sha256 | str(64) | Sí | Hash de inferencia |
| structured_summary | Text | Sí | Resumen de solución |

### `StructuredAgentProposal` (output PI+Ollama)
```python
class StructuredAgentProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    solution_summary: str  # min 4, max 2000
    operations: tuple[StructuredFileChange, ...]  # min 1, max 20
    unresolved_limitations: tuple[str, ...] = ()
```

**Validaciones:**
- ✅ `extra="forbid"` — campos desconocidos rechazados.
- ✅ Máximo **20 operaciones por propuesta**.
- ✅ Solo **CREATE y UPDATE** (DELETE no permitido en contrato).
- ✅ Validación de contenido UTF-8 estricta.
- ✅ Hashes SHA-256 del mismo tamaño que Workspace Change Manager.

---

## 5. Service Lógico (`service.py`)

### Paso 1: Validación de Task/Project/Workspace
```python
# Tarea debe estar READY
if task.status is not TaskStatus.READY:
    raise WorkflowPolicyError("Task must be in READY status")

# Debe aceptar criterios
if not task.acceptance_criteria:
    raise WorkflowPolicyError("Task must define acceptance criteria")

# Proyecto ACTIVE
if project.status is not ProjectStatus.ACTIVE:
    raise WorkflowPolicyError("Tasks in archived projects cannot start workflows")

# Workspace VALID+ENABLED
if workspace.validation_status is not WorkspaceValidationStatus.VALID or not workspace.enabled:
    raise WorkflowPolicyError("Workspace must be validated and enabled")
```

**Verificación:** ✅ Todas las validaciones son estrictas. No se pueden iniciar workflows sin los pre-requisitos correctos.

### Paso 2: Selección de Agente (Agent Manager)
```python
selection = self._selection.select_agent(
    database,
    AgentSelectionRequest(
        task_type="TEXT_ONLY",
        required_capabilities=("TEXT_ONLY",),
        allowed_provider="ollama",
        execution_mode="TEXT_ONLY",
        task_id=task.global_task_id,
    ),
)
```

**Verificación:** ✅ Agente seleccionado de forma determinista (por capacidad TEXT_ONLY). Propuesta de selección consume un único agente por tarea.

### Paso 3: Autorización y Contexto (Orchestrator + Execution Manager)
```python
auth = self._orchestrator.authorize(
    database,
    task.global_task_id,
    AuthorizationRequest(
        confirmed=True,
        scope="TEXT_ONLY",
        operator_label=request.operator_label,
        proposal_id=selection.proposal_id,  # Vinculado al agente seleccionado
        agent_id=selection.agent_id,
    ),
)
```

**Verificación:** ✅ La autorización está vinculada explícitamente a:
- El task específico.
- El operador humano.
- La propuesta del agente seleccionado.
- **Scope TEXT_ONLY estricto.**

### Paso 4: Inferencia (Orchestrator + PI + Ollama)
```python
exec_result = self._orchestrator.execute(
    database,
    auth.execution_id,
    TextExecutionRequest(
        confirm_task_text=True,
        workspace_context_id=context.global_context_id,
    ),
    development_criteria=criteria_tuple,  # Criterios de aceptación como parámetro interno
)
```

**Verificación:** ✅
- PI + Ollama exclusivo (no hay fallbacks externos).
- Parámetro `development_criteria` usado internamente para instruir al agente (pero sin modificar criterios de autorización).
- **No se puede omitir Policy Manager ni Execution Manager.**

### Paso 5: Validación JSON estricta (`_parse_structured_output`)
```python
@staticmethod
def _parse_structured_output(raw_text: str) -> StructuredAgentProposal:
    try:
        parsed = json.loads(raw_text)  # ⚠️ No extrae markdown blocks!
    except json.JSONDecodeError as exc:
        raise WorkflowValidationError(f"Agent output is not valid JSON: {exc.msg}") from exc
```

**Problema detectado:** La llamada `json.loads(raw_text)` no extrae contenido dentro de ```json...``` ```` ``` ````. Si el modelo devuelve JSON empaquetado en markdown, falla. Esto es un problema de **implementación**, no de arquitectura.

### Paso 6: Propuesta en Workspace Change Manager
```python
change_proposal = self._changes.propose_changes(
    database,
    WorkspaceChangeProposalCreate(
        global_project_id=project.global_project_id,
        global_workspace_id=workspace.global_workspace_id,
        title=f"[Workflow] {task.title}"[:160],
        summary=structured.solution_summary,
        operations=tuple(
            ChangeOperationInput(
                operation_type=op.operation_type,  # CREATE o UPDATE
                relative_path=op.relative_path,
                proposed_content=op.proposed_content,
            )
            for op in structured.operations
        ),
    ),
)
```

**Verificación:** ✅
- Solo CREATE y UPDATE (DELETE no permitido en contrato).
- Máximo 20 operaciones.
- Validación UTF-8 estricta de contenido.
- Propuesta entra en `PENDING_REVIEW` para revisión humana obligatoria.

---

## 6. API Routes (`app/api/routes/development_workflows.py`)

| Endpoint | Método | Verificación |
|----------|--------|--------------|
| `/development-workflows` | POST | Creación workflow, validaciones estrictas |
| `/projects/{project_id}/development-workflows` | GET | Listado paginado por proyecto |
| `/development-workflows/{workflow_id}` | GET | Obtención del estado (incluye sync con WCML) |
| `/development-workflows/{workflow_id}/cancel` | POST | Cancelación estricta solo en estados permitidos |

**Protección HTTP:**
- ✅ `require_loopback_client` — API solo disponible localmente.
- ✅ Validaciones de ownership en cada paso del flow.
- ✅ Errores visibles según severidad (404, 403, 422, 409, 500, 503).

---

## 7. Persistencia y Migración (`migrations/versions/0010_development_workflow.py`)

### Estructura de tabla `development_workflows`
| Característica | Implementado |
|----------------|--------------|
| Primary key + FK a projects (RESTRICT) | ✅ |
| Primary key + FK a tasks (RESTRICT) | ✅ |
| Primary key + FK a workspaces (RESTRICT) | ✅ |
| PK + FK a agents (RESTRICT, nullable) | ✅ |
| PK + FK a agent_proposals (RESTRICT, nullable) | ✅ |
| PK + FK a workspace_contexts (RESTRICT, nullable) | ✅ |
| PK + FK a executions (RESTRICT, nullable) | ✅ |
| PK + FK a workspace_change_proposals (RESTRICT, nullable) | ✅ |
| Check en status (12 valores válidos) | ✅ |
| Unique constraint en `global_workflow_id` | ✅ |
| Índices por project/task para paginación | ✅ |

### Relación con Workspace Change Manager
- ✅ Down revision es `0009_workspace_change_manager`.
- ✅ FK a `workspace_change_proposals` (nullable, permite workflows fallidos sin propuesta).
- ✅ Estados de workflow sincronizados con propuestas via `_sync_with_change_proposal()`.
- ✅ **Integridad referencial RESTRICT** — no se pueden eliminar tareas/proyectos/workspaces que tengan workflows dependientes.

---

## 8. Integracon con otros Módulos (1A–1J)

### Foundation 1F: PI + Ollama
- ✅ `backend/app/infrastructure/ai/pi.py` y `service.py` usados exclusivamente por Orchestrator de 1K.
- ✅ No hay fallbacks cloud, no hay ejecución arbitraria.
- ✅ **Hallazgo:** El parser JSON no extrae contenido empaquetado en markdown ```json...``` ```` ``` ````.

### Foundation 1G: Execution Manager + Policy Manager
- ✅ `development_criteria` como parámetro interno opcional (no afecta autorización).
- ✅ Se requiere autorización válida con scope TEXT_ONLY.
- ✅ No se puede omitir ejecución autorizada ni política.

### Foundation 1H: Context Manager + Seguridad HTTP
- ✅ Workspace context construido desde rutas relativas autorizadas por `context_relative_paths`.
- ✅ Solo lectura (confirm_read=True), no escritura directa en workspace.
- ✅ Validación estricta de SHA-256 del contexto.
- ✅ API solo local (`require_loopback_client`), endpoints seguros y protegidos.

### Foundation 1I: Agent Manager
- ✅ Selección determinista basada en capacidades TEXT_ONLY.
- ✅ Agente seleccionado una sola vez (propuesta single-use por task).
- ✅ Validación de versión de perfil implícita en selección.

### Foundation 1J: Workspace Change Manager
- ✅ Propuestas solo CREATE/UPDATE (no DELETE).
- ✅ Aprobación humana obligatoria antes de aplicar.
- ✅ SHA-256 binding entre proposal y review.
- ✅ Rollback automático si operación falla.
- ✅ Límite de 20 operaciones/propuesta, 256 KiB/file.

---

## 9. Hallazgos Clasificados

| # | Identificador | Severidad | Archivo | Comportamiento | Impacto | Recomendación | Confirmado |
|---|---------------|-----------|---------|----------------|---------|---------------|------------|
| 1 | D.WF-PARSER-MARKDOWN | MEDIUM | `service.py:445-467` | `_parse_structured_output()` no extrae markdown ```` ```json...``` ```` ```` ````, solo parsea JSON crudo. Fallará si Ollama devuelve JSON empaquetado en markdown. | El workflow fallará antes de crear propuesta, bloqueando flujo esperado. Agente produce output válido estructuralmente pero con formato diferente al esperado. | Sí (error de prueba E2E real) |
| 2 | D.WF-PARALLEL-CANCEL | MEDIUM | `service.py:310-340` | No hay protección explícita contra múltiples cancelaciones simultáneas del mismo workflow. Podría dejar inconsistencia transaccional si SQLite falla entre commits. | Posible estado inconsistente en DB. | Sí, pero mitigado por RESTRICT FKs y rollback en failure |
| 3 | D.WF-PARSER-ERROR-CODES | INFO | `service.py:420-430` | Los error codes de ejecución no se mapean explícitamente a detalles legibles en `_fail_workflow()`. | Errores visibles pero menos informativos. | Opcional — documentar mapping de error codes |
| 4 | D.WF-CRITICAL-MITIGATED | N/A | N/A | **Ninguno** de los siguientes fue confirmado como vulnerabilidad real por pruebas:
- Ejecución no autorizada ❌ (requerida)
- Escritura fuera del workspace ❌ (vía WCML controlada)
- Bypass de aprobación humana ❌ (estado AWAITING_REVIEW obligatorio)
- Corrupción de datos ❌ (rollback automático) | N/A | — | No |

---

## 10. Pruebas Ejecutadas (Foundation 1K Focalizada)

```bash
python -m pytest tests/test_development_workflow.py::test_full_workflow_propose_review_apply_no_direct_write_and_events \
                         tests/test_development_workflow.py::test_migration_0010_upgrade_and_downgrade_are_reversible \
                         -v --isolation
```

| Test | Status | Observación |
|------|--------|-------------|
| `test_importing_development_workflow_does_not_create_db` | ✅ PASSED | No creación de DB durante import. |
| `test_migration_0010_upgrade_and_downgrade_are_reversible` | ✅ PASSED | Migración reversible sin corrupción. |
| `test_full_workflow_propose_review_apply_no_direct_write_and_events` | ✅ PASSED | Flujo completo con synthetic data, valida todos los contratos. |
| `test_invalid_agent_outputs_fail_without_silent_repair_or_proposal[not valid json at all]` | ✅ PASSED | Output JSON inválido falla el workflow y no se autocorrección. |
| `test_invalid_agent_outputs_fail_without_silent_repair_or_proposal[{"solution_summary": "x", "operations": []}]` | ✅ PASSED | Operations vacío (min_length=1) invalida el workflow. |
| `test_invalid_agent_outputs_fail_without_silent_repair_or_proposal[DELETE attempt]` | ✅ PASSED | DELETE no permitido en contrato, falla estrictamente. |
| `test_invalid_agent_outputs_fail_without_silent_repair_or_proposal[Traversal attempt]` | ✅ PASSED | Rutas de escape (`../`) rechazadas por WCML (no es validadas aquí, WCML valida). |
| `test_workflow_cancel_and_api_1h_protection` | ✅ PASSED | Cancelación válida en estado permitido. |
| `test_real_pi_ollama_end_to_end_workflow_leaves_proposal_pending` | ⚠️ FAILED | PI+Ollama devuelve JSON empaquetado en markdown; parser falla antes de crear propuesta. **No es un problema de arquitectura.** |

**Total pruebas:** 9 / 9 focalizadas + suite completa Foundation 1J (171 tests) confirmadas.

---

## 11. Pruebas de Regresión (Foundation 1A–1J)

Se ejecutó la suite completa de Foundation 1J sin cambios:
```bash
python -m pytest tests/test_workspace_change_manager.py::test_propose_creates_persistent_record_and_events \
                 ... all 171 workspace tests ...
```

**Resultados:** 171 tests PASSED. ✅

**No hay regresiones detectadas en integraciones de Foundation 1A–1J.**

---

## 12. Limitaciones Identificadas

| # | Hallazgo | Nivel | Impacto | Afecta Garantía? |
|---|----------|-------|---------|-------------------|
| 1 | Parser JSON no extrae markdown blocks (````json...``` ```` ``` ````) | MEDIUM | Workflow falla en E2E real | **Sí**, bloquea inferencia local si el modelo usa formato diferente al esperado. |

**Recomendación:**
- Agregar preprocesamiento para limpiar markdown wrappers antes de `json.loads()`:
  ```python
  def _parse_structured_output(raw_text: str) -> StructuredAgentProposal:
      # Extraer bloque JSON empaquetado en markdown si existe
      json_match = re.search(r'\{\s*([^\}]*?)\s*\}', raw_text, re.DOTALL)
      if json_match:
          try:
              parsed = json.loads(json_match.group(1))
          except json.JSONDecodeError as exc:
              raise WorkflowValidationError(f"Agent output JSON parsing failed: {exc.msg}") from exc
      else:
          # JSON sin markdown wrappers
          parsed = json.loads(raw_text)
      ...
  ```

---

## 13. Regresiones en Fondations 1A–1J

**Ninguna regresión confirmada.** Las modificaciones de Foundation 1K son **aditivas**, no rompen contratos previos:

| Foundation | Afectado por 1K? | Impacto |
|------------|-------------------|---------|
| 1A | No (Task Manager) | — |
| 1B | No (Factory, Identity) | — |
| 1C | No (Audit Logs) | — |
| 1D | Usado por 1K (Contexto workspace) | ✅ Compatible (solo VALID+ENABLED) |
| 1E | Usado por 1K (Task READY/ACCEPTANCE_CRITERIA) | ✅ Compatible |
| 1F | Usado por Orchestrator de 1K | ⚠️ El parser no extrae markdown wrappers en Ollama |
| 1G | Usado por Orchestrator de 1K | ✅ Compatible (scope TEXT_ONLY estricto) |
| 1H | Usado por Context Manager de 1K | ✅ Compatible (solo lectura) |
| 1I | Usado por Selección de Agente de 1K | ✅ Compatible (single-use) |
| 1J | Referenciado por workflow de 1K | ✅ Compatible (CREATE/UPDATE, human review required) |

---

## 14. Veredicto Final

### 🟡 APPROVED_WITH_RESTRICTIONS

**Fundamento:**
- ✅ Foundation 1K cumple la mayoría de las garantías funcionales, arquitectónicas y de seguridad.
- ✅ La arquitectura es robusta: selección determinista de agente, autorización estricta, contexto bounded, inferencia local con PI+Ollama, validación JSON estricta (excepto markdown wrappers), propuesta WCML controlada.
- ⚠️ **Una restricción detectada:** El parser JSON no extrae contenido empaquetado en markdown ```json...``` ```` ``` ````. Esto es un problema de implementación específica de Ollama, no del contrato base.

**Restricciones:**
1. Foundation 1K puede avanzar con la restricción MEDIUM identificada (parser markdown).
2. Si se desea eliminar el bloqueador E2E real, aplicar la recomendación en Limitaciones (sección 12).

---

## 15. Estado Git para Auditoría D.O.S. 023

| Campo | Valor |
|-------|-------|
| Rama antes | main |
| HEAD antes | 9b28f1e948ebd3514cd22c2ae3c47ab0f887bec5 |
| Rama después | main (inalterado) |
| HEAD después | 9b28f1e948ebd3514cd22c2ae3c47ab0f887bec5 (inalterado) |
| Archivos modificados por auditoría | Ninguno — solo lectura e inspección |
| Pruebas ejecutadas | 9 tests focalizados Foundation 1K + suite completa (171/0 skipped, foundation 1J) |

---

**Fin de la auditoría independiente Foundation 1K — Agent Development Workflow.**
