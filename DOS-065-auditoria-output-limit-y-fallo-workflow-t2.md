# D.O.S.065 — Auditoría del fallo de ejecución T2 y recuperación controlada

Fecha: 2026-12-10  
Modo: estrictamente de solo lectura.

No se ejecutaron workflows, tareas, inferencias, builds, pruebas, migraciones ni operaciones Git. No se modificaron registros, código, configuración ni informes existentes.

## 1. Dictamen ejecutivo

**Dictamen: NOT_READY para una nueva ejecución T2.**

La segunda ejecución sí llegó a la fase de inferencia y falló por un límite local de salida de PI de 8,192 bytes. No fue un error de contexto de entrada, timeout ni transporte según la evidencia persistida y el flujo de código. El intento quedó consumido antes de la inferencia.

El motor presenta además un defecto de gestión de estado: `ExecutionManager.execute()` transiciona la tarea a `IN_PROGRESS` después de consumir la autorización, pero sus ramas de fallo no realizan una transición compensatoria a `BLOCKED` o `READY`. Por eso la ejecución y el workflow quedaron `FAILED`, mientras la tarea quedó `IN_PROGRESS`.

El límite `MAX_TASK_EXECUTIONS=2` está agotado. No se encontró una vía administrativa oficial para ampliar el límite o recuperar el contador sin cambiar código/configuración o intervenir directamente en datos. La repetición del POST de creación del workflow no es una recuperación válida y no se recomienda.

## 2. Evidencia persistida

SQLite se abrió con URI `mode=ro`; `PRAGMA quick_check` devolvió `ok`.

| Elemento | Evidencia |
|---|---|
| Task | `e113594e-bf80-4ed9-8d70-893299637acb` |
| Estado actual de task | `IN_PROGRESS`, actualizado 2026-12-10 14:49:56.025960 |
| Workflow | `a21acf0c-8b65-48aa-a561-6b0d59e7d994`, `FAILED` |
| Execution | `c77b32e2-becc-419e-b97b-59c6c93e5757`, `FAILED` |
| Authorization | `c2d6772c-4262-437e-b309-0c5c6b2f9929` |
| Agent Proposal | `bbaad49b-b776-4487-8486-76b1ee707a3b`, consumida |
| Context Snapshot | `a371fb5d-c520-4fd2-b88e-06f31f9fb28f`, 15,963 bytes |
| Provider/model | `ollama` / `qwen3.5:4b` |
| Execution duration | 74,733 ms |
| Result | `NULL` |
| Error | `output_limit_exceeded` |
| Evidence | No existe para esta execution |
| WCM proposal | No se creó (`global_change_id = NULL`) |
| Intentos T2 | 2 executions; ambas autorizaciones consumidas |
| Límite | `MAX_TASK_EXECUTIONS = 2` |

La primera execution fue `f170ca11-b3a2-4ac0-8876-8105e7bf8a30`, `REJECTED`. La segunda es la execution fallida indicada arriba. No hay una tercera execution.

## 3. Origen exacto de `output_limit_exceeded`

### 3.1 Definición y propagación

La enumeración está en `backend/app/infrastructure/ai/exceptions.py:6-15`:

`LocalAiErrorCode.OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"`.

La configuración está en `backend/app/core/config.py:43`:

`local_ai_max_output_bytes: int = Field(default=8_192, ge=1_024, le=65_536)`.

La configuración se copia a `LocalAiConfig.max_output_bytes` en `backend/app/infrastructure/ai/config.py:93`.

### 3.2 Límite aplicado por PI

`backend/app/infrastructure/ai/pi.py:56-69`, función `_read_bounded()`:

- lee stdout y stderr en chunks de 1,024 bytes;
- conserva como máximo `limit` bytes en cada buffer;
- activa `overflow` si un chunk excede el espacio restante;
- mata el proceso con `process.kill()`.

`backend/app/infrastructure/ai/pi.py:236-245` usa el mismo evento `overflow` para los lectores de stdout y stderr. `backend/app/infrastructure/ai/pi.py:254-272` separa timeout de overflow y devuelve `output_limit_exceeded=overflow.is_set()`.

La ejecución PI usa `backend/app/infrastructure/ai/pi.py:186-213`, función `_execute_bounded()`. Los parámetros explícitos son:

