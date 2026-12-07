# Fundación 1C — Event System

## Diseño

`event_system` valida contratos, asigna identificadores/tiempo de persistencia, y ofrece una interfaz append/query. `SqlAlchemyEventRepository` recibe una `Session` del llamador y participa en su transacción; no crea sesiones ni consulta tablas de otros módulos. Factory Identity usa `EventService.record()` dentro de su propia transacción de Fundación 1B.

La tabla `event_records` contiene el envelope versionado y un JSON validado. `event_id` es UUID; `correlation_id` agrupa eventos relacionados; `causation_id` opcional debe identificar un evento ya persistido. El repositorio valida la causalidad antes de insertar. No hay una FK autorreferencial: SQLite bloquea el downgrade de una tabla poblada con referencias a sí misma, por lo que la validación está en el contrato/repositorio y el event log no ofrece borrado. Eventos se ordenan por `occurred_at`, `recorded_at` y `event_id` para desempatar establemente.

## Inmutabilidad

El repositorio solo tiene `append`, `get` y `query`: no ofrece `update` ni `delete`. Además, triggers SQLite rechazan cualquier `UPDATE` o `DELETE` normal sobre `event_records`. Solo un downgrade Alembic elimina los triggers y la tabla; eso destruye el log de esa instalación y requiere una operación deliberada.

## Eventos admitidos

Además de los eventos de identidad de fábrica (`factory.identity.created`, `factory.initialized`, `factory.identity.updated` y `factory.configuration.changed`), los módulos locales admiten eventos de proyectos, tareas, ejecuciones y workspaces:

- Proyectos: `project.created`, `project.updated`, `project.archived`, `project.restored`.
- Tareas: `task.created`, `task.updated`, `task.status_changed`, `task.completed`, `task.cancelled`.
- Ejecuciones: `execution.authorized`, `execution.started`, `execution.succeeded`, `execution.failed`, `execution.reviewed`, `execution.accepted`, `execution.rejected`.
- Workspaces: `workspace.registered`, `workspace.updated`, `workspace.validated`, `workspace.enabled`, `workspace.disabled`, `workspace.inventory_scanned`, `workspace.context_created`.

Los productores agregan el evento a la misma sesión/transacción que el cambio de dominio relacionado. El evento de creación de contexto incluye sus hashes y rutas relativas, nunca el contenido leído. No existe broker ni publicación asíncrona.

## Consultas e índices

`GET /api/v1/events` admite `event_type`, `source_module`, `correlation_id`, `occurred_from`, `occurred_to`, `limit` (1–100) y `offset` (0–100000). El intervalo temporal requiere timestamps con zona y `occurred_from <= occurred_to`. La respuesta informa `items`, `total`, `limit` y `offset`.

La revisión crea índices cronológicos generales, por tipo, por módulo origen y por correlación. Estos corresponden a los filtros expuestos y al orden estable de lectura. `GET /api/v1/events/{event_id}` recupera un evento individual. No existen rutas HTTP de escritura, edición ni borrado.

La consulta devuelve `503` sin persistencia inicializada; nunca crea SQLite. Errores de base se responden sin filtrar rutas o detalles internos.

Los endpoints HTTP requieren un archivo SQLite existente y migrado. `:memory:` sirve para pruebas aisladas y uso dentro de un objeto `Database` explícitamente compartido, no para la dependencia HTTP por solicitud.

## Validación y privacidad

El envelope exige campos UUID/UTC y `schema_version >= 1`. Tipos se normalizan a minúscula y se limitan al conjunto de Fundación 1C; módulo origen usa `snake_case`. Payload debe ser un objeto JSON de hasta 64 KiB, con claves string, valores serializables y números finitos. Claves estructurales de envelope están reservadas en el nivel raíz. Se rechazan nombres de campos asociados a contraseñas, secretos, API keys, tokens, credenciales, autorización y claves privadas.

La validación detecta claves sensibles, no secretos arbitrarios incrustados en texto libre. Los productores deben evitar y redactar valores confidenciales antes de construir un evento.

## Transacciones y migraciones

La revisión `0002_factory_identity_events` crea ambas tablas, índices y triggers. `0001_initial` de Fundación 1B permanece sin cambios. La inicialización de identidad inserta identidad y eventos con el mismo scope transaccional. Las pruebas de upgrade/downgrade (también con eventos causales persistidos) y todas las pruebas de escritura usan `tmp_path`; no ejecutan migraciones contra la base configurada de desarrollo.
