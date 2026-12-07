# Fundación 1A — Informe de resolución de rechazo

**Fecha:** 2026-12-07  
**Entrega reevaluada:** [FOUNDATION-1A-IMPLEMENTATION-REPORT.md](FOUNDATION-1A-IMPLEMENTATION-REPORT.md)  
**Resultado:** criterios de ejecución y pruebas del backend verificados en este entorno.

## 1. Problema reportado

El informe original quedó en `REJECTED` porque `pip` no pudo validar la cadena TLS de PyPI. Al faltar FastAPI, Uvicorn, Pydantic Settings, Pytest y HTTPX en el entorno virtual, el backend no se pudo importar, arrancar ni probar.

## 2. Causa y resolución

La evidencia localizó el fallo en la validación TLS de `pip` al descargar dependencias de PyPI, no en el código de la aplicación. Una inspección TLS posterior mostró que Windows validaba el tráfico con `AVG Web/Mail Shield Root`; `curl.exe` de Windows podía consultar PyPI, mientras `pip 24.0` no aceptaba esa cadena.

En la reevaluación de Fundación 1A, la instalación desde `backend/` con el almacén de certificados del sistema terminó correctamente:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" --disable-pip-version-check --use-feature=truststore
```

No se desactivó TLS, no se usó `--trusted-host` y no se modificó la configuración global de `pip`. Como `truststore` no resolvió de forma consistente el problema en el intento posterior de Fundación 1B, se probó otro método: descargar el wheel oficial de pip por el TLS validado por Windows, comprobar su SHA-256 contra metadata autenticada de PyPI e instalarlo localmente sin índice. Tras actualizar pip 24.0 a 26.3, pip pudo consultar el índice de PyPI usando el almacén de confianza de Windows.

## 3. Cambios realizados

- Se instaló el proyecto en modo editable y sus dependencias de ejecución y desarrollo en `backend/.venv` (directorio local ignorado por Git).
- Se añadió [`scripts/bootstrap-pip.ps1`](../../scripts/bootstrap-pip.ps1) para repetir el bootstrap verificado en futuros entornos Windows, además de una [guía reutilizable](../PYTHON-DEPENDENCY-INSTALLATION.md).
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

La reevaluación de Fundación 1A instaló dependencias, inició el backend, verificó el endpoint y pasó las pruebas. El bootstrap actualizado también permitió que pip consultara PyPI sin relajar TLS. Para futuros proyectos Windows, el script conserva este procedimiento; si Windows no puede validar la CA, debe escalarse al administrador de red en lugar de omitir la verificación. El informe original conserva el resultado del primer intento como registro histórico.
