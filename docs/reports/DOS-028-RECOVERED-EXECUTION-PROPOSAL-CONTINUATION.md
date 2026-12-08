# D.O.S. 028 — Recovered Execution Proposal Continuation

**Proyecto:** Saturn Nexus  
**Piloto:** TaxCalculator T1  
**Fecha:** 2026-12-08  
**Tipo:** Investigación técnica y validación de resultado recuperado  
**Prioridad:** P1

## 1. Diagnóstico

La continuación desde `execution_id` es técnicamente posible, pero Saturn Nexus no dispone actualmente de un servicio ni endpoint dedicado para convertir una ejecución persistida en una propuesta de Workspace Change Manager.

Existen estos mecanismos separados:

- `GET /api/v1/executions/{execution_id}` para recuperar el resultado.
- `WorkspaceChangeManager.propose_changes(...)` para crear propuestas.
- `DevelopmentWorkflowService._parse_structured_output(...)` para validar el JSON estructurado.

No existe una operación soportada que conecte directamente:

```text
execution_id -> propuesta de cambios
```

El workflow normal siempre inicia una nueva selección, autorización e inferencia.

La continuación actual requeriría recuperar el resultado, validarlo y construir manualmente un `WorkspaceChangeProposalCreate`. Esa propuesta no conservaría formalmente `execution_id`, `result_sha256` ni `context_sha256`, salvo mediante correlación externa.

## 2. Resultado recuperado

- Execution ID: `1c7d16ff-2bca-43ef-939a-d5451a3b2935`
- Workflow ID: `7ce0b74e-ea15-4613-bde6-faaa3ae782ca`
- Task ID: `9f6f1c2f-25e1-4e2e-a3ea-b313d662adbe`
- Workspace ID: `b5de99af-33ba-4a2f-93aa-fdb8bf1db7ec`
- Estado de ejecución: `AWAITING_REVIEW`
- Estado del workflow: `FAILED`
- Operaciones recuperadas: 8 `CREATE`

El workspace TaxCalculator contiene actualmente únicamente `README.md`; los ocho archivos no fueron aplicados.

## 3. Validación de los criterios T1

El resultado persistido contiene exactamente los ocho paths esperados:

| Archivo | Resultado |
|---|---|
| `package.json` | JSON válido; React/Vite declarados |
| `index.html` | Contiene título y entry point |
| `tsconfig.json` | Usa `moduleResolution: "bundler"` y `noEmit: true` |
| `vite.config.ts` | Configura React y Vite |
| `src/vite-env.d.ts` | Presente, pero con declaraciones inválidas |
| `src/main.tsx` | Monta `App`, pero usa importación problemática |
| `src/App.tsx` | Contiene el placeholder, pero tiene símbolos no usados |
| `src/styles.css` | Contiene estilos base, pero tiene selectores incorrectos |

Los paths coinciden con los ocho criterios de aceptación almacenados en la tarea.

## 4. Defectos confirmados

### 4.1 Dependencias y scripts

- `package.json` no declara `@vitejs/plugin-react`, aunque `vite.config.ts` lo importa.
- El script `lint` usa ESLint, pero ESLint no está declarado como dependencia.
- La versión `0.0.1` no coincide con la convención `0.1.0`; no es un incumplimiento explícito del criterio T1.
- El script `build` no incluye `--noEmit`, pero esto no es un defecto funcional porque `tsconfig.json` ya establece `noEmit: true`.

### 4.2 TypeScript y React

- `src/vite-env.d.ts` usa `declare global` en un archivo que no es un módulo externo.
- El mismo archivo contiene declaraciones de módulos dentro de `declare global`, estructura inválida para las declaraciones esperadas de Vite.
- `src/main.tsx` usa `import ReactDOM from 'react-dom/client'`, pero las declaraciones instaladas exponen `createRoot` como export nombrado y no como export default.
- `src/App.tsx` importa `useState` sin utilizarlo.
- `TaxCalculatorDashboardProps` está declarado pero no utilizado.

### 4.3 CSS

`src/styles.css` contiene:

```css
tax-calculator h1
```

cuando debería utilizar:

```css
.tax-calculator h1
```

El mismo error aparece en el selector dentro del media query.

## 5. Estrategia recomendada

Sin ejecutar una nueva inferencia:

1. Recuperar la ejecución mediante `GET /api/v1/executions/{execution_id}`.
2. Verificar estado, evidencia, hash del resultado y vínculos con task, workspace y context.
3. Parsear el JSON con el mismo validador estructural del workflow.
4. Comparar los paths con los criterios originales.
5. Aplicar una transformación determinista y documentada para corregir los defectos.
6. Crear una propuesta de Workspace Change Manager con el contenido corregido.
7. Conservar la trazabilidad original mediante:
   - `execution_id`
   - SHA-256 original
   - SHA-256 del contexto
   - hash del contenido corregido
   - lista de correcciones aplicadas
8. Mantener revisión humana y aplicación explícita.

La ejecución original debe permanecer inmutable. Las correcciones deben representarse como una derivación trazable y no como una modificación del resultado recuperado.

## 6. Mejoras de producto recomendadas

Para soportar formalmente esta continuación sería necesario incorporar un servicio específico de recuperación que:

- Acepte `execution_id`.
- Revalide la evidencia antes de generar una propuesta.
- Reutilice el parser estructural existente.
- Verifique task, workspace, contexto y criterios.
- Registre la relación entre ejecución original y propuesta derivada.
- Mantenga la revisión humana obligatoria.

La implementación de ese servicio queda fuera de esta investigación.

## 7. Confirmaciones

- No se invocó PI.
- No se invocó Ollama.
- No se ejecutó ninguna inferencia.
- No se inició otro Development Workflow.
- No se creó ninguna propuesta.
- No se aplicaron cambios.
- No se modificó Saturn Nexus.
- No se modificó TaxCalculator ni `README.md`.
- No se modificó la base de datos.
- No se realizaron commits ni push.

## 8. Conclusión

El resultado recuperado es íntegro y contiene los ocho archivos previstos, pero presenta defectos técnicos que deben corregirse antes de generar una propuesta revisable. La continuación sin nueva inferencia es viable mediante una transformación determinista, aunque actualmente no existe un mecanismo de primera clase que preserve automáticamente toda la provenance entre la ejecución y la propuesta.
