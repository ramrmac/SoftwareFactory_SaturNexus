# Foundation 1K — Parser Fix Report

## A. Resumen

La auditoría D.O.S. 023 confirmó que `_parse_structured_output()` intentaba
procesar directamente la respuesta de PI + Ollama con `json.loads()`. Por ello,
un objeto JSON válido dentro de un bloque Markdown ` ```json ... ``` ` era
rechazado antes de crear la propuesta.

La corrección implementada es mínima y está limitada al parser: valida texto no
vacío y el límite de `16,000` bytes, recorta únicamente espacios exteriores,
desenvuelve solo un bloque Markdown completo con etiqueta `json`, y procesa el
contenido completo con `json.loads()`. Después conserva la validación estricta
de `StructuredAgentProposal` y la validación sintáctica de rutas/duplicados
antes de devolver el objeto.

## B. Archivos modificados

| Ruta | Motivo | Tipo |
|---|---|---|
| `backend/app/modules/development_workflow/service.py` | Corregir el desempaquetado estricto Markdown y validar límite/rutas del parser. | Corrección mínima |
| `backend/tests/test_development_workflow_parser.py` | Cubrir la matriz de 15 casos del contrato del parser. | Pruebas nuevas |
| `backend/tests/test_development_workflow.py` | Añadir hashes y formato/estado a la evidencia de la prueba E2E real. | Evidencia de prueba |
| `docs/reports/FOUNDATION-1K-PARSER-FIX-REPORT.md` | Registrar implementación, pruebas y evidencia. | Informe nuevo |

No se modificaron migraciones, contratos públicos, Workspace Change Manager ni
informes históricos. El archivo histórico `FOUNDATION-1K-INDEPENDENT-AUDIT.md`
permaneció intacto.

## C. Estrategia del parser

