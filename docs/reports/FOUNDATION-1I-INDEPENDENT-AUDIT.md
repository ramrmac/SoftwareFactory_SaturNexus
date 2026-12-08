# Auditoría independiente — Foundation 1I

**Proyecto:** Saturn Nexus  
**Fundación:** 1I — Agent Manager  
**Modo:** Solo lectura  
**Fecha:** 2026-12-07  
**Veredicto:** `BLOCKED`

## 1. Resumen

Agent Manager cuenta con registro, perfiles, capacidades, selección determinista, rutas HTTP protegidas y persistencia versionada. Las pruebas focalizadas de Agent Manager y seguridad HTTP pasan. Sin embargo, la autorización puede omitir la validación del Agent Manager y hay inconsistencias entre los perfiles registrados y el modelo que realmente ejecuta la integración. Además, la validación de configuración no puede garantizar la ausencia de secretos en sus valores. Estos hallazgos impiden aprobar la fase.

## 2. Integridad inicial

- **Repositorio:** `I:\PROYECTOS\SoftwareFactory_SaturNexus`
- **Rama:** `main`
- **HEAD:** `9b28f1e948ebd3514cd22c2ae3c47ab0f887bec5`
- **Estado Git:** cambios modificados y archivos no rastreados de Foundation 1I y 1H. Entre ellos, `frontend/tsconfig.tsbuildinfo` está modificado.
- **Informe de implementación:** presente, pero afirma que el estado inicial y final era limpio; el estado observado en esta auditoría no es limpio.
- **D.O.S. 016:** no se encontró su contenido en el repositorio. La comparación se limita a los criterios del D.O.S. 017 y a las afirmaciones del informe de implementación.
- No se hicieron cambios de código, commits, inferencias ni operaciones sobre bases reales.

## 3. Hallazgos prioritarios

### ALTO — La autorización puede omitir Agent Manager

`AuthorizationRequest.agent_id` es opcional. `Orchestrator.authorize` llama a `_verify_authorized_agent` solamente si se proporciona un ID. Sin él, pasa la petición a `ExecutionManager.authorize`, que conserva la ruta histórica de ejecución y sus controles de tarea y disponibilidad local, pero no exige la política de Agent Manager. Por tanto, se puede autorizar por esa ruta aunque el agente registrado esté deshabilitado.

Evidencia: `backend/app/modules/orchestrator/service.py:53-60`, `backend/app/modules/execution_manager/contracts.py:28-34`.

### ALTO — La validación de configuración no garantiza ausencia de secretos

El filtro inspecciona nombres de claves, pero no los valores. `AgentProfileConfig.notes` admite texto libre; la configuración del perfil se persiste y se devuelve en la respuesta del perfil. Asimismo, `AgentCreate.config_json` permite diccionarios cuyos valores pueden contener credenciales. Esto no demuestra que haya secretos almacenados actualmente, pero el control no puede garantizar que estén ausentes ni impedir que una ruta de respuesta los exponga.

Evidencia: `backend/app/modules/agent_manager/contracts.py:98-106`, `backend/app/modules/agent_manager/service.py:67-95`, `backend/app/modules/agent_manager/contracts.py` (`AgentProfileResponse`, `AgentResponse`).

### MEDIO — El perfil no determina necesariamente el modelo ejecutado

La autorización comprueba estado, validez, proveedor, adaptador, modo y capacidad. No verifica que `profile.model_id` sea el modelo de la ejecución. `ExecutionManager` obtiene el modelo del adaptador local. Un agente puede presentarse y seleccionarse con un modelo distinto del que realmente se ejecuta.

Evidencia: `backend/app/modules/orchestrator/service.py:62-82`, `backend/app/modules/agent_manager/service.py:67-95`.

### MEDIO — La selección ignora `task_type`

El contrato y el dashboard aceptan un tipo de tarea, pero la evaluación del candidato no lo compara con un tipo soportado ni con el tipo del agente. Una solicitud con un tipo no implementado podría recibir un candidato `TEXT_ONLY`. La selección no ejecuta inferencia ni autoriza, pero su propuesta puede ser incorrecta.

Evidencia: `backend/app/modules/agent_manager/contracts.py:353-374`, `backend/app/modules/agent_manager/selection.py:132-175`.

### MEDIO — No hay vínculo persistente entre propuesta y autorización

La selección es una propuesta independiente. La autorización valida el `agent_id` recibido, pero no comprueba que sea el candidato propuesto anteriormente. Si se envía un agente distinto, se valida ese agente individualmente, pero no se contrasta con una propuesta previa ni con sus requisitos.

Evidencia: `backend/app/modules/orchestrator/service.py:45-60`.

## 4. Evidencia por área

