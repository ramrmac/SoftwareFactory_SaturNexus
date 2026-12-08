# DOS-054 — Diagnóstico de codificación en propuesta TaxCalculator T1

## 1. Alcance y veredicto

Auditoría de solo lectura realizada sobre Saturn Nexus, la ejecución persistida y los artefactos de la propuesta `f83a15da-e638-4d55-8a18-fbfbdaffd44e`.

**Veredicto:** no se encontró corrupción UTF-8 persistida en los ocho contenidos de la propuesta ni en el resultado original de PI+Ollama. El texto observado como `AplicaciÃ³n` es compatible con una lectura de bytes UTF-8 usando una codificación ANSI/Windows-1252 (mojibake) en la capa cliente o de visualización. La propuesta está en `PENDING_REVIEW` y no fue aplicada.

Se encontró una diferencia real entre el resultado original y la propuesta: `src/App.tsx` fue reconstruido determinísticamente y no es idéntico al archivo contenido en la ejecución original. Esa diferencia es de contenido funcional, no de codificación.

## 2. Restricciones respetadas

- No se ejecutó PI, Ollama, ningún workflow ni inferencia.
- No se crearon, revisaron ni aplicaron propuestas.
- No se modificó TaxCalculator ni su `README.md`.
- No se modificó la base de datos ni código de producción.
- No se instalaron dependencias, ni se hicieron commits o push.
- La única escritura realizada fue este informe solicitado.

## 3. Evidencia consultada

### Persistencia

Base consultada en modo SQLite `mode=ro`:

`data/database/saturn_nexus.sqlite3`

Registros inspeccionados:

- `workspace_change_proposals`: propuesta `f83a15da-e638-4d55-8a18-fbfbdaffd44e`.
- `workspace_change_operations`: ocho operaciones `CREATE` y sus hashes.
- `executions`: ejecución `1c7d16ff-2bca-43ef-939a-d5451a3b2935`.
- `development_workflows`: workflow `7ce0b74e-ea15-4613-bde6-faaa3ae782ca`.
- `event_records`: evento `workspace.change.proposed`, correlacionado con la ejecución original.

Estado persistido de la propuesta:

- Estado: `PENDING_REVIEW`.
- Archivos: 8.
- `proposal_sha256`: `aa9c781a57a88c16796b640bcc2ce4abf0a99683d9a4f762aaec6f6ff8fce7ca`.
- `total_proposed_bytes`: 2637.
- `applied_at`: `null`.

Estado persistido de la ejecución original:

- Estado: `AWAITING_REVIEW` en Execution Manager.
- Resultado: presente, 6118 caracteres.
- `result_sha256`: `8a1c71e6d5f8986271735b65e5027eba33b9d038eb97eb80fccfa357db8d5b9e`.
- El workflow original permanece `FAILED` porque falló después de la inferencia, al intentar crear la propuesta por la ausencia de `src`.

### Artefactos

Se leyeron los `*_proposed.txt` y `*_diff.patch` de:

`data/database/change_evidence/f83a15da-e638-4d55-8a18-fbfbdaffd44e/ops/`

Para cada archivo se verificó:

- El hash SHA-256 de los bytes coincide con `workspace_change_operations.proposed_sha256`.
- La decodificación UTF-8 es válida.
- No aparecen bytes de reemplazo UTF-8 (`EF BF BD`).
- No aparecen secuencias típicas de doble decodificación, como `C3 82` para el prefijo de `Ã`.

## 4. Comparación de `src/App.tsx`

### Resultado original persistido

El contenido de `src/App.tsx` extraído del JSON de `executions.result_text` contiene:

```text
Aplicación para cálculo de impuestos sobre importes.
Iniciando aplicación en construcción...
```

Su SHA-256 como texto UTF-8 es:

`7ab41bf6fdee7e4551767532900ec197e53027c63467aa477ab74d11effa3f72`

No contiene `Ã`, `Â` ni `U+FFFD`.

### Contenido de la propuesta

El artefacto de propuesta contiene:

```text
Aplicación para el cálculo de impuestos sobre importes.
La estructura inicial de la aplicación está lista.
```

Sus bytes tienen SHA-256:

`b12171b3081c5ce67935c9c524cb51b58ab9464838ed3e589c7d5c591f8b2b2f`

El hash coincide exactamente con el registro de la operación. Tampoco contiene `Ã`, `Â` ni `U+FFFD`.

Conclusión: la evidencia en disco no reproduce el texto corrupto descrito. La diferencia entre ambos contenidos es una corrección/reconstrucción de contenido realizada antes de registrar la propuesta, no una transformación de bytes UTF-8 durante la persistencia.

## 5. Recorrido técnico del texto

