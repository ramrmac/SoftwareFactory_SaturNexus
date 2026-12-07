# Fundación 1A — Informe de resolución de rechazo

**Fecha:** 2026-12-07  
**Entrega reevaluada:** [FOUNDATION-1A-IMPLEMENTATION-REPORT.md](FOUNDATION-1A-IMPLEMENTATION-REPORT.md)  
**Resultado:** criterios de ejecución y pruebas del backend verificados en este entorno.

## 1. Problema reportado

El informe original quedó en `REJECTED` porque `pip` no pudo validar la cadena TLS de PyPI. Al faltar FastAPI, Uvicorn, Pydantic Settings, Pytest y HTTPX en el entorno virtual, el backend no se pudo importar, arrancar ni probar.

## 2. Causa y resolución

La aplicación y sus dependencias declaradas no eran la causa del rechazo. El bloqueo estaba en la confianza de certificados que usaba `pip` al conectarse a PyPI. La instalación se reintentó desde `backend/` usando el almacén de certificados del sistema:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" --disable-pip-version-check --use-feature=truststore
```

La instalación finalizó correctamente. No se desactivó TLS, no se usó `--trusted-host` y no se modificó la configuración global de `pip`.

## 3. Cambios realizados

- Se instaló el proyecto en modo editable y sus dependencias de ejecución y desarrollo en `backend/.venv` (directorio local ignorado por Git).
- Se añadió en el [README](../../README.md) un procedimiento opcional para Windows cuando `pip` falla con `CERTIFICATE_VERIFY_FAILED`; se indica explícitamente mantener la validación TLS.
- No fue necesario modificar la implementación de la API ni del frontend: las pruebas existentes y la petición HTTP real verificaron el comportamiento esperado.

## 4. Validación posterior

| Comprobación | Resultado |
|---|---|
| Instalación backend con `--use-feature=truststore` | **PASS** |
| Pruebas backend (`python -m pytest`) | **PASS** — 2 pruebas aprobadas |
| Inicio de Uvicorn y petición HTTP a `/api/v1/health` | **PASS** — HTTP 200 y JSON coincidente con el contrato |
| Build frontend (`npm --prefix frontend run build`) | **PASS** |
| Validación TLS desactivada | **NO** — permaneció activa |

Pytest muestra una advertencia de deprecación de Starlette sobre la integración de `TestClient` con HTTPX; no falla ninguna prueba. La advertencia no impide la ejecución verificada.

## 5. Reevaluación

La causa que bloqueaba la aceptación original quedó resuelta en este entorno: se instalaron las dependencias, el backend arrancó, el endpoint respondió y las pruebas pasaron. El informe original conserva el veredicto `REJECTED` como registro histórico de la ejecución que no pudo completar las verificaciones; este documento registra la resolución posterior.