- JSON directo: tras `strip()`, el texto se entrega completo a `json.loads()`.
- Markdown JSON: si comienza con ```, debe tener exactamente tres o más líneas,
  la primera debe ser ` ```json `, la última ` ``` `, y solo el contenido entre
  ambas se entrega a `json.loads()`.
- Ambigüedad: un bloque incompleto, otra etiqueta, texto antes/después, bloques
  múltiples o contenido adicional no forman un bloque aceptable y se rechazan.
- Estructura: el resultado debe ser un objeto JSON y se valida con
  `StructuredAgentProposal` (`extra="forbid"`, operaciones no vacías y límites
  vigentes).
- Seguridad: se mantiene el límite `MAX_RESULT_BYTES = 16,000`; se rechazan
  rutas absolutas, traversal y duplicados mediante la normalización existente.
  Las comprobaciones contextuales de workspace continúan en Workspace Change
  Manager.

No se usaron expresiones regulares para extraer JSON, `eval()`,
`ast.literal_eval()`, extracción de `{...}` ni reparación silenciosa.

El límite corresponde a la constante `MAX_RESULT_BYTES`, definida en
`backend/app/modules/execution_manager/contracts.py`, con valor `16,000`.
Es un límite de bytes UTF-8 sobre la respuesta completa y se utiliza en
`backend/app/modules/development_workflow/service.py` antes de procesar el
contenido. No corresponde al límite de contenido de archivo de `256 KiB`.

## D. Pruebas

La matriz focalizada pasó individualmente mediante
`backend/tests/test_development_workflow_parser.py`:

| N.º | Caso | Resultado |
|---:|---|---|
| 1 | JSON directo válido | Aceptado |
| 2 | JSON dentro de bloque Markdown | Aceptado |
| 3 | JSON con espacios exteriores | Aceptado |
| 4 | JSON malformado | Rechazado |
| 5 | Bloque Markdown incompleto | Rechazado |
| 6 | Texto antes del bloque | Rechazado |
| 7 | Texto después del bloque | Rechazado |
| 8 | Múltiples bloques JSON | Rechazado |
| 9 | JSON truncado | Rechazado |
| 10 | Campos desconocidos | Rechazado |
| 11 | Operaciones vacías | Rechazado |
| 12 | Operación DELETE | Rechazado |
| 13 | Ruta con traversal | Rechazado |
| 14 | Respuesta vacía | Rechazado |
| 15 | Respuesta superior al límite | Rechazado |

Resultado focalizado: `24 passed` en `test_development_workflow_parser.py` y
`test_development_workflow.py`.

Regresión completa de backend:

```text
185 passed, 1 skipped, 1 warning
```

La única prueba omitida fue la de symlink de Workspace Manager porque el entorno
no permite crear symlinks. No está relacionada con el parser. Las regresiones
de ExecutionManager/Orchestrator, autorización, persistencia de resultados y
evidencia, validación, revisión humana, estados y límites de ejecuciones quedan
incluidas en la suite completa y pasaron.

Frontend: no corresponde a esta corrección de backend y no se modificó.

## E. Inferencia real

Versiones verificadas en el entorno local:

- PI: `1.7.0`.
- Ollama: `0.40.21`.
- Modelo: `qwen3.5:4b`, instalado y seleccionado.

La prueba real se ejecutó con un proyecto, tarea, workspace, base SQLite y
perfil de PI temporales. No hubo mocks para la inferencia.

Evidencia de la ejecución real:

- Workflow UUID: `e33c5af7-d5a6-4b46-9756-aadd8c6e162a`.
- Execution UUID: `5deee2c9-581b-4084-88f3-f4655d8b4611`.
- Change proposal UUID: `6661a723-0cf3-4658-98ea-f0b4b2d6b3aa`.
- Modelo: `qwen3.5:4b`.
- Formato real recibido: `markdown_json`.
- Resultado SHA-256: `5e08a03cb21e51efd84fae70c72892fa457fd6d1d4cf9956ad7402827e68b3a6`.
- Estado final del workflow: `AWAITING_REVIEW`.
- Estado final de la propuesta: `PENDING_REVIEW`.

Hashes del workspace temporal antes y después:

```text
README.md antes:  bd6a6f214764e32de8f01613c9b29968afdbb343b6332541e44bcc25a0f6cad1
README.md después: bd6a6f214764e32de8f01613c9b29968afdbb343b6332541e44bcc25a0f6cad1
```

La propuesta quedó pendiente de revisión y `greeting.txt` no apareció; no hubo
escritura directa en el workspace. El recurso SQLite fue cerrado y los recursos
temporales de prueba fueron limpiados por `tmp_path`; el perfil temporal del
adaptador PI terminó con la ejecución.

## F. Seguridad y restricciones

- PI se ejecutó sin herramientas, extensiones, MCP, skills ni sesiones persistentes.
- La integración usó únicamente Ollama local de loopback y el modelo local indicado.
- No hubo acceso a modelos cloud ni fallback externo.
- El flujo fue text-only, con contexto explícitamente seleccionado.
- No hubo comandos arbitrarios ni escritura directa en el workspace.
- La propuesta se creó exclusivamente mediante Workspace Change Manager y quedó
  sujeta a revisión humana.
- Limitación ambiental: una prueba no relacionada quedó skipped por falta de
  soporte de symlink.

## G. Git

- Rama: `main`.
- HEAD: `69bbb09af94f2a5260aa4470af1243818c870fcc`.
- `git status --short` al cierre:

```text
 M backend/app/modules/development_workflow/service.py
 M backend/tests/test_development_workflow.py
?? backend/tests/test_development_workflow_parser.py
?? docs/reports/FOUNDATION-1K-INDEPENDENT-AUDIT.md
?? docs/reports/FOUNDATION-1K-PARSER-FIX-REPORT.md
```

El informe histórico aparece como archivo no rastreado preexistente y no fue
modificado. El informe de esta entrega se añade como archivo nuevo. No se
realizaron commits ni push.

## H. Veredicto

`READY_FOR_REAUDIT`