1. `PiCli.run_text_task()` captura stdout como bytes y lo decodifica explícitamente con `utf-8`, usando `errors="replace"`.
2. `extract_development_proposal_result()` elimina únicamente el marcador final permitido y valida tamaño/estructura superficial; no repara ni recodifica caracteres.
3. `LocalAiIntegrationService` conserva el resultado como `str`.
4. `DevelopmentWorkflowService` parsea el JSON con `json.loads()` y valida `proposed_content` con Pydantic. Después calcula `result_sha256` sobre `exec_result.result.encode("utf-8")`.
5. `WorkspaceChangeManager.propose_changes()` convierte cada contenido a bytes con `op.proposed_content.encode("utf-8")`, calcula el hash y escribe el artefacto con `write_bytes()`.
6. El diff se persiste y se recupera con `write_text(..., encoding="utf-8")` y `read_text(..., encoding="utf-8")`.
7. Las rutas API devuelven modelos FastAPI/Pydantic; no hay una decodificación ANSI intencional en esos endpoints.

No existe en este recorrido una operación que convierta UTF-8 a Latin-1/Windows-1252 ni una segunda codificación del contenido de los archivos.

## 6. Diagnóstico diferencial

### Modelo

No demostrado y no compatible con la evidencia persistida disponible para esta propuesta: el resultado original contiene `á`, `ó` e `í` válidos. El modelo pudo haber generado otra versión de contenido, pero no generó la secuencia `Ã³` en el resultado almacenado.

### Doble codificación o decodificación dentro de Saturn Nexus

Descartada para los contenidos inspeccionados. Los bytes de ejecución y de los artefactos son UTF-8 válidos, los hashes son estables y no hay `U+FFFD` ni prefijos `C3 82`.

### PowerShell o cliente de inspección

Es la hipótesis compatible con el síntoma visual. En Windows PowerShell 5.1, leer un archivo UTF-8 sin especificar `-Encoding UTF8`, o interpretar una respuesta UTF-8 con la página de códigos ANSI, puede mostrar `AplicaciÃ³n` aunque los bytes sean correctos. La prueba decisiva aquí es que la lectura binaria y la decodificación explícita UTF-8 producen `Aplicación`.

No se dispone de una transcripción del comando exacto que mostró el diff, por lo que no se atribuye de manera absoluta a una línea concreta de PowerShell.

### Serialización y persistencia

Descartadas como causa de la corrupción de los ocho archivos. Los ocho hashes registrados coinciden con sus artefactos y ninguno contiene marcadores de mojibake. La propuesta mantiene integridad de bytes.

La única anomalía relacionada con texto que se observó fue una representación de consola de algunos caracteres durante la inspección automatizada; la inspección Unicode/bytes mostró los caracteres correctos. No se encontró `U+FFFD` persistido en el resumen de la propuesta.

## 7. Alcance potencial

El defecto de visualización puede afectar cualquier endpoint, archivo de evidencia o diff que contenga caracteres no ASCII cuando se consuma con un cliente que elija ANSI en lugar de UTF-8. No es un defecto limitado a `src/App.tsx`.

Si el problema se reproduce en un cliente distinto, debe capturarse la respuesta HTTP en bytes y compararse con una decodificación explícita UTF-8 antes de cambiar Saturn Nexus. La presencia persistida de `Ã`, `Â` o `U+FFFD` sería evidencia de un defecto distinto y no se observó en esta auditoría.

## 8. Corrección mínima y segura propuesta

1. Mantener sin cambios el resultado original y sus hashes.
2. En PowerShell, leer artefactos con `Get-Content -Encoding UTF8` o, para una comprobación inequívoca, usar `[IO.File]::ReadAllBytes()` y `[Text.Encoding]::UTF8.GetString(...)`.
3. Para respuestas HTTP, usar un cliente que respete `Content-Type: application/json` y UTF-8, o decodificar explícitamente `response.Content`/bytes como UTF-8.
4. Añadir una prueba de regresión que recorra `áéíóúñ`, valide el JSON, cree una propuesta temporal y compare bytes/hash entre entrada y artefacto.
5. No introducir una reparación automática de cadenas con heurísticas como reemplazar `Ã` por `á`: podría alterar texto legítimo y destruir trazabilidad. Si en el futuro se detecta mojibake persistido, debe rechazarse el resultado y conservarse la evidencia original para revisión.

No se recomienda modificar el pipeline de PI/Ollama ni la persistencia actual con la evidencia disponible.

## 9. Resultado final

La corrupción descrita no está presente en la propuesta persistida ni en el resultado de ejecución consultado. El hallazgo reproducible es una posible decodificación incorrecta en la capa de lectura/visualización del cliente, especialmente PowerShell, mientras que la ruta interna de Saturn Nexus conserva UTF-8 y hashes coherentes.

La propuesta continúa pendiente de revisión humana. Esta auditoría no autoriza su revisión ni aplicación.
