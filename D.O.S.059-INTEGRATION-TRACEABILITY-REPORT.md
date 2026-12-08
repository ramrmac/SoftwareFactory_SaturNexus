# D.O.S.059 — Trazabilidad de Integración del Adaptador

**Proyecto:** Saturn Nexus  
**Fecha:** 2026-12-08  
**Modo:** Investigación de código, solo lectura  
**Veredicto:** `INTEGRATION_PARTIAL`

## 1. Resumen

La integración de código entre Agent Development Workflow, Execution Manager, PI y Ollama está presente y conectada. El workflow no invoca directamente al adaptador: lo hace mediante `Orchestrator` y `ExecutionManager`.

La ejecución real no se realizó durante esta investigación porque la prueba E2E existente crea registros SQLite y archivos en un workspace temporal. El código permite una prueba más pequeña y sin persistencia mediante `LocalAiIntegrationService.run_read_only_probe()`.

Por tanto, la integración está confirmada estáticamente, pero la inferencia runtime no queda confirmada por esta auditoría.

## 2. Cadena de llamadas

```text
POST /api/v1/development-workflows
  -> development_workflows.start_development_workflow()
  -> DevelopmentWorkflowService.start_workflow()
      -> TaskManager.get_task()
      -> ProjectManager.get_project()
      -> WorkspaceManager.get_workspace()
      -> AgentSelectionService.select_agent()
      -> Orchestrator.authorize()
          -> ExecutionManager.authorize()
      -> Orchestrator.create_workspace_context()
          -> WorkspaceManager.create_context()
      -> Orchestrator.execute(..., development_criteria=...)
          -> WorkspaceManager.get_context_for_execution()
          -> ExecutionManager.execute()
              -> LocalAiIntegrationService.run_development_proposal_task()
                  -> create_development_proposal_prompt()
                  -> PiCli.resolve()
                  -> PiCli.run_text_task()
                      -> isolated PI profile and subprocess
                      -> PI --provider ollama --model qwen3.5:4b
                      -> Ollama loopback endpoint
                  -> extract_development_proposal_result()
              -> execution evidence/result persistence
      -> DevelopmentWorkflowService._parse_structured_output()
      -> WorkspaceChangeManager.propose_changes()
      -> workflow status AWAITING_REVIEW
```

## 3. Archivos y métodos involucrados

| Archivo | Método/elemento | Responsabilidad |
|---|---|---|
| `backend/app/api/routes/development_workflows.py` | `start_development_workflow` | Entrada HTTP y creación del servicio de workflow |
| `backend/app/api/routes/executions.py` | `_adapter`, `_orchestrator` | Construcción de `LocalAiIntegrationService`, `ExecutionManager` y `Orchestrator` |
| `backend/app/modules/development_workflow/service.py` | `start_workflow` | Validaciones, selección, autorización, contexto, ejecución y propuesta |
| `backend/app/modules/orchestrator/service.py` | `authorize`, `create_workspace_context`, `execute` | Coordinación entre módulos |
| `backend/app/modules/execution_manager/service.py` | `execute` | Comprueba health/autorización y selecciona la operación del adaptador |
| `backend/app/infrastructure/ai/service.py` | `run_development_proposal_task` | Construye prompt estructurado y procesa la respuesta de PI |
| `backend/app/infrastructure/ai/pi.py` | `PiCli.run_text_task`, `_execute_bounded` | Ejecuta PI en perfil temporal, aislado y sin herramientas |
| `backend/app/infrastructure/ai/ollama.py` | `OllamaClient.version`, `list_models` | Verifica Ollama local y modelos instalados |
| `backend/app/infrastructure/ai/config.py` | `LocalAiConfig.from_settings` | Valida loopback, modelo y comando PI |
| `backend/app/modules/workspace_change_manager/service.py` | `propose_changes` | Persiste la propuesta sin escribir el workspace |

## 4. Confirmación de invocación

La invocación está confirmada por código:

1. `DevelopmentWorkflowService.start_workflow()` pasa criterios de aceptación a `Orchestrator.execute()`.
2. `Orchestrator.execute()` transmite `development_criteria` a `ExecutionManager.execute()`.
3. `ExecutionManager.execute()` usa `run_development_proposal_task()` cuando `development_criteria is not None`.
4. El resultado debe ser `TextTaskResult` y estado exitoso antes de que el workflow lo parsee.
5. El workflow valida la respuesta estructurada y entrega sus operaciones a `WorkspaceChangeManager.propose_changes()`.

La respuesta no se convierte automáticamente en cambios aplicados. El flujo termina en propuesta pendiente de revisión humana.

## 5. Restricciones efectivas de PI/Ollama