- `--no-session`
- `--no-tools`
- `--no-extensions`
- `--no-mcp`
- `--no-skills`
- `--no-prompt-templates`
- `--no-themes`
- `--no-context-files`
- `--no-approve`
- `--offline`
- `--provider ollama`
- `--model qwen3.5:4b`
- `--print <prompt>`

No se envían desde Saturn Nexus `num_predict`, `max_tokens`, `temperature`, `top_p` ni otro parámetro de generación de Ollama. El cliente `backend/app/infrastructure/ai/ollama.py` solo implementa GET de versión y modelos para health; no es el cliente que recibe la generación de texto.

### 3.3 Conversión a resultado público

En `backend/app/infrastructure/ai/service.py:280-290`, `run_text_task` y el camino de propuesta:

1. se ejecuta PI;
2. si `execution.timed_out`, se produce `timeout`;
3. si `execution.output_limit_exceeded`, se produce `OUTPUT_LIMIT_EXCEEDED`;
4. solo si no ocurrió lo anterior se revisa el código de retorno y se pasa el stdout al extractor JSON.

La salida fallida se convierte en `TextTaskResult` con `status=FAILED`, `result=None` y `error_code=output_limit_exceeded` por `service.py:353-376`. Por eso no hubo texto para parsear y no se creó propuesta WCM.

La evidencia permite diferenciar el límite de un timeout:

- el registro conserva `error_code=output_limit_exceeded`, no `timeout`;
- la duración fue 74.733 s, inferior al timeout configurado de PI de 120 s (`backend/app/core/config.py:41`);
- el extractor JSON no se alcanzó;
- `PiExecution` distingue `timed_out` y `output_limit_exceeded` en campos separados (`pi.py:267-272`).

No puede determinarse retrospectivamente si el byte excedente provino de stdout o stderr, porque ambos lectores comparten el mismo evento `overflow` y no se persisten contadores por stream. Es probable que fuera stdout por la generación JSON, pero esa precisión no está confirmada.

## 4. Límites de entrada y salida

| Límite | Valor | Aplicación | Estado en este fallo |
|---|---:|---|---|
| Descripción/tarea | 8,192 bytes | `MAX_INPUT_BYTES`, validación de autorización y prompt PI | No alcanzado según la ejecución autorizada |
| Contexto workspace | 16,384 bytes | `WorkspaceContextBuildRequest` y `create_development_proposal_prompt` | No alcanzado; snapshot registrado en 15,963 bytes |
| Captura PI stdout/stderr | 8,192 bytes por stream por defecto | `local_ai_max_output_bytes` y `_read_bounded()` | **Alcanzado; causa confirmada** |
| Resultado TextTask | 16,000 caracteres | `TextTaskResult.result` | No alcanzado como resultado válido; result fue NULL |
| Resultado execution | 16,000 bytes | `ExecutionManager.execute()` y `MAX_RESULT_BYTES` | No alcanzado como resultado válido |
| Propuesta estructurada total | 1 MiB | `StructuredAgentProposal.validate_total_bytes()` | No alcanzado; no hubo JSON aceptado |
| Archivo propuesto | 262,144 bytes | `StructuredFileChange` / WCM | No alcanzado; no hubo WCM |

Los 15,963 bytes del contexto son independientes del límite de salida de PI. El contexto estaba dentro de 16,384 bytes; no explica `output_limit_exceeded`.

La respuesta estructurada aumenta el riesgo de salida extensa porque exige JSON único, resumen, dos operaciones, justificación, criterios relacionados y contenido completo de ambos archivos. No obstante, el hecho confirmado es el corte del supervisor de bytes, no una medición de tokens del modelo.

## 5. Flujo del fallo y gestión de estados

Flujo observado:

```text
POST /api/v1/development-workflows
  -> crea workflow PENDING
  -> selecciona agente y crea Agent Proposal
  -> authorize() crea execution AUTHORIZED
  -> crea Context Snapshot
  -> execute()
       -> consume_authorization()
       -> marca task IN_PROGRESS
       -> PI/Ollama
       -> output_limit_exceeded
       -> execution FAILED, sin result ni evidence
  -> start_workflow() detecta execution no válida
  -> _fail_workflow()
       -> workflow FAILED
       -> no transición compensatoria de task
```

Puntos de código:

