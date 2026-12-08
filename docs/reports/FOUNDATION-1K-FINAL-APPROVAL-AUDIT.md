# D.O.S. 028 — Auditoría Final de Cierre

## 1. Veredicto

`APPROVED`

Foundation 1K cumple los criterios técnicos y documentales revisados. La
inferencia real posterior a D.O.S. 024 fue reproducida independientemente en el
entorno local disponible.

## 2. Resumen ejecutivo

La documentación vigente distingue correctamente el límite de respuesta
completa (`MAX_RESULT_BYTES = 16,000` bytes UTF-8) del límite de archivo
propuesto (`MAX_FILE_BYTES = 256 KiB`). El parser acepta JSON directo y un único
bloque Markdown `json` completo, y rechaza entradas ambiguas o inválidas.

La seguridad de rutas no se atribuye a Pydantic: el campo es un `str`, pero el
parser aplica `normalize_relative_path()` antes de construir la solicitud de
Workspace Change Manager. Las pruebas aisladas de rutas pasaron y el flujo
completo existente también rechaza propuestas inseguras antes de persistirlas.

## 3. Inspección de código

Se inspeccionaron:

- `backend/app/modules/development_workflow/service.py`.
- `backend/app/modules/development_workflow/contracts.py`.
- `backend/app/modules/execution_manager/contracts.py`.
- `backend/app/modules/workspace_manager/filesystem.py`.
- `backend/app/modules/workspace_change_manager/service.py`.
- Las pruebas de parser y workflow.

El parser:

- Rechaza texto vacío y respuestas mayores de `MAX_RESULT_BYTES` usando bytes
  UTF-8.
- Acepta JSON directo mediante `json.loads()`.
- Acepta únicamente una envoltura completa cuya primera línea sea ```` ```json
  ```` y cuya última línea sea ```` ``` ````.
- Rechaza prefijos, sufijos, bloques incompletos, etiquetas distintas y
  múltiples bloques.
- Exige un objeto JSON y valida `StructuredAgentProposal` con campos
  desconocidos prohibidos, operaciones no vacías y tipos `CREATE`/`UPDATE`.
- No utiliza extracción genérica por regex, `eval`, `ast` ni reparación
  silenciosa.

`StructuredFileChange.proposed_content` mantiene las validaciones de contenido
vigentes; el límite de respuesta completo se valida antes del parseo.

## 4. Validación de rutas

`StructuredFileChange.relative_path` es un `str` limitado por longitud; Pydantic
no afirma que sea seguro. La cadena efectiva es:

```text
StructuredAgentProposal.model_validate
  -> DevelopmentWorkflowService._parse_structured_output
  -> normalize_relative_path
  -> ChangeOperationInput
  -> WorkspaceChangeManager.propose_changes
  -> resolve_safe_target
  -> persistencia de propuesta
```

El parser rechaza antes de crear una propuesta:

| Entrada | Resultado observado | Capa |
|---|---|---|
| `src/example.py` | Aceptada | Parser + normalización |
| `../escape.py` | Rechazada | `normalize_relative_path()` |
| `folder/../../escape.py` | Rechazada | `normalize_relative_path()` |
| `/tmp/escape.py` | Rechazada | `normalize_relative_path()` |
| `C:\\temp\\escape.py` | Rechazada | `normalize_relative_path()` |
| `folder\\..\\..\\escape.py` | Rechazada | Separadores normalizados |
| cadena vacía | Rechazada | Pydantic `min_length` / normalización |
| `src/example.py` + `src\\example.py` | Rechazada | Duplicado tras normalización |

Además, Workspace Change Manager vuelve a invocar `resolve_safe_target()`, que
usa la misma normalización y verifica contención del workspace. No existe una
ruta peligrosa que llegue como operación válida a la persistencia en las pruebas
ejecutadas.

## 5. Pruebas realmente ejecutadas por esta auditoría

Se utilizó `backend/.venv`, con `PYTHONDONTWRITEBYTECODE=1` y
`-p no:cacheprovider`. Los tests de workflow emplearon `tmp_path`, SQLite
temporal y workspaces temporales.

Comando focalizado:

```text
python -m pytest -p no:cacheprovider tests/test_development_workflow_parser.py tests/test_development_workflow.py tests/test_execution_manager.py tests/test_foundation_identity_events.py -q
```

Resultado observado: `58 passed, 1 warning, 0 failed`.

Incluye las 15 pruebas originales del parser, las 8 pruebas nuevas de rutas,
workflow focalizado, Execution Manager y persistencia/evidencia relacionada.