`PiCli._execute_bounded()` ejecuta PI con:

```text
--no-session
--no-tools
--no-extensions
--no-mcp
--no-skills
--no-prompt-templates
--no-themes
--no-context-files
--no-approve
--offline
--provider ollama
--model qwen3.5:4b
--print <prompt>
```

El entorno del proceso se limita a variables necesarias y directorios temporales. `LocalAiConfig` exige URL HTTP de loopback para Ollama, rechaza modelos cloud y valida que PI sea el ejecutable permitido.

## 6. Pruebas existentes

### MOCK / SIMULADAS

- `backend/tests/test_development_workflow.py`: la mayoría de las pruebas utiliza `_DeterministicDevAdapter`, que devuelve un `TextTaskResult` construido en memoria.
- `backend/tests/test_execution_manager.py`: las pruebas usan adaptadores controlados para resultados, errores, límites y persistencia.
- `backend/tests/test_agent_manager.py`: utiliza adaptadores fake para probar selección y contratos.
- `backend/tests/test_local_ai.py`: usa `StubOllama`, `FakePi` y runners simulados para health, errores, timeout, límites y extracción.

Estas pruebas validan contratos y seguridad, pero no demuestran una llamada real a PI/Ollama.

### REAL CONDICIONAL

`backend/tests/test_development_workflow.py::test_real_pi_ollama_end_to_end_workflow_leaves_proposal_pending` construye un `LocalAiIntegrationService` real y ejecuta la cadena completa cuando `check_health()` confirma PI + Ollama disponibles.

La prueba:

- Usa una base SQLite temporal y aplica migraciones a ese archivo.
- Crea un workspace temporal con `README.md`.
- Registra proyecto, workspace, agente y tarea temporal.
- Ejecuta el workflow real.
- Comprueba `AWAITING_REVIEW` y propuesta `PENDING_REVIEW`.
- Comprueba que el workspace permanece intacto.
- No aplica la propuesta.

Si PI/Ollama no están disponibles, la prueba se omite con `pytest.skip`; un resultado omitido no es una inferencia real exitosa.

## 7. Prueba segura recomendada

El mecanismo mínimo es una sesión Python temporal que invoque directamente:

```python
from app.core.config import get_settings
from app.infrastructure.ai.config import LocalAiConfig
from app.infrastructure.ai.service import LocalAiIntegrationService

service = LocalAiIntegrationService(
    LocalAiConfig.from_settings(get_settings())
)
result = service.run_read_only_probe()
print(result.model_dump_json())
```

Debe ejecutarse desde `backend` con el entorno virtual existente y solo después de verificar PI, Ollama y el modelo configurado.

Efectos secundarios previstos y acotados:

- Consulta `GET /api/version` y `GET /api/tags` de Ollama en loopback.
- Ejecuta una inferencia real de texto breve mediante PI.
- Crea un perfil y directorio de trabajo temporales para PI.
- Crea temporalmente el lock de inferencia del sistema.
- Escribe logs de resultado del servicio.
- No abre SQLite.
- No crea proyecto, tarea, workflow, propuesta ni archivo del workspace.
- No aplica cambios ni ejecuta comandos generados por el modelo.

`run_text_task()` también evita persistencia, pero procesa entrada suministrada por el operador y no es tan acotado como el probe fijo. `run_development_proposal_task()` no es recomendable para esta comprobación mínima porque forma parte del camino de propuesta y aunque el adaptador no persiste por sí mismo, su resultado está destinado a la cadena de workflow.

## 8. Bloqueos y límites

- Esta auditoría no verificó disponibilidad runtime de PI, Ollama ni `qwen3.5:4b` porque no ejecutó inferencia.
- La prueba E2E real existente no es adecuada para la restricción de cero escrituras SQLite, aunque usa almacenamiento temporal aislado.
- No hay una prueba pública HTTP de inferencia sin persistencia; las rutas de ejecución requieren autorización y registros de tarea.
- La confirmación final del circuito operativo requiere ejecutar el probe directo o la prueba E2E temporal bajo autorización separada.

## 9. Archivos modificados y Git

No se modificaron código, configuración, SQLite, migraciones, TaxCalculator ni frontend. No se ejecutaron pruebas con efectos de persistencia, inferencias, commits ni push.

Este informe es el único archivo nuevo generado por esta investigación.

## 10. Veredicto

`INTEGRATION_PARTIAL`

La integración está implementada y trazable hasta la llamada real al adaptador, con restricciones locales y validación estructurada. Falta demostrar en esta ejecución una inferencia real de PI + Ollama; la prueba segura recomendada queda definida, pero no fue ejecutada conforme a las restricciones del D.O.S.059.
