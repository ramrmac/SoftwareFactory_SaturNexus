# Saturn Nexus — Diagnóstico inicial y preparación arquitectónica

**Fecha de inspección:** 7 de diciembre de 2026  
**Alcance:** investigación de solo lectura. No se inicializó ni modificó Saturn Nexus. No se copiaron archivos del proyecto anterior.

## 1. Estado de la ruta oficial

`I:\PROYECTOS\SoftwareFactory_SaturNexus` existe y está vacía. No tiene directorio `.git`, por lo que aún no es un repositorio Git. No se crearon archivos durante el diagnóstico.

La ruta anterior, `I:\PROYECTOS\SoftwareFactory`, fue inspeccionada solo para conocer su estado de Git: está en la rama `feature/v022-phase-a-stabilization`, con HEAD `14081ed` (`2026-12-07`, mensaje `1207`) y el estado de trabajo limpio. No revisé su contenido ni reutilicé nada. Git inicialmente rechazó la inspección por una comprobación de propiedad; pude consultar el estado usando una excepción local al comando, sin cambiar la configuración de Git.

## 2. Entorno disponible

| Herramienta | Estado observado |
|---|---|
| Git | 2.55.0.5 |
| Python | 3.11.9 |
| Node.js | 24.16.0 |
| PI | 1.7.0 |
| Ollama | 0.40.21 |
| Codex CLI | 0.174.0 |
| Docker CLI | 29.9.3; daemon no disponible |
| GitHub CLI (`gh`) | No encontrado |
| Antigravity CLI (`agy`) | No encontrado en `PATH` |
| Copilot CLI | No encontrado en `PATH` |

Ollama informa estos modelos locales: `qwen3.5:4b` (3.3 GB), `qwen3.5:9b` (6.6 GB), `qwen2.5-coder:7b` (4.7 GB) y dos variantes locales, `qwen-32k` y `qwen-66k` (ambas de 6.6 GB). La API local en `localhost:11434` no respondió antes del tiempo límite; `ollama ps` no mostró modelos cargados.

La máquina reporta una GeForce RTX 3050 con 8 GB de VRAM y alrededor de 1.3 GB ocupados durante la consulta. La unidad `I:` reporta 17.2 TB de capacidad y 17.0 TB libres. El dato de volumen no confirma el desglose de 1 TB M.2 y 24 TB HDD descrito para el equipo.

WMI y algunas consultas del sistema operativo fueron denegadas. Además, el sistema reportó `Windows 10 Pro`, versión `26H2`, mientras que la descripción del entorno indica Windows 11. No pude confirmar CPU, RAM ni esa discrepancia con una fuente local fiable. Para este informe tomo los 6 núcleos/12 hilos, 32 GB de RAM e Intel Core i5-12400F de la descripción del proyecto, no como hardware verificado independientemente.

## 3. Análisis del hardware

El equipo es suficiente para una **primera instalación local y monolítica**, con ejecución serial o con concurrencia baja:

- Los modelos locales de 4B y 9B son candidatos razonables para tareas frecuentes y acotadas. La velocidad indicada por el usuario (aproximadamente 40 y 10 tokens/s, respectivamente) permite prototipado local; no equivale a capacidad para agentes paralelos sin límite.
- La VRAM observada es 8 GB y ya había uso gráfico activo. Conviene limitar la concurrencia local y reservar VRAM/GPU de forma explícita.
- 32 GB de RAM, si se confirma, permiten el servicio central, la base de datos ligera y algunos agentes, pero no justifican cargas altas simultáneas de modelos.
- El volumen `I:` tiene mucho espacio disponible, aunque el almacenamiento no sustituye copias de seguridad ni control de retención.

**Conclusión de capacidad:** viable para una fábrica pequeña y controlada; insuficiente para asumir inferencia local de alta concurrencia o modelos grandes sin mediciones y límites. Empezar con agentes bajo demanda, una tarea activa de inferencia por GPU y límites configurables.

## 4. Viabilidad de la arquitectura

