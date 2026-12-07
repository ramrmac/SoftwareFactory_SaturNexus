# Task Contract V1

## Identidad y campos

`global_task_id` es el UUID publico, inmutable y generado al crear. Cada tarea requiere `global_project_id`, que debe identificar un proyecto registrado. El ID entero local no se expone. Respuestas incluyen titulo, descripcion, estado, prioridad, fechas, criterios JSON, resumen de finalizacion y declaracion de confirmacion cuando existan.

La entrada de creacion requiere titulo no vacio (maximo 200 caracteres). Prioridad admite `P0`, `P1`, `P2`, `P3` y por defecto es `P2`. `due_at` debe incluir zona horaria y se normaliza a UTC. Criterios son una lista de 0 a 50 objetos `{ "criterion_id": "...", "description": "..." }`; IDs son unicos sin distinguir mayusculas y descripciones no vacias. No se admiten campos adicionales.

PATCH admite solamente titulo, descripcion, prioridad, vencimiento y criterios. No admite UUID, proyecto ni estado. Null limpia descripcion o vencimiento; no puede anular titulo, prioridad o criterios. Tareas `COMPLETED` y `CANCELLED` no aceptan modificaciones ordinarias.

## Estados

Estados: `PENDING`, `READY`, `IN_PROGRESS`, `BLOCKED`, `COMPLETED`, `CANCELLED`.

| Desde | Hacia |
|---|---|
| PENDING | READY, CANCELLED |
| READY | IN_PROGRESS, BLOCKED, CANCELLED |
| IN_PROGRESS | BLOCKED, COMPLETED, CANCELLED |
| BLOCKED | READY, CANCELLED |
| COMPLETED | ninguno |
| CANCELLED | ninguno |

La API de transicion usa el servicio y no permite marcar `COMPLETED`; se debe usar la operacion de finalizacion. Cancelar utiliza la misma matriz controlada. No hay reapertura.

## Finalizacion declarativa

`POST /api/v1/tasks/{global_task_id}/complete` requiere un `completion_summary` no vacio y `acceptance_criteria_satisfied: true`. Solo se admite desde `IN_PROGRESS` y cuando existe al menos un criterio almacenado. La base persiste `completion_declaration` con `declared_by: "requester"`, la confirmacion y `declared_at` UTC.

Esta declaracion acredita unicamente que el solicitante afirmo cumplir los criterios. No es validacion independiente, evidencia de ejecucion ni prueba de exito de un agente. El resumen se persiste en la tarea; no se replica en el payload del evento.

## Eventos

Tipos admitidos por Event V1: `task.created`, `task.updated`, `task.status_changed`, `task.completed`, `task.cancelled`. Todos identifican `global_task_id` y `global_project_id`; los cambios de estado identifican estado anterior/nuevo y prioridad. Correlation ID se propaga dentro de una operacion; causation ID es opcional y, si se usa, debe apuntar a un evento persistido.

Los eventos y cambios de tarea comparten transaccion. Finalizacion y cancelacion emiten `task.status_changed` y su evento terminal. Un error de persistencia revierte la operacion completa.

## API y errores

Rutas: `POST/GET /api/v1/projects/{global_project_id}/tasks`, `GET/PATCH /api/v1/tasks/{global_task_id}`, y `POST` a `/transition`, `/complete` y `/cancel` bajo el UUID de tarea.

404 indica proyecto/tarea inexistente; 409 indica conflicto de estado/proyecto; 422 indica entrada invalida; 503 indica almacenamiento no disponible. Listado pagina hasta 100 y filtra por `status` y `priority`.

## Integridad y aislamiento

La FK SQLite apunta a `projects.global_project_id` con `ON DELETE RESTRICT`. Consultas anidadas siempre filtran por el UUID de proyecto. Solo Task Manager administra la tabla de tareas; Project Manager conserva propiedad sobre su tabla. No existe autenticacion multiusuario.
