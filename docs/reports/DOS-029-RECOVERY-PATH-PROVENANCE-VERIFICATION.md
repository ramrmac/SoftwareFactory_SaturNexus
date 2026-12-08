# D.O.S. 029 — Recovery Path & Provenance Verification

**Proyecto:** Saturn Nexus  
**Execution:** `1c7d16ff-2bca-43ef-939a-d5451a3b2935`  
**Workflow:** `7ce0b74e-ae15-4613-bde6-faaa3ae782ca`  
**Task:** `9f6f1c2f-25e1-4e2e-a3ea-b313d662adbe`  
**Workspace:** `b5de99af-33ba-4a2f-93aa-fdb8bf1db7ec`  
**Tipo:** Auditoría exclusivamente de lectura

## 1. Endpoint y contrato de propuestas

Existe un endpoint público para crear propuestas:

```http
POST /api/v1/workspaces/{workspace_id}/change-proposals
```

Contrato:

```json
{
  "global_project_id": "UUID",
  "global_workspace_id": "UUID",
  "title": "string",
  "summary": "string",
  "operations": [
    {
      "operation_type": "CREATE",
      "relative_path": "src/example.ts",
      "proposed_content": "..."
    }
  ]
}
```

El endpoint exige loopback, Host local y Origin confiable. El servicio responsable es `WorkspaceChangeManager.propose_changes(...)`.

## 2. Validaciones del servicio

La propuesta valida:

- Workspace activo, válido y perteneciente al proyecto.
- Rutas relativas normalizadas.
- Rechazo de traversal, rutas absolutas y escapes.
- Symlinks y reparse points.
- Operaciones duplicadas.
- Colisiones de `CREATE`.
- Existencia obligatoria para `UPDATE`.
- Contenido UTF-8 sin bytes nulos.
- Máximo 20 archivos.
- Máximo 256 KiB por archivo.
- Máximo 1 MiB por propuesta.
- SHA-256 de cada contenido.
- Diff y artefactos de evidencia.
- Persistencia en estado `PENDING_REVIEW`.

Crear una propuesta no modifica los archivos del workspace.

## 3. Asociación con la ejecución original

No existe un campo `execution_id` en:

- `WorkspaceChangeProposalCreate`.
- `WorkspaceChangeProposalRecord`.
- `WorkspaceChangeOperationRecord`.
- `WorkspaceChangeReviewRecord`.

El modelo de workflow sí contiene `global_change_id`, pero para el workflow recuperado:

- Está en `null`.
- Sólo se establece después de que `propose_changes()` termina correctamente.
- No existe un servicio público para actualizarlo posteriormente.
- El workflow está en estado terminal `FAILED`.

El header `X-Correlation-ID` puede asociarse a eventos, pero no se persiste como provenance de la propuesta ni contiene automáticamente el `execution_id`.

Por tanto, no existe una asociación durable y verificable entre una propuesta nueva y esta ejecución usando únicamente el esquema actual.

## 4. Diagnóstico del hash nulo

El `result_sha256: null` corresponde al registro de `development_workflows`, no a la evidencia de ejecución.

El flujo actual es:

1. Se ejecuta la inferencia.
2. Se calcula `result_sha256`.
3. Se llama a `WorkspaceChangeManager.propose_changes()`.
4. Sólo si la propuesta se crea correctamente se actualiza el workflow con `result_sha256`.
5. La propuesta falló al validar el directorio padre `src`.
6. `_fail_workflow()` conserva el error y el estado `FAILED`, pero no guarda el hash en el workflow.

Por eso:

```text
development_workflows.result_sha256 = null
```

La evidencia de ejecución sí contiene el hash verificado:

```text
8a1c71e6d5f8986271735b65e5027eba33b9d038eb97eb80fccfa357db8d5b9e
```

`ExecutionResponse` no tiene un campo superior `result_sha256`; el hash se devuelve dentro de `response.evidence.result_sha256`.

## 5. Verificación soportada del hash

El mecanismo soportado es:

```http
GET /api/v1/executions/1c7d16ff-2bca-43ef-939a-d5451a3b2935
```

