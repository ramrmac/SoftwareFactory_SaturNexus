# Task Manager

## Responsabilidad y limites

Task Manager administra el ciclo de vida y metadatos de tareas, pero no las ejecuta ni las asigna a agentes. Su servicio de dominio no depende de FastAPI. El router convierte HTTP a contratos tipados y traduce errores; el servicio aplica reglas y usa el repositorio dentro de la transaccion compartida de persistencia.

Los identificadores publicos son UUID: `global_task_id` y el UUID propietario `global_project_id`. El PK entero de SQLite es interno. Las consultas bajo un proyecto filtran obligatoriamente por `global_project_id`. La tabla de tareas referencia `projects.global_project_id` mediante FK `ON DELETE RESTRICT`; el motor SQLite habilita `PRAGMA foreign_keys=ON`.

## Capas

- `contracts.py`: estados, prioridades, criterios de aceptacion, comandos, filtros y respuestas.
- `models.py`: tabla SQLAlchemy, restricciones e indices.
- `repository.py`: lecturas, listado acotado e insercion; no ofrece borrado.
- `service.py`: pertenencia a proyecto, transiciones, finalizacion, eventos y limites transaccionales.
- `exceptions.py`: errores del dominio.
- `api/routes/tasks.py`: API HTTP local versionada.

La creacion consulta el proyecto mediante Project Manager. Rechaza UUID inexistentes y proyectos archivados; no consulta ni modifica directamente la tabla de proyectos. La FK protege contra referencias huerfanas si se elimina un proyecto. El estado activo lo valida el servicio Project Manager antes de crear la tarea; la FK por si sola no representa el estado de archivo.

## Estados y transiciones

| Estado actual | Transiciones permitidas |
|---|---|
| `PENDING` | `READY`, `CANCELLED` |
| `READY` | `IN_PROGRESS`, `BLOCKED`, `CANCELLED` |
| `IN_PROGRESS` | `BLOCKED`, `COMPLETED`, `CANCELLED` |
| `BLOCKED` | `READY`, `CANCELLED` |
| `COMPLETED` | Ninguna; terminal |
| `CANCELLED` | Ninguna; terminal |

La creacion comienza en `PENDING`. `started_at` se asigna al entrar por primera vez en `IN_PROGRESS`. Estado no se puede modificar mediante PATCH. Una tarea terminal no admite cambios ordinarios ni reapertura. Cancelacion y finalizacion registran sus marcas temporales y producen un evento de cambio de estado mas el evento terminal correspondiente.

## Prioridad y filtros

`P0`, `P1`, `P2` y `P3` representan importancia. La prioridad no reserva recursos ni planifica ejecucion. El listado por proyecto acepta filtros opcionales por estado y prioridad, con pagina limitada a 100 y orden estable por fecha de creacion descendente y UUID.

## Criterios y finalizacion

Los criterios se almacenan como una lista JSON de objetos con `criterion_id` y `description`, con identificadores unicos y maximo 50 criterios. Una tarea solo se puede completar desde `IN_PROGRESS`, debe tener al menos un criterio, recibir `completion_summary` no vacio y `acceptance_criteria_satisfied=true` de forma explicita.

La declaracion se persiste como `completion_declaration.declared_by="requester"`, con confirmacion y fecha UTC. Es una declaracion del solicitante. No implica validacion independiente, evidencia tecnica ni que un agente haya ejecutado correctamente la tarea; Validator y Evidence Manager no existen en esta fase.

## Eventos y atomicidad

Productor: `task_manager`, envelope Event V1.

- `task.created`: identidad, proyecto, estado y prioridad inicial.
- `task.updated`: campos modificados y prioridad.
- `task.status_changed`: estado anterior/nuevo e identidad de tarea/proyecto.
- `task.completed`: transicion terminal e identificacion `requester_declaration`.
- `task.cancelled`: transicion terminal.

Las operaciones relacionadas comparten transaccion con sus eventos. Finalizar y cancelar producen `task.status_changed` y el evento terminal con el mismo correlation ID. Un fallo en cualquiera de las escrituras revierte el cambio de tarea y los eventos de esa operacion. Se conserva causation ID solo cuando referencia un evento existente conforme al contrato Event V1.

## Persistencia y API

Alembic `0004_task_registry` crea la tabla, checks de estado/prioridad/finalizacion, FK al UUID publico del proyecto e indices por proyecto/fecha y proyecto/estado/prioridad/fecha. Su downgrade elimina la tabla y todos los datos de tareas.

Endpoints:

- `POST /api/v1/projects/{global_project_id}/tasks`
- `GET /api/v1/projects/{global_project_id}/tasks`
- `GET /api/v1/tasks/{global_task_id}`
- `PATCH /api/v1/tasks/{global_task_id}`
- `POST /api/v1/tasks/{global_task_id}/transition`
- `POST /api/v1/tasks/{global_task_id}/complete`
- `POST /api/v1/tasks/{global_task_id}/cancel`

La API es local, sin autenticacion multiusuario ni permisos por organizacion. No hay ejecucion, asignacion, dependencias entre tareas, concurrencia avanzada ni reintentos automaticos.