- `backend/app/modules/execution_manager/repository.py:42-48`: el contador considera autorizaciones con `authorization_consumed_at IS NOT NULL`.
- `backend/app/modules/execution_manager/repository.py:70-84`: `consume_authorization()` marca ese campo.
- `backend/app/modules/execution_manager/service.py:250`: consume la autorización.
- `backend/app/modules/execution_manager/service.py:266-272`: marca la task `IN_PROGRESS` y emite `execution.started`.
- `backend/app/modules/execution_manager/service.py:327-363`: si el resultado es fallido o inválido, marca execution `FAILED`, conserva `error_code` y devuelve sin Evidence.
- `backend/app/modules/development_workflow/service.py:293-318`: si la execution no es `AWAITING_REVIEW` o no tiene resultado, lanza `DevelopmentWorkflowError`.
- `backend/app/modules/development_workflow/service.py:523-544`: `_fail_workflow()` solo cambia el workflow a `FAILED`, guarda detalle y emite el evento; no cambia la task.

### Defecto confirmado

No existe una transición automática de compensación desde `IN_PROGRESS` a `BLOCKED` o `READY` en la rama de fallo de execution/workflow. La task queda atrapada en `IN_PROGRESS` para efectos de `start_workflow()`, que exige `READY` en `development_workflow/service.py:120-125`.

La transición a `IN_PROGRESS` sí es esperada en el camino de éxito y está cubierta por tests (`backend/tests/test_execution_manager.py:223`). Lo defectuoso es no revertir o bloquear explícitamente la task después de un fallo posterior al consumo.

## 6. Respuesta HTTP contradictoria

El endpoint está en `backend/app/api/routes/development_workflows.py:48-63`:

`POST /api/v1/development-workflows` llama a `DevelopmentWorkflowService.start_workflow()`.

La validación inicial está en `backend/app/modules/development_workflow/service.py:116-125` y lanza exactamente:

`Task must be in READY status to start a development workflow`.

El router convierte `WorkflowPolicyError` en HTTP 403 en `development_workflows.py:30-35`. Los errores de validación, conflicto y persistencia se convierten en 422, 409 y 503 respectivamente; los errores generales de workflow se convierten en 500.

Con el código actual, ese mensaje corresponde a una validación que ocurre antes de seleccionar el agente y antes de crear el workflow persistido en `start_workflow()`. No hay una ruta demostrada que produzca ese mismo mensaje como respuesta normal después de que la execution `c77b32e2...` haya consumido autorización y fallado.

Por tanto, lo confirmado es:

- la base demuestra una invocación que sí llegó a workflow, autorización, contexto, ejecución e inferencia;
- el mensaje HTTP describe una validación READY inicial;
- los tiempos y estados no bastan para identificar si la respuesta perteneció a otra petición, un reintento, una respuesta cliente desfasada o una excepción concurrente;
- no hay logs HTTP/correlation ID disponibles en la evidencia inspeccionada para demostrar cuál fue la petición que devolvió ese JSON.

No se afirma una causa única para la discrepancia. Sí se descarta que el mensaje, por sí solo, describa correctamente el recorrido persistido de la execution fallida.

## 7. Intentos agotados y recuperación admitida por el motor

`backend/app/modules/execution_manager/service.py:47` fija:

`MAX_TASK_EXECUTIONS = 2`.

`authorize()` vuelve a comprobar el contador en `service.py:100-101` y rechaza cuando llega al límite. La base tiene dos autorizaciones consumidas: la primera execution `f170ca11...` y la segunda `c77b32e2...`. Por tanto el contador es 2/2.

No se encontró un setting `SATURN_MAX_TASK_EXECUTIONS`, endpoint administrativo, servicio de recuperación, migración o comando documentado para ampliar el límite. El límite es una constante de código.

Alternativas técnicas identificadas:

| Alternativa | Soporte actual | Riesgo |
|---|---|---|
| Repetir POST de workflow | No es recuperación; autorización fallará por límite/task state | Crea workflow/proposal adicionales o devuelve error; empeora trazabilidad |
| Reusar execution/proposal anterior | No soportado por políticas de consumo/estado | Rompe idempotencia, hashes y cadena de auditoría |
| Cambiar manualmente contador/SQLite | No es vía oficial y está prohibido en esta auditoría | Pérdida de integridad, auditoría y consistencia entre eventos/tablas |
| Aumentar `MAX_TASK_EXECUTIONS` mediante cambio de código/configuración | Requiere desarrollo, revisión y despliegue autorizado | Cambia política global y semántica de retry; no repara el estado por sí solo |
| Nueva tarea/proyecto | Técnicamente separada, no recuperación de T2 | Pierde identidad, criterios e historial de T2 |
| Mecanismo administrativo explícito para recovery | No existe en el código inspeccionado | Requiere diseño de política, auditoría e idempotencia |