`ExecutionManager.get_execution()` ejecuta `_validate_integrity()`, que verifica:

- Resultado no vacío.
- Tamaño máximo.
- IDs de ejecución y tarea.
- Provider y modelo.
- Estado de evidencia.
- Checks de validación.
- Contexto asociado.
- SHA-256 recalculado contra `result_text`.

## 6. Procedimiento mínimo de recuperación

Sin ejecutar una nueva inferencia:

1. Recuperar la ejecución mediante `GET /api/v1/executions/{id}`.
2. Verificar `status = AWAITING_REVIEW`.
3. Verificar `evidence.validation_passed = true`.
4. Verificar `evidence.result_sha256`.
5. Recalcular o validar el JSON estructurado con el parser existente.
6. Corregir los ocho contenidos en memoria, sin escribir TaxCalculator.
7. Validar criterios, paths, tamaños, UTF-8 y ausencia de duplicados.
8. Construir `WorkspaceChangeProposalCreate`.
9. Enviar el payload al endpoint de Workspace Change Manager.
10. Registrar externamente la relación entre execution, hashes y propuesta.
11. Mantener revisión humana y aplicación explícita.

El paso de creación de propuesta no fue ejecutado durante esta auditoría.

## 7. Validación previa de los ocho archivos corregidos

Antes de crear la propuesta deben comprobarse:

- `package.json`: JSON válido, `@vitejs/plugin-react` declarado y scripts coherentes.
- `index.html`: título `TaxCalculator` y entry point `/src/main.tsx`.
- `tsconfig.json`: `moduleResolution: "bundler"`, `strict` y `noEmit`.
- `vite.config.ts`: importación válida del plugin React.
- `src/vite-env.d.ts`: declaraciones Vite válidas, sin `declare global` inválido.
- `src/main.tsx`: `createRoot` como export nombrado y sin imports no utilizados.
- `src/App.tsx`: sin `useState` ni interfaces no utilizadas.
- `src/styles.css`: selectores `.tax-calculator h1` corregidos.

Además:

- Todos los paths deben ser `CREATE`.
- No debe incluirse `README.md`.
- Ningún archivo destino debe existir en el workspace.
- Deben validarse hashes individuales y hash de propuesta.
- Debe conservarse un manifest de correcciones frente al resultado original.

## 8. Opciones de provenance

### Opción existente, limitada

Reutilizar el endpoint actual y preservar la relación mediante:

- `summary`.
- `title`.
- `X-Correlation-ID`.
- Informe operativo externo.

Esto permite trazabilidad humana, pero no una asociación relacional fuerte en la base de datos.

### Opción robusta

Implementar posteriormente una capacidad específica con provenance de primera clase:

- `source_execution_id`.
- `source_result_sha256`.
- `source_context_sha256`.
- Manifest de transformación.
- Asociación directa con el workflow original.

Esto requeriría cambios de contrato, modelo y posiblemente migración. No se implementó.

## 9. Recomendación

Para este caso puntual:

- Reutilizar el parser, contrato y Workspace Change Manager existentes.
- Generar una propuesta derivada sólo después de validar y corregir el resultado en memoria.
- Mantener la provenance mediante un registro externo hasta disponer de soporte nativo.
- No modificar el workflow `FAILED` ni la ejecución original.

A medio plazo, implementar una capacidad específica de recuperación con provenance persistente.

## 10. Confirmaciones

- No se invocó PI.
- No se invocó Ollama.
- No se ejecutaron inferencias.
- No se creó ninguna propuesta.
- No se aplicaron cambios.
- No se modificó código.
- No se modificó TaxCalculator ni `README.md`.
- No se modificó la base de datos.
- No se crearon migraciones.
- No se realizaron commits ni push.

## 11. Conclusión

El endpoint existente permite crear una propuesta derivada, pero no existe una asociación nativa entre `execution_id` y `global_change_id`. La recuperación es viable mediante validación previa, transformación determinista y provenance externa; una solución durable requeriría una capacidad específica de recuperación y trazabilidad persistente.
