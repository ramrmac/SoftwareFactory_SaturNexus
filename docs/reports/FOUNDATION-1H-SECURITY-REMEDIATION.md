# D.O.S. 014 — Remediación de seguridad Foundation 1H

**Fecha:** 2026-12-07  
**Hallazgo:** H1 — Host header / DNS rebinding  
**Resultado:** remediación implementada y verificada; lista para auditoría independiente. Este resultado no aprueba Foundation 1H.

## Causa raíz

El guard anterior comprobaba que el peer de red fuera loopback, pero aceptaba cualquier encabezado `Host`. Por tanto, una petición desde un peer `127.0.0.1` con `Host: attacker.example` alcanzaba la aplicación. CORS por sí solo no protegía las operaciones mutantes frente a CSRF.

## Protección implementada

- [`security.py`](../../backend/app/api/security.py) añade un middleware común previo al enrutamiento. Requiere un único `Host` sintácticamente válido y acepta solo `127.0.0.1:8000`, `localhost:8000` o `[::1]:8000`. Los hosts externos se rechazan con 403; valores malformados o encabezados duplicados, con 400.
- El mismo middleware restringe el peer de **todas** las rutas HTTP a loopback. Ejecuciones y workspaces conservan además el guard de ruta, que reutiliza las validaciones de peer y host.
- Las solicitudes `POST`, `PUT`, `PATCH` y `DELETE` requieren un `Origin` local explícitamente permitido. Un origen externo, `null`, duplicado o ausente en una operación mutante se rechaza; no se añadió autenticación ficticia ni se habilitó un modo sin Origin. Los orígenes presentes también se validan en solicitudes de lectura.
- `SATURN_CORS_ORIGINS` solo acepta orígenes HTTP(S) cuyos hosts sean `localhost`, `127.0.0.1` o `::1`; no admite dominios externos. CORS permanece como política adicional, no como protección CSRF.
- Se documentaron las autoridades y restricciones en [`README.md`](../../README.md). La configuración observada sirve el API en `127.0.0.1:8000` y Vite en `localhost:5173`.

## Evidencia y pruebas

La demostración equivalente al caso original está en `test_untrusted_or_malformed_host_is_rejected`: el cliente de prueba usa peer `127.0.0.1` y `Host: attacker.example`; la respuesta es 403. La misma prueba cubre puerto no permitido y encabezados malformados. `test_duplicate_host_headers_are_rejected` verifica el rechazo de autoridades duplicadas.

`test_mutating_requests_reject_untrusted_origins` confirma el rechazo de origen externo y `Origin: null`; `test_mutating_request_without_origin_is_rejected` verifica la ausencia de Origin. `test_all_mutating_methods_require_origin` cubre POST, PUT, PATCH y DELETE. `test_loopback_host_and_dashboard_origin_allow_health_requests` confirma GET local y preflight CORS legítimos.

`test_execution_and_workspace_routes_reject_untrusted_hosts` recorre las rutas de ejecución y workspace. Las rutas de detalle de contexto se cubren también por Host no permitido y `test_context_detail_rejects_external_origin_before_lookup` confirma que un Origin externo se rechaza antes de consultar el contexto. Las pruebas API existentes verifican POST legítimos de creación de proyectos, workspaces y contextos; la suite confirma además que las políticas de ejecución 1G siguen funcionando.

Verificación realizada:

- `pytest -q -rs`: **141 passed, 1 skipped**.
- Único skip: `test_workspace_root_symlink_is_rejected`, porque el entorno no permite crear el symlink.
- `npm run build`: aprobado (`tsc -b` y `vite build`).
- No se ejecutó PI/Ollama, no hubo inferencia ni se añadieron dependencias.
- Las pruebas API existentes usan SQLite temporal; no se abrió ni modificó una base real durante esta remediación.

## Archivos de esta remediación

- Modificados: `README.md`; `backend/app/api/routes/executions.py`; `backend/app/core/config.py`; `backend/app/main.py`; pruebas de configuración, health, ejecución, eventos, IA local, proyectos, tareas y workspace.
- Nuevos: `backend/app/api/security.py`; `backend/tests/test_http_security.py`; este informe.
- Sin cambios a migraciones, frontend fuente, bases de datos o al informe original de implementación/auditoría.

## Compatibilidad y límites

El Origin predeterminado de Vite (`http://localhost:5173`) y la API predeterminada (`http://127.0.0.1:8000`) están permitidos; los tests de dashboard/API existentes pasan. El puerto del API y la lista de autoridades Host son deliberadamente fijos; cambiar el puerto requiere una decisión de seguridad y cambio explícito, no una lista de hosts arbitrarios.

Esto protege el servicio local single-user, no proporciona autenticación ni una frontera entre usuarios. Un proceso local puede falsificar `Origin`; el middleware no está diseñado para exposición pública, proxy inverso que reescriba Host, o clientes remotos. El test de symlink continúa omitido por la limitación del entorno; no se cambiaron permisos del sistema.

## Estado Git

- Rama: `main`; HEAD: `d66031a7f2fe5cc2fb68f18c04746e043785a034`.
- No se creó commit ni se hizo push.
- Las modificaciones pendientes de esta remediación se limitan a los archivos enumerados arriba.
- El informe `FOUNDATION-1H-CLOSURE-AUDIT.md`, que ya estaba presente como archivo no rastreado antes de esta remediación, se dejó intacto.
- El build frontend modificó transitoriamente `tsconfig.tsbuildinfo`; se restauró su contenido previo y quedó limpio.

## Cierre

La prueba concreta de DNS rebinding ya no pasa: `Host: attacker.example` es rechazado incluso con peer loopback. Host, Origin y peer se validan independientemente; las mutaciones sin origen confiable no llegan a las rutas. Resultado: **H1 remediado según el alcance del D.O.S. 014**, pendiente de auditoría independiente. No se inició Foundation 1I.