| Área | Resultado | Evidencia |
|---|---|---|
| Registro | **PASS parcial** | UUID y slug únicos; inicialización explícita e idempotente de `pi-ollama-local`; registros nuevos deshabilitados por defecto; no existe eliminación de agentes en el servicio. |
| Transacciones y eventos | **PASS** | Registro y evento se escriben usando la sesión transaccional compartida. Los seis tipos requeridos están permitidos y los payloads observados no incorporan la configuración del perfil. |
| Capacidades | **PASS parcial** | Una capacidad es ejecutable solo si está disponible, implementada y el agente está `ENABLED`. Las capacidades peligrosas listadas se rechazan en el servicio. |
| Perfiles | **FAIL parcial** | `extra="forbid"` rige para el esquema estricto y se validan nombres de claves. No garantiza ausencia de secretos dentro de valores ni verifica que el modelo esté instalado o vinculado al adaptador. |
| Selección | **FAIL parcial** | Orden determinista por slug y UUID; descarta perfiles inválidos, estados deshabilitados, proveedores/adaptadores no implementados y capacidades incompatibles. No ejecuta inferencia ni usa fallback cloud. Ignora `task_type` y no vincula candidato con autorización. |
| Policy Manager | **FAIL** | Se puede omitir `agent_id` y seguir la ruta de autorización de 1G, sin comprobación de estado o perfil de Agent Manager. Con ID, el servicio rechaza agente inexistente, deshabilitado, inválido o sin `TEXT_ONLY` ejecutable. |
| Migración 0007 | **PASS por inspección y prueba** | `down_revision = "0006_workspace_context"`; tres tablas, claves únicas, claves foráneas, checks, índices y downgrade. No aparecen modificaciones a las migraciones 0001–0006 en el estado Git. |
| Event System | **PASS por inspección y prueba focalizada** | Los seis eventos están declarados. Se escriben dentro de la sesión de negocio. La inicialización repetida devuelve el agente existente y evita otro evento de registro. |
| Seguridad HTTP | **PASS** | Middleware común verifica peer loopback, Host y Origin. Las rutas de agentes incluyen además la dependencia local de peer y Host. |
| Dashboard | **PASS parcial** | Consume la API, muestra estado, perfil, capacidades y evaluación; ofrece inicialización, habilitación y deshabilitación. No ofrece controles de política. Su evaluación de compatibilidad hereda que el backend ignora `task_type`. |
| Importación | **PASS según prueba** | La prueba existente comprueba que importar Agent Manager y su router no crea la base de datos. |

El registro inicial por inicializador es `pi-ollama-local`. La API permite registrar otros agentes locales compatibles; no se observó otro ejecutor presembrado.

## 5. Migración y persistencia

La migración `backend/migrations/versions/0007_agent_registry.py` depende de `0006_workspace_context`. Crea `agents`, `agent_profiles` y `agent_capabilities`, con unicidad de UUID/slug, claves foráneas hacia `agents.global_agent_id`, checks e índices; su downgrade elimina las tres tablas. La prueba focalizada aplicó upgrade y downgrade en SQLite temporal. No se modificaron los archivos de migración 0001–0006.

## 6. Pruebas ejecutadas

Comandos ejecutados desde el entorno virtual del backend:

- `.venv\Scripts\python.exe -m pytest tests/test_agent_manager.py -q` — **8 passed**, una advertencia deprecatoria de Starlette/httpx. Incluye migración y SQLite temporal.
- `.venv\Scripts\python.exe -m pytest tests/test_http_security.py -q` — **33 passed**, una advertencia deprecatoria de Starlette/httpx.

El Python global no tenía Alembic disponible y no pudo recolectar el primer intento; las pruebas se completaron después con el entorno virtual existente. No se ejecutaron la suite completa, build frontend ni inferencias PI/Ollama. El informe de implementación afirma que la suite completa tuvo `149 passed, 1 skipped` y que el frontend compiló; esos resultados no fueron repetidos en esta auditoría.

Las pruebas existentes no cubren expresamente la autorización sin `agent_id`, el desacuerdo entre candidato y agente autorizado, ni credenciales embebidas como valores de configuración.

## 7. Alcance de seguridad observado

- API limitada a peer loopback, Host local y Origin confiable en operaciones mutantes.
- No se observó endpoint de selección que ejecute inferencia.
- No se observó fallback cloud en Agent Manager.
- La ejecución sigue usando el adaptador local de Foundation 1G.
- La ruta de autorización sin `agent_id` no está ligada al estado del registro de agentes.
- La validación de claves sensibles no inspecciona valores textuales.
- No se realizaron inferencias ni se accedió a bases reales.

## 8. Criterios frente al D.O.S. 017

| Criterio | Estado |
|---|---|
| Rama, HEAD y cambios pendientes inspeccionados | PASS |
| UUID, slug, estados y registro inicial idempotente | PASS |
| Sin escrituras por importación | PASS |
| Perfil estricto y claves sensibles rechazadas | PASS parcial |
| Ausencia garantizada de credenciales persistidas/expuestas | FAIL |
| Capacidades implementadas separadas de ejecutables | PASS |
| Selección determinista, sin inferencia ni cloud fallback | PASS |
| Selección valida todos los requisitos, incluido `task_type` | FAIL |
| Agente deshabilitado no puede autorizarse por ninguna ruta | FAIL |
| Proveedor/adaptador y capacidad se verifican con `agent_id` | PASS |
| Agente autorizado queda ligado al candidato propuesto | FAIL / no implementado |
| Migración 0007 y downgrade temporal | PASS |
| Seis eventos compatibles y transaccionales | PASS por inspección y pruebas focalizadas |
| Seguridad HTTP de rutas nuevas | PASS |
| Dashboard usa API real y no cambia políticas | PASS |
| Suite completa y build verificados independientemente | NOT VERIFIED |
| Comparación completa con texto del D.O.S. 016 | NOT VERIFIED; el documento no estaba disponible en el repositorio |

## 9. Decisión recomendada

No aprobar Foundation 1I todavía. La revisión arquitectónica debería exigir evidencia de que Agent Manager es obligatorio al autorizar, de que el perfil identifica el modelo realmente ejecutado, de que las credenciales no se pueden guardar y exponer mediante configuración, y de que el selector valida `task_type`. También conviene cubrir estos caminos con pruebas específicas.

**No iniciar Foundation 1J.**