No se recomienda ninguna modificación manual de contadores o registros.

## 8. Alternativa técnica para una futura generación

Opciones soportadas por el código:

1. Mantener el contexto mínimo: D.O.S.059, `src/App.tsx` y `src/styles.css` ya suman 15,963 bytes y caben bajo 16,384. Reducir más el contexto puede ahorrar prompt, pero no corrige por sí solo el límite del lector PI.
2. Mantener exactamente dos operaciones `UPDATE` y contenido completo solo de `src/App.tsx` y `src/styles.css`; WCM valida targets existentes y hashes.
3. Solicitar salida JSON compacta en el prompt/task material. El prompt estructurado ya exige JSON, pero no existe un parámetro de tokens de salida ni una opción pública de compactación.

Opciones que requieren desarrollo del motor o cambio autorizado:

1. Elevar `SATURN_LOCAL_AI_MAX_OUTPUT_BYTES` dentro del rango 1,024–65,536. Actualmente `.env` no existe y el default es 8,192. Esto solo elimina el primer corte; permanecen los límites de resultado de 16,000 bytes/caracteres y del parser.
2. Añadir parámetros de generación como `num_predict`/`max_tokens` o un modo estructurado compacto. Actualmente Saturn Nexus no los envía al proveedor; PI recibe solo `--provider`, `--model` y `--print`.
3. Implementar generación por etapas. No está soportada dentro de una única ejecución T2 y cada etapa que pase por authorization/execute tendría implicaciones de consumo y trazabilidad.
4. Implementar recuperación transaccional de task state y una política administrativa explícita para fallos posteriores a `consume_authorization()`.

No se ejecutó ninguna de estas opciones.

## 9. Causa confirmada y causas no confirmadas

### Confirmado

- El límite que produjo el fallo fue el supervisor de salida de PI (`output_limit_exceeded`).
- El límite configurado por defecto es 8,192 bytes por stream capturado.
- El proceso se termina al desbordar el buffer; el parser JSON no recibe una respuesta válida.
- La autorización se consumió antes de la inferencia.
- La task fue puesta en `IN_PROGRESS` y no fue compensada tras el fallo.
- El workflow fue marcado `FAILED` y no se creó WCM.
- Los 15,963 bytes de contexto estaban dentro del límite de 16,384.
- El límite de intentos 2/2 quedó agotado.

### No confirmado

- Que el excedente procediera de stdout y no stderr; ambos comparten señal.
- Que Ollama haya truncado la respuesta; el corte observado es del lector supervisor de PI.
- Que el modelo excediera un número concreto de tokens; no se registra token count.
- La causa exacta de la respuesta HTTP `Task must be in READY status`; faltan logs/correlation IDs.
- Que un nuevo prompt compacto hubiera cabido en 8,192 bytes; no se puede inferir sin ejecutar inferencia.

## 10. Acciones que requieren autorización humana

- Cualquier cambio de estado de T2.
- Cualquier ampliación del límite de intentos o del límite de salida.
- Cambios de código en `ExecutionManager`, `DevelopmentWorkflowService`, PI adapter o configuración.
- Diseño de un procedimiento administrativo de recuperación.
- Creación de una nueva tarea si se decide abandonar la identidad T2.
- Cualquier nueva autorización, workflow, inferencia, revisión o aplicación WCM.

La auditoría no modificó archivos, datos ni límites, no consumió una autorización adicional y no invocó PI, Ollama ni ningún modelo.

## 11. Conclusión

El fallo de T2 fue un corte de salida de PI por bytes capturados, anterior al parser JSON y distinto del límite de contexto. El motor persistió correctamente el fallo de execution y workflow, pero dejó la task en `IN_PROGRESS` por ausencia de transición compensatoria. Los dos intentos están consumidos y el motor no ofrece recuperación oficial para ampliar el límite o corregir el estado sin una intervención de ingeniería/administración diseñada y autorizada. No debe repetirse el POST de creación del workflow como solución.
