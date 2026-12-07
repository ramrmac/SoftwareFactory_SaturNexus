# Project Contract V1

## Identidad y campos

La identidad pública es `global_project_id` (UUID). `id`, clave interna de SQLite, nunca se expone. Las respuestas incluyen:

| Campo | Regla |
|---|---|
| `global_project_id` | UUID asignado al crear; inmutable. |
| `name` | 1–160 caracteres después de recortar espacios; no vacío. |
| `slug` | 1–80 caracteres canónicos ASCII en minúsculas, con guiones; único. Si se omite al crear se deriva del nombre. |
| `description` | Opcional, máximo 4000 caracteres; se recorta y puede limpiarse con `null`. |
| `root_path` | Opcional, máximo 1024; ruta absoluta de la plataforma en uso. Solo metadato; puede limpiarse con `null`. |
| `status` | `ACTIVE` o `ARCHIVED`. |
| `created_at`, `updated_at` | Instantes UTC. |
| `archived_at` | Instante UTC cuando está archivado; `null` cuando activo. |

Los cuerpos rechazan campos adicionales. `PATCH` requiere al menos un campo permitido; nombre y slug no pueden ser `null`. No se aceptan UUID, estado ni fechas de control en las entradas de actualización.

## Operaciones

1. `POST /api/v1/projects` registra un proyecto activo y asigna identidad global.
2. `GET /api/v1/projects/{global_project_id}` consulta por UUID global.
3. `GET /api/v1/projects` lista con `status` opcional y paginación limitada. Orden estable: creación descendente y UUID ascendente.
4. `PATCH /api/v1/projects/{global_project_id}` cambia metadatos permitidos solo en estado activo.
5. `POST .../{global_project_id}/archive` archiva sin borrar.
6. `POST .../{global_project_id}/restore` devuelve el mismo registro a activo.

Respuestas de error: `404` UUID inexistente, `409` slug duplicado o transición/edición incompatible con el estado, `422` entrada inválida y `503` persistencia no disponible. Los detalles no exponen rutas de base de datos.

## Eventos y atomicidad

Se utiliza el envelope V1 de Event System, con `source_module=project_manager`, correlación y schema version existentes. Tipos: `project.created`, `project.updated`, `project.archived`, `project.restored`. Payload mínimo incluye `global_project_id`; cambios pueden incluir nombres de campos modificados, nunca el valor de `root_path`. Escritura del proyecto y evento comparten sesión/transacción; un fallo al insertar el evento revierte el cambio de proyecto.

## Aislamiento futuro

Task Manager, Agent Manager, Execution Manager y Knowledge Core deberán enlazar registros por `global_project_id`, nunca por el PK local. Solo el Project Manager administra la tabla de proyectos y sus transiciones. El contrato no implica que esos módulos estén implementados.
