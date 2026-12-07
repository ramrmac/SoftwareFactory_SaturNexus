# D.O.S. 013 — Auditoría de cierre Foundation 1H

**Fecha:** 2026-12-07  
**Veredicto:** `BLOCKED`  
**Alcance:** auditoría de solo lectura. No se modificaron código, pruebas, migraciones, bases de datos ni el informe de implementación. Este informe es el único archivo nuevo de la auditoría.

## 1. Hallazgo bloqueante

### H1 — La protección loopback no valida el encabezado Host

**Severidad:** HIGH  
**Confianza:** 8/10  
**Evidencia:** [`require_loopback_client`](../../backend/app/api/routes/executions.py#L40-L46) acepta por dirección IP del peer; las rutas de workspace, incluida la consulta de contenido, usan esta dependencia ([`workspaces.py`](../../backend/app/api/routes/workspaces.py#L257-L265)). [`main.py`](../../backend/app/main.py#L28-L34) configura CORS, pero no una validación de hosts permitidos.

Una revisión directa invocó la comprobación con peer `127.0.0.1` y `Host: attacker.example`; la solicitud fue aceptada. Un sitio que use DNS rebinding podría, bajo las condiciones del navegador, alcanzar la API local como solicitud de mismo origen. Esto puede exponer contextos guardados y también invocar rutas que cambian estado; las confirmaciones booleanas de la API no autentican al usuario. Las protecciones de navegador para acceso a red privada pueden impedir algunos casos, pero no sustituyen la validación del servidor.

No se demostró acceso TCP remoto directo ni un bypass de traversal o del vínculo de contexto a una ejecución. El riesgo sí contradice la garantía de acceso local indicada por el D.O.S. y bloquea `APPROVED`. La corrección futura debe validar `Host` contra autoridades loopback permitidas y añadir protección adecuada de origen/CSRF a las operaciones mutantes. No se implementó en esta auditoría.

## 2. Contexto y aislamiento

- La creación valida que workspace, tarea y proyecto correspondan y que la tarea esté `READY` en un proyecto activo ([`authorize_workspace_read`](../../backend/app/modules/policy_manager/service.py#L41-L56)).
- La ruta normal de ejecución verifica que el contexto esté ligado a la misma ejecución y tarea; se cubre en `test_context_for_execution_is_linked_to_human_review_evidence` y `test_execution_cannot_use_context_from_another_execution`.
- **Distinción importante:** `GET /api/v1/workspace-contexts/{context_id}` recupera el contenido por UUID, sin autorización del proyecto o tarea solicitante ([ruta](../../backend/app/api/routes/workspaces.py#L257-L265), [servicio](../../backend/app/modules/workspace_manager/service.py#L544-L560)). Por lo tanto, la vinculación impide usar el contexto en la ejecución de otra tarea, pero el endpoint de detalle no impone aislamiento por tarea/proyecto a quien ya conoce el ID. Esto concuerda con el modelo documentado de un solo usuario sin autenticación, pero no constituye una frontera de confidencialidad entre proyectos. El hallazgo H1 hace esa limitación relevante frente a un origen web atacante.
- El texto seleccionado se persiste en `WorkspaceContextRecord.files_json` ([modelo](../../backend/app/modules/workspace_manager/models.py#L70-L117)). La lectura recalcula el hash del manifiesto serializado y el tamaño agregado ([servicio](../../backend/app/modules/workspace_manager/service.py#L735-L758)). El SHA-256 por archivo se calcula sobre los bytes leídos; esos bytes originales no se retienen para volver a calcularlo al recuperar. Los hashes no están autenticados: detectan alteraciones respecto al digest persistido, pero no protegen contra quien pueda editar la base y recalcular los hashes.
- La lista de contextos de una tarea devuelve resúmenes sin contenido; el detalle devuelve los archivos. `test_workspace_api_registers_reads_and_returns_redacted_context_history` comprueba esa diferencia.
- Los eventos almacenan rutas, hashes y tamaños, no contenido. La revisión no encontró registro del texto de archivo en payloads de eventos ni en los logs de inferencia. El contenido sí se expone deliberadamente por la API de detalle.

## 3. Revisión de controles

| Criterio | Resultado | Evidencia |
|---|---|---|
| Traversal y rutas absolutas | PASS | `normalize_relative_path` rechaza `..`, componentes vacíos, rutas absolutas, dos puntos y nombres inválidos ([`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L118-L138)). |
| UNC/red y raíz | PASS por inspección | `validate_workspace_root` limita las raíces Windows a rutas locales de unidad y canonicaliza la raíz ([`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L176-L200)). |
| Symlinks/reparse points | PASS por inspección; prueba de sistema omitida | Se comprueban atributos de reparse point al abrir raíz/directorios/archivos y las lecturas no siguen enlaces ([`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L203-L247), [`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L516-L547)). `test_workspace_root_symlink_is_rejected` se omitió porque el entorno no permitió crear el enlace. Una junction de Windows en una carpeta temporal normalmente permite probar el reparse point sin cambiar privilegios; alternativamente, se puede simular el atributo con un mock, que no verifica el comportamiento real del sistema de archivos. Ninguna alternativa se ejecutó en esta auditoría. |
| TOCTOU y contención | PASS por inspección; carrera no probada | Se revalida la raíz antes de inventario/lectura; Windows mantiene handles, verifica canonicalización/contención y revalida componentes, POSIX usa descriptores relativos y `O_NOFOLLOW` ([`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L290-L305), [`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L516-L547), [`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L573-L626), [`service.py`](../../backend/app/modules/workspace_manager/service.py#L657-L690)). No se ejecutó prueba de mutación concurrente. |
| Límites y exclusiones | PASS | Límites máximos/default en [`contracts.py`](../../backend/app/modules/workspace_manager/contracts.py#L12-L23); inventario con deadline de 2 segundos en [`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L327-L355); archivos sensibles, directorios excluidos y extensiones permitidas en [`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L141-L173); el ensamblado restringe número de archivos y bytes en [`service.py`](../../backend/app/modules/workspace_manager/service.py#L595-L655). Pruebas: `test_workspace_inventory_and_reads_exclude_secrets_links_and_oversized_files` y `test_workspace_path_and_context_limits_are_enforced`. |
| Binarios/codificaciones | PASS por inspección | Rechazo de NUL/controles y decodificación estricta UTF-8/UTF-16 con BOM en [`filesystem.py`](../../backend/app/modules/workspace_manager/filesystem.py#L629-L657). |
| Escritura en workspace | PASS por inspección | Las aperturas de archivos son solo lectura; no se encontraron operaciones de escritura sobre la raíz declarada. Las escrituras del servicio son de configuración/contexto en SQLite, no en el workspace. |
| Autorización y vínculo contexto/ejecución | PASS para flujo de ejecución | Se verifica autorización no consumida/vigente y tarea coincidente al crear contexto y se vuelve a verificar al ejecutar ([`orchestrator.py`](../../backend/app/modules/orchestrator/service.py#L54-L75), [`service.py`](../../backend/app/modules/workspace_manager/service.py#L437-L459), [`service.py`](../../backend/app/modules/execution_manager/service.py#L163-L203)). Pruebas de vínculo arriba citadas. La descripción de tarea permanece ligada por hash en la autorización de 1G. |
| PI, prompts, herramientas y proveedor | PASS por inspección | Prompt fijo marca tarea/contexto como datos no confiables ([`pi.py`](../../backend/app/infrastructure/ai/pi.py#L329-L362)); invocación deshabilita tools, extensiones, MCP, skills y context files, opera offline y sin shell ([`pi.py`](../../backend/app/infrastructure/ai/pi.py#L193-L227)); configuración de proveedor restringe Ollama a loopback ([`config.py`](../../backend/app/infrastructure/ai/config.py#L11-L44)). No se ejecutó inferencia. |
| Revisión y evidencia | PASS como control de flujo local | La revisión requiere ejecución esperando revisión y evidencia válida ([`execution_manager/service.py`](../../backend/app/modules/execution_manager/service.py#L412-L460)); solo ACCEPT completa la tarea y REJECT la bloquea. Reviewer identity permanece explícitamente no autenticada, consistente con single-user, pero vulnerable al acceso local/origen descrito en H1. |
| API y dashboard | BLOCKED por H1 | Las rutas de workspace usan el guard loopback ([`workspaces.py`](../../backend/app/api/routes/workspaces.py#L66-L278)); el dashboard ofrece registro, validación, inventario, selección y confirmación de lectura ([`WorkspaceDashboard.tsx`](../../frontend/src/components/WorkspaceDashboard.tsx#L160-L169), [`WorkspaceDashboard.tsx`](../../frontend/src/components/WorkspaceDashboard.tsx#L289-L319), [`WorkspaceDashboard.tsx`](../../frontend/src/components/WorkspaceDashboard.tsx#L360-L435)). La garantía de loopback no cubre DNS rebinding. |
| Migración/relaciones | PASS por fuente y evidencia histórica; atomicidad de fallo no demostrada independientemente | `0006` crea tablas y restricciones/FKs, añade el par de evidencia ID/hash y revierte en downgrade ([migración](../../backend/migrations/versions/0006_workspace_context.py#L15-L149)). Las revisiones 0001–0005 tienen blobs idénticos al commit padre esperado. Las pruebas históricas registradas incluyen `test_workspace_migration_adds_context_evidence_without_touching_older_schema` y `test_task_migration_upgrade_and_downgrade_are_temporary`; no se ejecutaron migraciones durante esta auditoría. La evidencia de que todo upgrade/downgrade funciona proviene de esas pruebas, no de una ejecución nueva. |

## 4. Pruebas existentes

Se usó la evidencia de la implementación; no se repitieron pruebas ni inferencias. El informe de implementación registra `104 passed, 1 skipped`, `npm run build` aprobado y migración 0006 probada con SQLite temporal. El caso omitido es el fixture de symlink. Esta auditoría no abrió bases SQLite ni lanzó PI/Ollama. La atomicidad de la escritura de contexto y evento está estructurada en la misma sesión/transacción, pero no se verificó aquí con una prueba de fallo inyectado.

## 5. Integridad Git y archivos

- Rama actual: `main`.
- HEAD auditado: `d66031a7f2fe5cc2fb68f18c04746e043785a034`; su padre es exactamente el HEAD esperado `cf9b7ada99220c7717afdfab7887c9c2327c00a7`.
- Working tree: limpio; sin archivos modificados o no rastreados.
- El commit actual contiene 36 rutas, todas relacionadas con Foundation 1H, incluyendo la actualización de la prueba de versión de migración. No se identificaron cambios de otras fundaciones en ese commit.
- Migraciones 0001–0005: blobs idénticos entre el padre esperado y HEAD.
- El escaneo de archivos del repositorio no encontró bases SQLite ni archivos temporales coincidentes.
- El informe de implementación dice que los cambios seguían sin commit; esa sección refleja el estado previo al commit actual y ya no describe el estado Git de esta auditoría. No se modificó ese informe.
- No se creó commit durante la auditoría.

## 6. Cierre

`BLOCKED`: H1 demuestra que la comprobación actual no garantiza acceso exclusivamente local frente a solicitudes de navegador con DNS rebinding. El bloqueo afecta la protección de contextos y operaciones locales pese a que las restricciones de workspace y el vínculo tarea/ejecución funcionan en el flujo normal. No se hicieron correcciones por el mandato de solo lectura. No se inició Foundation 1I.

## 7. D.O.S. 015 — Auditoría independiente de cierre (2026-12-07)

**HEAD auditado:** `d66031a7f2fe5cc2fb68f18c04746e043785a034`  
**Veredicto:** `APPROVED`

Esta sección agrega la auditoría posterior sin reemplazar las conclusiones históricas de D.O.S. 013. El veredicto anterior `BLOCKED` reflejaba el código previo a la remediación H1; el estado auditado ahora incluye los cambios pendientes del D.O.S. 014.

### Resultado H1, Host y Origin

Una revisión independiente de seguridad no encontró vulnerabilidades en la remediación examinada y concluyó que los controles HTTP solicitados están demostrados. El middleware de [`security.py`](../../backend/app/api/security.py) se registra en la aplicación antes del enrutamiento en [`main.py`](../../backend/app/main.py). Aplica la validación al nivel común de las rutas HTTP; no se identificó un router que la omita.

La reproducción con peer `127.0.0.1` y `Host: attacker.example` devuelve **403**. En verificaciones con `TestClient`, los hosts locales `127.0.0.1:8000`, `localhost:8000` y `[::1]:8000` devuelven 200 para health; `LOCALHOST:8000` también se acepta por normalización de mayúsculas. Host duplicado devuelve 400, Host con sintaxis malformada devuelve 400 y puerto no permitido se rechaza. La autoridad se valida por valor recibido, sin confiar en `X-Forwarded-Host`.

Las operaciones mutantes requieren Origin confiable: los métodos POST, PUT, PATCH y DELETE sin Origin devuelven 403; origen externo y `null` se rechazan; Origin duplicado devuelve 400. Los GET locales y el preflight CORS legítimo funcionan. El GET de detalle de contexto se rechaza antes de consultar datos cuando Host u Origin no están permitidos. CORS es una capa adicional y no el control CSRF.

Las pruebas relevantes son `test_untrusted_or_malformed_host_is_rejected`, `test_duplicate_host_headers_are_rejected`, `test_mutating_requests_reject_untrusted_origins`, `test_mutating_request_without_origin_is_rejected`, `test_all_mutating_methods_require_origin`, `test_loopback_host_and_dashboard_origin_allow_health_requests`, `test_execution_and_workspace_routes_reject_untrusted_hosts` y `test_context_detail_rejects_external_origin_before_lookup` en [`test_http_security.py`](../../backend/tests/test_http_security.py). Las pruebas existentes de API cubren además POST locales funcionales.

### Rutas, regresiones, dashboard y migraciones

La inspección independiente confirma que peer, Host y Origin se comprueban antes del despacho a rutas y que no existe fallback permisivo. El control de peer también se aplica globalmente. La matriz nueva cubre las rutas de ejecución y workspace; la protección global cubre health, proyectos, tareas, eventos e IA local. Se conserva el guard de ruta adicional para ejecución y workspace.

La suite completa registrada tras la remediación fue **141 passed, 1 skipped**. El único skip es `test_workspace_root_symlink_is_rejected`, debido a que el entorno Windows no permite crear el symlink; no se cambiaron permisos. El control de reparse points sigue demostrado por inspección y las demás pruebas de workspace, contexto y vínculo tarea/ejecución pasan. El build `npm run build` pasó tras la remediación; no se repitió porque no hubo cambios posteriores de frontend.

Los valores predeterminados son coherentes: dashboard Vite en `localhost:5173`, API en `127.0.0.1:8000`; CORS configurable rechaza dominios externos. No se añadieron dependencias, no se ejecutó inferencia PI/Ollama y no se cambió la funcionalidad de las fundaciones anteriores. Las migraciones 0001–0006 no tienen diff; la prueba temporal de upgrade/downgrade 0006 está cubierta por `test_workspace_migration_adds_context_evidence_without_touching_older_schema`.

### Integridad y limitaciones

- Rama `main`; HEAD coincide con el base esperado. No se creó commit.
- Los cambios de código y pruebas pendientes corresponden al D.O.S. 014. El informe de implementación está intacto (SHA-256 observado: `E6B319D600BCEC6D8DDD0F263B976C12D6B2DDEBDC8E61C090D42666C7D36FE6`).
- El informe D.O.S. 013 ya existía como no rastreado antes de esta sección: creado/modificado el 2026-12-07 14:46:36, longitud inicial 11 910 bytes y SHA-256 inicial `8F04D6FC3C913F9B993BAADB83399F2427D504880EBCB926ABCDD5212B8A3BC6`. Se inspeccionó su contenido y se preservaron las seis secciones originales; esta sección se añadió al final por autorización expresa.
- El informe de remediación D.O.S. 014 permanece intacto (SHA-256: `016E45B800F144501E0492AF3A78967B4AD50AC6D4F781F4C676BF499FC8641E`).
- No se encontraron archivos de base de datos ni temporales con extensiones SQLite/DB/TMP en el repositorio; `data/` contiene solo sus `.gitkeep`.
- Las rutas de detalle de contexto no implementan autenticación ni separación de confidencialidad entre tareas/proyectos para usuarios locales que ya conocen el UUID. Es una limitación single-user documentada, no un bypass de Host/Origin ni una capacidad multiusuario.
- No se añadió autenticación, exposición pública ni soporte para proxy que reescriba Host. Un proceso local puede falsificar Origin; el servicio sigue siendo local-only.

### Decisión de cierre

`APPROVED`: H1 quedó remediado; las autoridades y orígenes permitidos son explícitos, las solicitudes externas o mutantes sin Origin confiable se rechazan antes del negocio, y la suite, las rutas afectadas y la compatibilidad del dashboard están demostradas. El skip de symlink es una limitación de ejecución del entorno, no evidencia de un fallo del control revisado. Foundation 1H puede cerrarse; no se inició Foundation 1I.
