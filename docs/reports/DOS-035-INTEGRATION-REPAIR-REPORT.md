# D.O.S. 035 — Informe de Reparación de Integración Workflow

## 1. Defectos corregidos

### Defecto A — asociación explícita tarea-workspace

`TaskCreate` ahora exige `workspace_id: UUID`. `TaskManager.create_task()` valida,
en este orden, el proyecto activo, la existencia del workspace, su pertenencia
al proyecto y que esté validado y habilitado. La asociación se persiste como
`tasks.global_workspace_id` y se devuelve como `TaskResponse.global_workspace_id`.

No existe selección implícita de workspace.

### Defecto B — contexto inicial

No se modificó Workspace Context Manager. No se permiten contextos vacíos ni se
crean archivos ficticios. El piloto debe preparar manualmente un `README.md`
real dentro del workspace y solicitarlo mediante `context_relative_paths`.

### Defecto C — identificadores del workflow

La inspección confirmó que la implementación ya utilizaba los identificadores
reales existentes:

- `DevelopmentWorkflowRecord.global_agent_proposal_id` referencia
  `agent_proposals.global_proposal_id`.
- `DevelopmentWorkflowRecord.global_change_id` referencia
  `workspace_change_proposals.global_change_id`.
- `WorkspaceChangeManager.propose_changes()` devuelve
  `WorkspaceChangeProposalResponse.global_change_id`; no existe
  `change.proposal_id` en ese retorno.

No fue necesario modificar producción para Defecto C. Se añadieron pruebas que
verifican persistencia, recuperación por servicio, recuperación por
`GET /api/v1/development-workflows/{workflow_id}`, rechazo de un SHA de revisión
incorrecto y aprobación/aplicación válidas.

## 2. Archivos modificados

### Producción

- `backend/app/modules/task_manager/contracts.py` — `TaskCreate.workspace_id` y
  `TaskResponse.global_workspace_id`.
- `backend/app/modules/task_manager/models.py` — columna y FK
  `tasks.global_workspace_id`.
- `backend/app/modules/task_manager/service.py` — validación explícita y
  persistencia de la asociación.
- `backend/migrations/versions/0011_task_workspace_association.py` — migración
  necesaria para añadir la columna y FK.

### Pruebas

- `backend/tests/test_task_workspace_association.py` — pruebas focalizadas de
  contrato, asociación, pertenencia, workspace inexistente, estado y
  persistencia.
- `backend/tests/test_task_manager.py` — adaptación de fixtures temporales a la
  nueva asociación y comprobación de la migración 0011.
- `backend/tests/test_development_workflow.py` — tareas con workspace real
  temporal y comprobaciones de identificadores, GET, revisión y aplicación.
- `backend/tests/test_execution_manager.py` — fixtures con workspace temporal.
- `backend/tests/test_workspace_manager.py` — fixtures con workspace y versión
  de migración actualizada.
- `backend/tests/test_agent_manager.py` — fixtures con workspace para los usos
  compartidos de `TaskCreate`.

No se modificaron PI Adapter, Ollama, frontend ni Workspace Context Manager.
Los tres documentos TaxCalculator que ya estaban sin rastrear al inicio se
preservaron y no fueron modificados.

## 3. Comportamiento anterior y nuevo

Antes, `TaskCreate` no recibía workspace y `TaskRecord` no tenía una asociación
persistida. Ahora una creación válida requiere:

```json
{
  "title": "Crear cálculo",
  "workspace_id": "<UUID del workspace validado y habilitado>",
  "description": "Leer README.md y proponer una implementación",
  "acceptance_criteria": []
}
```

Un workspace inexistente, de otro proyecto o no validado/habilitado produce
`TaskValidationError` en servicio y respuesta HTTP `422` en la ruta de tareas.
La ausencia de `workspace_id` produce `422` de validación Pydantic.

## 4. Migración

La inspección del modelo y de las migraciones confirmó que la columna no
existía; por eso la migración `0011_task_workspace_association` era necesaria.
Añade `tasks.global_workspace_id` y su FK a
`workspaces.global_workspace_id`, usando `batch_alter_table` para SQLite.

La columna se añade nullable en la migración para no inventar asociaciones en
filas históricas existentes. La creación nueva mediante `TaskCreate` es
obligatoria y el servicio nunca selecciona un workspace automáticamente. Las
filas históricas sin asociación requieren asignación operativa explícita antes
de usarse en el nuevo flujo.

La migración se ejecutó únicamente sobre SQLite temporales de pytest y se
verificó la FK y la versión `0011_task_workspace_association`.

## 5. Pruebas ejecutadas

