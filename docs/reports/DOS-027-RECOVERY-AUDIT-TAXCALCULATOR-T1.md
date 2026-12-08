# D.O.S. 027 — Recovery Audit: TaxCalculator T1 Execution

**Proyecto:** Saturn Nexus  
**Proyecto piloto:** `I:\PROYECTOS\TaxCalculator`  
**Fecha:** 2026-12-08  
**Tipo:** Auditoría de solo lectura y recuperación de evidencia  
**Veredicto:** `RECOVERABLE`

## 1. Resultado

El resultado completo generado por PI + Ollama durante la ejecución original de T1 permanece persistido en Saturn Nexus y puede recuperarse íntegramente sin repetir la inferencia.

El workflow falló posteriormente al crear la propuesta de cambios, no durante la inferencia.

## 2. Estado registrado

### Workflow

- Workflow ID: `7ce0b74e-ea15-4613-bde6-faaa3ae782ca`
- Estado: `FAILED`
- Error: `Parent directory does not exist (directory creation is not enabled): src`
- Change ID: `null`
- Result SHA256 del workflow: `null`

### Ejecución

- Execution ID: `1c7d16ff-2bca-43ef-939a-d5451a3b2935`
- Estado: `AWAITING_REVIEW`
- Provider: `ollama`
- Modelo: `qwen3.5:4b`
- Duración: `39844 ms`
- Evidence ID: `74e6f746-2e0e-4b25-9d27-41b3b08fe1a3`
- Resultado persistido: sí
- Tamaño del resultado: `6128` bytes

## 3. Integridad del resultado

SHA-256 persistido y recalculado:

```text
8a1c71e6d5f8986271735b65e5027eba33b9d038eb97eb80fccfa357db8d5b9e
```

El hash recalculado coincide con el almacenado en `execution_evidence`.

Validaciones persistidas:

- `result_non_empty`
- `result_size_within_limit`
- `task_execution_link_valid`
- `sha256_matches`
- `workspace_context_link_valid`
- `workspace_context_sha256_verified`

`validation_passed = 1`.

## 4. Resultado estructurado

El resultado es JSON válido dentro de un bloque Markdown ` ```json ` y contiene 8 operaciones `CREATE`:

- `package.json`
- `index.html`
- `tsconfig.json`
- `vite.config.ts`
- `src/vite-env.d.ts`
- `src/main.tsx`
- `src/App.tsx`
- `src/styles.css`

Los paths coinciden exactamente con los 8 criterios de aceptación originales de la tarea.

Resumen persistido:

> Creando estructura base de aplicación React + TypeScript + Vite para TaxCalculator con 8 archivos necesarios, sin instalar dependencias ni ejecutar comandos.

No hay limitaciones sin resolver en el resultado.

## 5. Contexto y criterios originales

- Context ID: `1533d568-a794-4b56-ab90-00cdf9d9716d`
- Context SHA256: `53388e9e67801ad759a44715e3078f727cd423ccf6329df962a81ebb406b03b0`
- Archivo de contexto: `README.md`
- Workspace: `I:\PROYECTOS\TaxCalculator`
- Task ID: `9f6f1c2f-25e1-4e2e-a3ea-b313d662adbe`
- Agent ID: `97269be8-32f3-4d80-90c2-e4d3c564f9e6`

La tarea, su descripción y sus 8 criterios de aceptación permanecen persistidos en Saturn Nexus.

## 6. Secuencia de eventos

La evidencia de eventos confirma la siguiente secuencia:

1. `development.workflow.created`
2. `development.workflow.agent_selected`
3. `execution.authorized`
4. `workspace.context_created`
5. `development.workflow.context_prepared`
6. `development.workflow.started`
7. `task.status_changed`
8. `execution.started`
9. `execution.succeeded`
10. `development.workflow.failed`

El evento `execution.succeeded` contiene el mismo resultado SHA-256 y el mismo contexto verificado. El fallo del workflow ocurrió después, al registrar la propuesta.

## 7. Workspace Change Manager

No existe una propuesta asociada al workflow:

- `workspace_change_proposals`: 0 registros relevantes.
- `workspace_change_operations`: 0 registros.
- `workspace_change_reviews`: 0 registros.
- `change_id`: `null`.
- No se encontraron artefactos de `change_evidence` asociados.

## 8. Recuperación soportada

El resultado puede recuperarse mediante el endpoint de lectura de ejecuciones:

```http
GET /api/v1/executions/1c7d16ff-2bca-43ef-939a-d5451a3b2935
```

URL local esperada:

```text
http://127.0.0.1:8080/api/v1/executions/1c7d16ff-2bca-43ef-939a-d5451a3b2935
```

La respuesta soportada incluye `result`, `status`, `evidence`, `result_sha256` y `validation_checks`. El servicio vuelve a validar la integridad estructural antes de devolver la ejecución.

## 9. Tablas consultadas

Las consultas SQLite se realizaron exclusivamente con `mode=ro` sobre:

- `development_workflows`
- `executions`
- `execution_evidence`
- `execution_reviews`
- `workspace_contexts`
- `tasks`
- `workspaces`
- `agent_proposals`
- `event_records`
- `workspace_change_proposals`
- `workspace_change_operations`
- `workspace_change_reviews`
- `alembic_version`

También se inspeccionaron los servicios y contratos de Execution Manager, Development Workflow, Workspace Change Manager y las rutas de ejecuciones.

## 10. Confirmaciones de seguridad

- No se ejecutó nuevamente el workflow.
- No se invocó PI.
- No se invocó Ollama.
- No se generó ninguna inferencia.
- No se creó ninguna propuesta.
- No se aplicaron cambios.
- No se modificó TaxCalculator ni su `README.md`.
- No se modificó la base de datos.
- No se ejecutaron migraciones.
- No se realizaron commits ni push.

## 11. Conclusión

El resultado T1 es íntegramente recuperable. La evidencia persistida permite verificar contenido, estructura, criterios originales, contexto y hash sin ejecutar nuevamente el agente.
