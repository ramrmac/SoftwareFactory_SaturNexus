# D.O.S. 027 — Foundation 1K Closure Report

## 1. Corrección documental

D.O.S. 026 señaló una discrepancia entre el límite de respuesta y el límite de
contenido de archivo. Se corrigió `FOUNDATION-1K-PARSER-FIX-REPORT.md` y se creó
`FOUNDATION-1K-DOCUMENTATION-CORRECTION.md`.

No se sobrescribieron los informes históricos D.O.S. 023, 025 ni 026.

## 2. `MAX_RESULT_BYTES`

El valor verificado es:

- Constante: `MAX_RESULT_BYTES`.
- Valor: `16,000` bytes (`16_000`).
- Definición: `backend/app/modules/execution_manager/contracts.py`.
- Semántica: bytes UTF-8 de la respuesta completa del agente.
- Uso: `backend/app/modules/development_workflow/service.py`, antes de
  desempaquetar Markdown y ejecutar `json.loads()`.

El valor `256 KiB` corresponde a `MAX_FILE_BYTES` para un archivo propuesto,
no a la respuesta completa.

## 3. Validación explícita de rutas

La inspección confirmó que `StructuredFileChange.relative_path` es un campo
`str` con límites de longitud; Pydantic no garantiza por sí solo que sea una
ruta segura. Foundation 1K invoca `normalize_relative_path()` antes de crear la
propuesta. Esa función rechaza componentes vacíos, `.`, `..`, rutas POSIX
absolutas, rutas Windows/drive y separadores alternativos con traversal. El
parser también rechaza duplicados después de normalizar.

Casos aislados verificados contra `_parse_structured_output()`:

| Entrada | Resultado |
|---|---|
| `src/example.py` | Aceptada |
| `../escape.py` | Rechazada |
| `folder/../../escape.py` | Rechazada |
| `/tmp/escape.py` | Rechazada |
| `C:\\temp\\escape.py` | Rechazada |
| `folder\\..\\..\\escape.py` | Rechazada |
| cadena vacía | Rechazada |
| `src/example.py` y `src\\example.py` duplicadas | Rechazada |

No se modificó el código de producción: los casos ya son rechazados antes de
que Workspace Change Manager pueda persistir una propuesta. La validación
contextual y de contención del Workspace Change Manager permanece vigente como
segunda barrera.

## 4. Archivos modificados en D.O.S. 027

- `backend/tests/test_development_workflow_parser.py` — ocho pruebas aisladas
  de rutas.
- `docs/reports/FOUNDATION-1K-PARSER-FIX-REPORT.md` — aclaración documental del
  límite de respuesta y separación respecto de `256 KiB`.
- `docs/reports/FOUNDATION-1K-DOCUMENTATION-CORRECTION.md` — registro de la
  discrepancia y su corrección.
- `docs/reports/FOUNDATION-1K-CLOSURE-REPORT.md` — este informe.

No se modificaron contratos públicos, migraciones, módulos de workflow,
Workspace Change Manager ni workspaces reales.

## 5. Pruebas focalizadas y regresión

Comando focalizado:

```text
48 passed, 1 warning
```

Incluye las 15 pruebas originales del parser, las ocho pruebas nuevas de rutas,
las pruebas focalizadas de workflow y `test_execution_manager.py`.

Suite completa de backend, ejecutada después de los cambios:

```text
193 passed, 1 skipped, 1 warning
```

La única prueba omitida fue la de symlink de Workspace Manager porque el
entorno no permite crear symlinks. No está relacionada con Foundation 1K.

## 6. E2E real reproducida

Se ejecutó una única prueba E2E real, sin mocks de inferencia, usando recursos
temporales:

- PI: `1.7.0`.
- Ollama: `0.40.21`.
- Modelo: `qwen3.5:4b`, instalado y seleccionado.
- Perfil PI, workspace y SQLite: temporales.
- Herramientas, MCP, skills, extensiones y sesiones persistentes: no habilitados.
- Cloud/fallback: no utilizados.

Evidencia:

- Workflow: `a51b768c-714a-4081-922f-6229667b5c6a`.
- Ejecución: `57397134-658c-4453-90d3-a2fcf76773b1`.
- Propuesta: `789bf9fe-1537-4a03-88af-68e3326f6714`.
- Formato recibido en esta ejecución: JSON directo.
- Resultado SHA-256: `0f8fe53518736112d95f8bf833d498e69b393f5d1f16d7418058457bdbab93b9`.
- Workflow final: `AWAITING_REVIEW`.
- Propuesta final: `PENDING_REVIEW`.
- Escritura directa: `false`.

Hash del archivo original antes y después:

```text
README.md antes:   bd6a6f214764e32de8f01613c9b29968afdbb343b6332541e44bcc25a0f6cad1
README.md después: bd6a6f214764e32de8f01613c9b29968afdbb343b6332541e44bcc25a0f6cad1
```

La propuesta no fue aprobada ni aplicada. El workspace temporal y SQLite fueron
limpiados por el fixture de prueba y la conexión fue cerrada.

## 7. Estado Git

- Rama: `main`.
- HEAD: `e9babec3849738cc54593c934348e1af5facd823`.
- Estado al cierre:

```text
 M backend/tests/test_development_workflow_parser.py
 M docs/reports/FOUNDATION-1K-PARSER-FIX-REPORT.md
?? docs/reports/FOUNDATION-1K-CLOSURE-REPORT.md
?? docs/reports/FOUNDATION-1K-DOCUMENTATION-CORRECTION.md
```

No se realizaron commits ni push.

## 8. Limitaciones pendientes

- Una prueba de symlink permanece `skipped` por limitación del entorno local.
- La inferencia E2E real es no determinista en formato: esta ejecución devolvió
  JSON directo; Markdown JSON continúa cubierto por las pruebas unitarias.
- No se aplicó ni aprobó ninguna propuesta.

## 9. Veredicto

`READY_FOR_FINAL_AUDIT`