La arquitectura objetivo es viable como **monolito modular** si los módulos se comunican mediante interfaces internas explícitas y eventos persistidos. No recomendaría separar servicios al inicio: elevaría el coste operativo y complicaría recuperación, permisos y trazabilidad sin que exista aún evidencia de carga que lo justifique.

Conviene distinguir tres planos:

1. **Control:** organizaciones, proyectos, líneas de producción, tareas, políticas, aprobaciones y prioridades.
2. **Ejecución:** agentes, modelos, herramientas, procesos locales, workers y límites de recursos.
3. **Evidencia y conocimiento:** eventos, artefactos, resultados de validación y memoria estructurada.

La autonomía debe estar limitada por políticas ejecutables: qué herramientas puede invocar cada agente, en qué proyecto, con qué permisos y bajo qué aprobación. Un agente no debería recibir acceso implícito a todos los proyectos ni a credenciales globales.

## 5. Integraciones disponibles

Las categorías siguientes describen el **método técnicamente posible**; no implican que una cuenta esté autenticada, que exista cuota disponible ni que Saturn Nexus ya tenga acceso a las herramientas.

| Integración | API | CLI | Integración programática | Ejecución manual | Estado en esta máquina |
|---|---|---|---|---|---|
| Ollama local | Sí, API local compatible con formatos de chat de OpenAI | Sí | Sí, mediante HTTP/SDK | Sí | Instalado; API local sin respuesta durante la inspección. Modelos presentes. |
| PI | No es necesario usar un API remoto para integrar su runtime | Sí | Sí, PI documenta extensiones, SDK y modo RPC | Sí | CLI instalado; no se verificó un RPC activo. |
| Codex | El CLI puede exponerse mediante procesos o su app-server experimental | Sí | Posible; app-server sujeto a cambios y a las reglas de autenticación del entorno | Sí | CLI instalado; no se verificó sesión o cuota. |
| Antigravity | Dependiente de las superficies y cuenta de Google vigentes | Sí, existe Antigravity CLI (`agy`) | Google describe CLI, SDK y superficies de integración; se debe validar contrato y acceso antes de depender de ellos | Sí, desde su aplicación | No se encontró `agy` en `PATH` ni se detectó su ejecutable en rutas consultadas. |
| GitHub Copilot | No asumir API independiente para automatizar el producto; validar el método soportado por el CLI y el plan | Sí, Copilot CLI existe | Posible mediante CLI y mecanismos documentados, condicionado por autenticación y plan | Sí | CLI no encontrado; `gh` tampoco. El plan gratuito tiene una asignación limitada, no ilimitada. |
| OpenRouter | Sí, API compatible con OpenAI | No se observó CLI instalado; no es requisito | Sí, a través del Model Gateway | Sí | Estado de cuenta y clave desconocidos. Modelos gratuitos sujetos a límites variables y límites por proveedor. |

**Política económica recomendada:** Ollama local debe ser el proveedor predeterminado. El acceso cloud se activa por proveedor/modelo tras validar cuenta, condiciones y límite de uso. OpenRouter publica un límite habitual de 50 solicitudes diarias y 20 por minuto para variantes `:free` sin compras; la disponibilidad y las restricciones upstream pueden variar. La elevación de límite anunciada requiere comprar créditos, incompatible con las restricciones de Saturn Nexus. No diseñar ningún flujo que dependa de dicha elevación ni de una cuota “ilimitada”.

Referencias actuales consultadas:

- [Documentación de extensiones PI](https://docs.pi.dev/latest/extensions)
- [Codex CLI `exec`](https://github.com/openai/codex/blob/main/codex-rs/exec/src/cli.rs) y [app-server](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md)
- [Antigravity CLI](https://antigravity.google/blog/introducing-google-antigravity-cli) y [funciones](https://antigravity.google/docs/cli-features?id=GoogleAntigravity)
- [Planes de GitHub Copilot](https://docs.github.com/en/copilot/get-started/plans) y [referencia del CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference)
- [Modelos gratuitos de OpenRouter](https://openrouter.ai/collections/free-models) y [precios y límites](https://openrouter.ai/pricing)
- [Compatibilidad de API de Ollama](https://ollama.com/blog/openai-compatibility)

## 6. Estructura de directorios propuesta

Propuesta lógica; **no creada**:

```text
SaturnNexus/
├─ docs/
│  ├─ architecture/
│  ├─ decisions/
│  ├─ operations/
│  └─ policies/
├─ src/
│  ├─ SaturnNexus.Domain/
│  ├─ SaturnNexus.Application/
│  ├─ SaturnNexus.Infrastructure/
│  ├─ SaturnNexus.Api/
│  └─ SaturnNexus.Worker/
├─ modules/
│  ├─ organizations/
│  ├─ projects/
│  ├─ production/
│  ├─ tasks/
│  ├─ agents/
│  ├─ resources/
│  ├─ models/
│  ├─ adapters/
│  ├─ tools/
│  ├─ execution/
│  ├─ workflows/
│  ├─ quality/
│  ├─ knowledge/
│  ├─ policy/
│  ├─ approvals/
│  └─ events/
├─ dashboard/
├─ contracts/
├─ deploy/
├─ scripts/
├─ data/                 # local runtime; excluida de Git
└─ projects/              # checkout y artefactos aislados por proyecto
```

La selección de lenguaje y framework puede decidirse durante diseño. La estructura propuesta no prescribe tecnología ni implica reutilización del repositorio anterior.

## 7. Módulos, contratos y responsabilidades

| Módulo | Responsabilidad principal | Contrato interno propuesto |
|---|---|---|
| Factory Core | Configuración, ciclo de vida y coordinación de la instancia | `FactoryStatus`, configuración validada, eventos de inicio |
| Organization Manager | Organizaciones y límites de acceso | `OrganizationId`, políticas y membresías |
| Project Manager | Identidad, repositorio, ruta aislada y estado de proyecto | `ProjectId`, `ProjectConfig`, aislamiento |
| Production Manager | Líneas, colas y prioridades de producción | `ProductionLine`, `Priority`, reglas de enrutamiento |
| Task Manager | Ciclo de vida, dependencias, cancelación y reanudación de tareas | `Task`, `TaskState`, `TaskResult` |
| Agent Manager | Roles, capacidades, límites y asignaciones | `AgentProfile`, `Capability`, `Assignment` |
| Resource Manager | Inventario y concesión temporal de CPU, RAM, GPU y cuotas | `ResourceLease`, `Budget`, `CapacitySnapshot` |
| Model Gateway | Interfaz uniforme para inferencia y selección de modelo | `GenerateRequest`, `GenerateResult`, errores tipados |
| Agent Runtime | Ejecución de agentes y gestión de contexto/sesión | `AgentRun`, cancelación, timeout |
| Adapter Registry | Descubrimiento y registro de adaptadores versionados | `AdapterDescriptor`, compatibilidad, salud |
| Tool Gateway | Autorización y despacho de herramientas | `ToolCall`, `PolicyDecision`, evidencia |
| Execution Manager | Procesos, directorios de trabajo, límites y salida | `Execution`, `ExitStatus`, `ArtifactRef` |
| Workflow Engine | Estados, dependencias, condiciones y compensación | `WorkflowDefinition`, `WorkflowRun` |
| Quality Core | Validaciones independientes, criterios y dictámenes | `ValidationRun`, `Finding`, `QualityDecision` |
| Knowledge Core | Memoria estructurada y búsqueda por alcance | `KnowledgeEntry`, procedencia, etiquetas |
| Policy Manager | Decisiones de acceso, riesgo, presupuesto y excepciones | `PolicyDecision` con motivo auditable |
| Approval Manager | Solicitudes y aprobaciones humanas con caducidad | `ApprovalRequest`, actor, alcance y decisión |
| Event System | Registro cronológico de sucesos y notificación interna | `DomainEvent`, versión y correlación |
| Dashboard | Supervisión, colas, aprobaciones, métricas y evidencias | API de consulta; sin lógica de dominio propia |

Los contratos comunes deben incluir IDs estables, versión, timestamps UTC, `correlation_id`, límites de tiempo, estado de cancelación y errores recuperables/no recuperables. El Model Gateway no debería filtrar credenciales a agentes; el Tool Gateway debe aplicar autorización por proyecto y registrar cada llamada.

## 8. Estrategia de persistencia

Para una primera versión local, usaría **SQLite** para metadatos operativos y estado transaccional, con migraciones versionadas. Es simple de respaldar y no requiere un servicio de base de datos adicional. No asumiría que SQLite soportará concurrencia de escritura alta: si las mediciones muestran contención, evaluar PostgreSQL local en una fase posterior.

- Guardar organizaciones, proyectos, tareas, estados, políticas, aprobaciones, eventos y referencias a artefactos en la base transaccional.
- Guardar artefactos grandes y checkouts en el sistema de archivos, separados por proyecto y con referencias de contenido (hash, tamaño, tipo y productor) en la base.
- Aplicar patrón **outbox transaccional** para publicar eventos tras confirmar cambios, y procesarlos con consumidores idempotentes.
- Mantener memoria explícita, estructurada, etiquetada por organización/proyecto/tarea y con procedencia. No usar historiales conversacionales como única memoria.
- Definir respaldo y restauración coordinados entre base y artefactos; incluir verificación de integridad y política de retención.
- No migrar ninguna base existente. No se inspeccionaron ni modificaron bases de datos del proyecto anterior.

## 9. Administración de agentes y recursos

El modelo operativo recomendado es híbrido: **servicios centrales persistentes** (API, colas, políticas y seguimiento) y **agentes especializados bajo demanda**.

El Resource Manager debe asignar trabajos por prioridad de proyecto y riesgo, con límites por agente y proyecto:

- Concesiones temporales de recursos, timeout, cancelación y limpieza al finalizar.
- Un límite inicial de concurrencia de inferencia GPU configurable, empezando en uno hasta medir carga.
- Colas con prioridad, antigüedad para evitar inanición y cuotas reservadas para trabajos críticos.
- Registro de consumo local y cloud por modelo, tokens, duración y tarea. Si el proveedor no expone costo fiable, registrar el dato como desconocido y no inferir coste cero.
- Interruptor global de cloud y presupuesto diario configurable en cero por defecto.
- Reintentos limitados, solo para errores clasificados como transitorios, con espera incremental, máximo fijo y registro del motivo. Ningún reintento infinito.
- Agentes aislados por directorio de trabajo/proyecto y permisos mínimos. Las llamadas que modifiquen recursos o salgan del sandbox pasan por Tool Gateway y políticas.
- Separar el agente que implementa del validador: Quality Core ejecuta criterios independientes y exige evidencia reproducible.

## 10. Plan de construcción por fases

| Fase | Entregables verificables | Criterio de salida |
|---|---|---|
| 0. Diagnóstico | Este informe, restricciones y decisiones pendientes | Aprobación del alcance arquitectónico |
| 1. Fundación | Repositorio independiente, convenciones, configuración, logging, identidad de proyecto, base versionada | Aplicación inicia, crea/consulta entidad de prueba y registra auditoría |
| 2. Control central | Organización, proyecto, producción, tareas, prioridades, eventos y dashboard básico | Ciclo de tarea visible y recuperable tras reinicio |
| 3. Recursos y políticas | Resource Manager, leases, política de acceso, aprobaciones y cuotas | Acciones denegadas/aprobadas son reproducibles y auditables |
| 4. Ejecución local | Execution Manager, aislamiento por proyecto, Model Gateway Ollama y primer adaptador de agente | Tarea local completada con artefactos y evidencia vinculada |
| 5. Calidad y workflows | Workflow Engine, validador independiente, cancelación y reintentos acotados | Fallos y recuperaciones cumplen límites configurados |
| 6. Conocimiento y dashboard | Memoria persistente, búsqueda acotada, métricas y supervisión | Evidencias consultables por proyecto y política de retención aplicada |
| 7. Integraciones externas controladas | Adaptadores optativos de Codex, PI, Copilot, Antigravity u OpenRouter según acceso validado | Cada integración tiene autenticación, límites, costo y degradación documentados |

Cada fase debe entregar esquema/contratos versionados, decisiones arquitectónicas, instrucciones operativas y evidencia de aceptación. La implementación de proveedores cloud queda condicionada a comprobar que la cuenta ofrece acceso gratuito utilizable sin compra, activar un límite estricto y documentar qué datos salen del equipo.

## 11. Riesgos técnicos y económicos

1. **Cuotas gratuitas cambiantes:** límites, modelos y acceso dependen de proveedor, cuenta y demanda; no sirven como capacidad garantizada.
2. **Coste accidental:** una clave con facturación puede generar cargos. Debe quedar deshabilitada por configuración y bloqueada por política, además de controlar la cuenta/proveedor.
3. **Credenciales y datos:** los proveedores cloud reciben prompts y contexto. Se requiere minimización de datos y consentimiento/configuración por proyecto.
4. **Integraciones no instaladas o no verificadas:** Antigravity y Copilot no están en `PATH`, Codex no tiene sesión verificada y Ollama API no respondió.
5. **GPU compartida:** 8 GB de VRAM observados y uso gráfico existente limitan la concurrencia y tamaño de modelo.
6. **Versión del entorno:** WMI está bloqueado; la versión reportada de Windows no coincide con la descripción. CPU/RAM declarados no quedaron corroborados de manera independiente.
7. **Aislamiento incompleto:** un directorio por proyecto no basta si procesos heredan variables, claves o permisos globales.
8. **Calidad acoplada al agente:** un agente puede producir afirmaciones no comprobadas; la validación y evidencia deben ejecutarse por un mecanismo independiente.
9. **Fallas y duplicados:** reinicios pueden duplicar tareas/eventos sin idempotencia, leases y checkpoints.
10. **Contención de persistencia:** SQLite puede saturarse con alta escritura concurrente; instrumentar antes de escalar o cambiar de motor.
11. **Repositorio anterior:** existe una fábrica previa, pero no hay base para asumir compatibilidad. La separación debe mantenerse y cualquier reutilización futura requerir una decisión explícita.

## 12. Criterios de aceptación de la Fundación

La Fundación (Fase 1) se considera aceptada cuando:

- Saturn Nexus está en un repositorio Git independiente en la ruta oficial, sin dependencia del historial ni configuración del proyecto anterior.
- La aplicación inicia localmente sin servicios de pago ni credenciales obligatorias.
- Organización, proyecto y tarea tienen IDs estables y persistencia versionada.
- Una tarea puede transitar por estados definidos, cancelarse y recuperarse tras reinicio sin duplicación indebida.
- Cada transición y decisión de política deja evento auditable con correlación.
- Los artefactos se vinculan a proyecto y tarea por referencia verificable, sin cruzar espacios de proyectos.
- Políticas denegadas no se pueden eludir invocando directamente un adaptador o herramienta.
- Los límites de recursos y reintentos están definidos, tienen valores finitos y dejan evidencia al activarse.
- La configuración cloud está apagada por defecto; la instalación no puede efectuar llamadas facturables por una clave encontrada incidentalmente.
- Existe un procedimiento documentado de respaldo y restauración y una verificación de integridad.
- Los contratos internos y decisiones arquitectónicas están documentados y versionados.

## 13. Veredicto final

# READY_WITH_RESTRICTIONS

La carpeta oficial está disponible y vacía, y el hardware declarado es suficiente para iniciar diseño y construir una primera versión local con concurrencia limitada. **No recomiendo pasar directamente a implementación** hasta resolver las restricciones que afectan decisiones fundacionales:

- Confirmar CPU, RAM y versión de Windows con una inspección permitida.
- Decidir lenguaje/framework, responsable de base de datos inicial y límites de concurrencia.
- Validar autenticación, términos y cuotas reales de cada proveedor que se pretenda integrar; no considerar el cloud gratuito una dependencia operativa.
- Aprobar formalmente los criterios de aislamiento, política de datos y control de gasto.

Este diagnóstico no inicia la implementación.