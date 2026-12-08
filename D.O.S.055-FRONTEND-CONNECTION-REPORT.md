# D.O.S.055 — Reporte de Conexión Frontend–Backend

**Proyecto:** Saturn Nexus  
**Fecha:** 2026-12-08  
**Veredicto:** `APPROVED_WITH_RESTRICTIONS`

## 1. Cambio realizado

Se modificó exclusivamente `frontend/src/services/api.ts`.

Cambio aplicado:

```typescript
const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8080').replace(/\/$/, '')
```

La variable `VITE_API_BASE_URL` conserva prioridad sobre el valor predeterminado. No se modificó el mecanismo `fetch`, los tipos, los componentes ni el backend.

## 2. Archivos

| Archivo | Cambio |
|---|---|
| `frontend/src/services/api.ts` | Puerto predeterminado cambiado de `8000` a `8080` |
| `D.O.S.055-FRONTEND-CONNECTION-REPORT.md` | Este reporte |

No se modificaron SQLite, Alembic, TaxCalculator ni documentación histórica.

## 3. Pruebas ejecutadas

### Build

Comando ejecutado desde `frontend`:

```powershell
npm.cmd run build
```

Resultado real:

```text
> tsc -b && vite build
vite v5.4.21 building for production...
✓ 37 modules transformed.
✓ built in 427ms
```

TypeScript y Vite terminaron correctamente.

### Backend y health

Se inició FastAPI con:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Consulta real:

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8080/api/v1/health
```

Resultado:

```text
HTTP=200
BODY={"status":"ok","service":"Saturn Nexus API","version":"0.1.0"}
```

### Servidor Vite

El intento en el puerto convencional `5173` falló por una restricción del entorno:

```text
Error: listen EACCES: permission denied 127.0.0.1:5173
```

Se utilizó el puerto alternativo `5174`, sin instalar dependencias:

```powershell
npm.cmd run dev -- --host 127.0.0.1 --port 5174
```

Vite inició correctamente:

```text
VITE v5.4.21 ready
Local: http://127.0.0.1:5174/
```

La página respondió `HTTP 200`. El módulo servido `/src/services/api.ts` confirmó:

```text
SOURCE_HAS_8080=True
SOURCE_HAS_8000=False
```

Esto demuestra que el cliente servido utiliza el puerto 8080 por defecto y que el backend responde en ese destino.

## 4. Limitaciones

- No se dispuso de navegador automatizado; no se afirma una comprobación visual de la interfaz.
- No se verificó mediante interacción de navegador la ausencia de errores visuales de conexión.
- El puerto 5173 no pudo utilizarse por permisos del entorno; Vite fue validado en 5174.
- Se detuvieron los procesos temporales de FastAPI y Vite al finalizar; ambos puertos quedaron libres.

## 5. Git y alcance

```text
Rama: main
Estado relevante:
 M frontend/src/services/api.ts
?? D.O.S.054-FRONTEND-AUDIT.md
?? D.O.S.055-FRONTEND-CONNECTION-REPORT.md
```

No se hicieron commits ni push. El reporte D.O.S.054 ya existente se conservó.

## 6. Veredicto

`APPROVED_WITH_RESTRICTIONS`

El puerto predeterminado apunta ahora a `127.0.0.1:8080`, la sobrescritura mediante `VITE_API_BASE_URL` permanece disponible, el build pasa y el cliente servido se comunica con el health endpoint real. La restricción se limita a la falta de navegador automatizado y al uso de `5174` debido a permisos del entorno.