Suite completa:

```text
python -m pytest -p no:cacheprovider -q
```

Resultado observado: `193 passed, 1 skipped, 1 warning, 0 failed`.

La única omisión fue `tests/test_workspace_manager.py:248`, porque la creación
de symlink no está disponible en este entorno. No está relacionada con
Foundation 1K. La advertencia corresponde a la deprecación de `httpx` usada por
Starlette TestClient.

## 6. Evidencia de inferencia real

La reproducción independiente se ejecutó una vez con el test real, no con un
adaptador mock:

```text
PI: 1.7.0
Ollama: 0.40.21
Modelo: qwen3.5:4b
Estado de salud local: AVAILABLE
```

Evidencia de esta auditoría:

- Workflow UUID: `2f6e45b9-741b-48bd-82db-b236fb9304f9`.
- Execution UUID: `73e7795d-7906-49c2-aa32-31c947f035f9`.
- Change proposal UUID: `5f5150ed-9d07-4c48-bd7e-c4af316c80f3`.
- Formato recibido: `markdown_json`.
- Resultado SHA-256: `18b82230168a10c40b8132ce5041a562e27609da1edf050a3ed638a46834dac1`.
- Workflow final: `AWAITING_REVIEW`.
- Propuesta final: `PENDING_REVIEW`.
- Inferencia sin mock: confirmado por uso de `LocalAiIntegrationService` y PI/Ollama locales.
- Cloud/fallback: no utilizados por la configuración de loopback y el proveedor local.
- Herramientas, MCP, skills, extensiones y sesiones persistentes: no habilitados.
- Workspace y SQLite: temporales.

La propuesta no fue aprobada ni aplicada.

## 7. Integridad del workspace

La prueba verificó que no hubo escritura directa. El hash de `README.md` fue
idéntico antes y después:

```text
Antes:   bd6a6f214764e32de8f01613c9b29968afdbb343b6332541e44bcc25a0f6cad1
Después: bd6a6f214764e32de8f01613c9b29968afdbb343b6332541e44bcc25a0f6cad1
```

El archivo propuesto no apareció en el workspace. La base SQLite temporal fue
cerrada y los recursos de `tmp_path` se limpiaron al terminar la prueba.

## 8. Documentación e informes históricos

Se inspeccionaron los informes de implementación, auditoría independiente,
reconciliación, corrección del parser, corrección documental y cierre.

Los informes históricos permanecen conservados. Algunos informes anteriores
contienen valores o conclusiones históricas que fueron posteriormente
identificados como incorrectos o no reproducidos, incluyendo la referencia
antigua a `256 KiB` para el límite de respuesta y la falta de E2E reproducible.
La documentación de corrección y cierre identifica explícitamente esas
discrepancias; no se trataron como evidencia actual. La E2E actual fue ejecutada
por esta auditoría y se distingue de los resultados reportados por Codex.

## 9. Estado Git

```text
Rama: main
HEAD: e9babec3849738cc54593c934348e1af5facd823
```

Estado observado antes de crear este informe:

```text
## main
 M backend/tests/test_development_workflow_parser.py
 M docs/reports/FOUNDATION-1K-PARSER-FIX-REPORT.md
?? docs/reports/FOUNDATION-1K-CLOSURE-REPORT.md
?? docs/reports/FOUNDATION-1K-DOCUMENTATION-CORRECTION.md
```

Esos cambios eran preexistentes a esta auditoría. La única modificación de
D.O.S. 028 es la creación de este informe solicitado. No se hicieron commits,
push, migraciones sobre bases existentes ni reversiones. No se eliminaron
archivos Markdown ni se modificaron workspaces reales.

## 10. Defectos pendientes

No se identificaron defectos críticos pendientes de Foundation 1K.

Permanece únicamente la omisión ambiental de la prueba de symlink, ajena al
workflow y sin impacto sobre el parser, las rutas probadas o la E2E real.

No se inicia Foundation 1L.

## 11. Justificación final

Los criterios técnicos fueron verificados directamente en el código y mediante
pruebas ejecutadas por esta auditoría. La validación de rutas ocurre antes de la
creación/persistencia de propuestas y además existe una barrera contextual en
Workspace Change Manager. La E2E real posterior a D.O.S. 024 fue reproducida con
el entorno y modelo requeridos, alcanzando los estados esperados y preservando
el workspace.

Por tanto, el veredicto final es:

`APPROVED`