Se usó `backend/.venv`, con SQLite y workspaces temporales. No se ejecutó
inferencia real.

### Task Manager, asociación y workflow

```text
python -m pytest -p no:cacheprovider tests/test_task_workspace_association.py tests/test_task_manager.py tests/test_development_workflow.py -k "not real_pi_ollama" -q
31 passed, 1 deselected, 1 warning
```

Incluye:

- workspace válido y persistencia;
- workspace inexistente;
- workspace de otro proyecto;
- ausencia de `workspace_id`;
- workspace no habilitado;
- persistencia y GET de `global_change_id` y `global_agent_proposal_id`;
- rechazo de SHA incorrecto;
- aprobación y aplicación válida del cambio;
- protección de no escritura directa hasta aprobación.

### Execution Manager y Workspace Manager

```text
python -m pytest -p no:cacheprovider tests/test_execution_manager.py tests/test_workspace_manager.py -q
24 passed, 1 skipped, 1 warning
```

El único skip fue la prueba de symlink porque esa capacidad no está disponible
en el entorno. No se relaciona con esta integración.

Compatibilidad de Agent Manager:

```text
python -m pytest -p no:cacheprovider tests/test_agent_manager.py -q
13 passed, 1 warning
```

No se ejecutó la prueba `test_real_pi_ollama_end_to_end_workflow_leaves_proposal_pending`
ni ninguna inferencia real, conforme a las restricciones de D.O.S. 035.

## 6. Contratos HTTP finales

Crear tarea:

```text
POST /api/v1/projects/{global_project_id}/tasks
```

Body mínimo basado en `TaskCreate`:

```json
{
  "title": "TaxCalculator task",
  "workspace_id": "11111111-1111-1111-1111-111111111111",
  "description": "Leer README.md",
  "acceptance_criteria": [
    {"criterion_id": "ac-1", "description": "El cálculo es verificable"}
  ]
}
```

La respuesta `TaskResponse` incluye `global_workspace_id` además de los
identificadores de tarea y proyecto.

Crear workflow:

```text
POST /api/v1/development-workflows
```

```json
{
  "global_task_id": "<task UUID>",
  "global_workspace_id": "<workspace UUID>",
  "context_relative_paths": ["README.md"],
  "operator_label": "operator",
  "confirm_execution": true
}
```

La respuesta `DevelopmentWorkflowResponse` devuelve los identificadores reales
`global_agent_proposal_id` y `global_change_id`. El cambio se revisa y aplica
con las rutas existentes:

```text
POST /api/v1/change-proposals/{global_change_id}/review
POST /api/v1/change-proposals/{global_change_id}/apply
GET  /api/v1/development-workflows/{workflow_id}
```

## 7. Limitaciones pendientes

- No se ejecutó inferencia real por instrucción explícita de D.O.S. 035.
- No se creó TaxCalculator ni se preparó un workspace real del piloto.
- La migración deja filas históricas sin asociación como `NULL` para evitar
  inferir o inventar un workspace; deben asignarse explícitamente antes de ser
  usadas por el nuevo flujo.
- La prueba de symlink sigue omitida por limitación del entorno.

Este informe no afirma que el ciclo completo de TaxCalculator haya sido
ejecutado o aprobado.

## 8. Estado Git

```text
Rama: main
HEAD: f6aec8647a210fa89bcb3c0c225c296d90d9ac76
```

Estado observado al cierre:

```text
 M backend/app/modules/task_manager/contracts.py
 M backend/app/modules/task_manager/models.py
 M backend/app/modules/task_manager/service.py
 M backend/tests/test_development_workflow.py
 M backend/tests/test_execution_manager.py
 M backend/tests/test_task_manager.py
 M backend/tests/test_workspace_manager.py
?? backend/migrations/versions/0011_task_workspace_association.py
?? backend/tests/test_task_workspace_association.py
?? docs/reports/DOS-035-INTEGRATION-REPAIR-REPORT.md
?? docs/reports/TAXCALCULATOR-HTTP-EXECUTION-CHECKLIST.md
?? docs/reports/TAXCALCULATOR-INTEGRATION-CLOSURE.md
?? docs/reports/TAXCALCULATOR-INTEGRATION-REPAIR-PLAN.md
```

Los tres documentos TaxCalculator eran preexistentes al inicio y se
preservaron. No se hicieron commits ni push.

## 9. Veredicto

`APPROVED`

La reparación de integración queda aprobada en su alcance D.O.S. 035: la tarea
requiere y persiste workspace, las relaciones existentes del workflow fueron
verificadas y las pruebas focalizadas pasan. Esto no aprueba ni declara
ejecutado el ciclo completo de TaxCalculator.

