# Project Manager

## Responsabilidad

`Project Manager` es el propietario canónico del registro y ciclo de vida de proyectos. Su servicio y sus contratos residen en `backend/app/modules/project_manager/`; el router HTTP solo valida la solicitud, delega al servicio y traduce errores a respuestas HTTP.

Cada proyecto tiene un `global_project_id` UUID estable. La clave entera de SQLite es interna y no forma parte de las respuestas ni de los contratos con otros módulos. Los módulos futuros deberán referenciar el UUID global y solicitar cambios de ciclo de vida al Project Manager; no deben escribir directamente en `projects`.

## Modelo y ciclo de vida

- `ACTIVE`: permite cambios ordinarios de metadatos.
- `ARCHIVED`: conserva la fila e identidad; bloquea cambios ordinarios.
- Archivar y restaurar actualiza las fechas, conserva el UUID y es idempotente en su identidad. Repetir una transición ya aplicada produce conflicto.
- No hay eliminación física.
- El nombre se recorta y no puede quedar vacío. El slug se convierte a minúsculas ASCII, separa secuencias no alfanuméricas con guiones y se limita a 80 caracteres; es único.
- `root_path` es metadato. Se valida como ruta absoluta para la plataforma activa y se normaliza léxicamente. No se comprueba su existencia ni se realizan operaciones sobre el sistema de archivos.

## Capas

- `contracts.py`: comandos, filtros, estados, respuestas y normalización.
- `models.py`: registro SQLAlchemy y restricciones del esquema.
- `repository.py`: operaciones de almacenamiento sin borrado físico.
- `service.py`: reglas de negocio y transacciones.
- `exceptions.py`: errores del dominio.
- `api/routes/projects.py`: API HTTP versionada.

El servicio participa en el `Database.session()` existente de Fundación 1B. No crea un motor o administrador de transacciones paralelo. Cada escritura de proyecto y su evento de dominio se guardan en la misma transacción.

## Eventos

El productor `project_manager` emite `project.created`, `project.updated`, `project.archived` y `project.restored` usando el envelope Event V1 existente. Cada payload incluye `global_project_id`; los eventos no incluyen `root_path`. Si el evento falla, se revierte la escritura del proyecto.

## API local

- `POST /api/v1/projects`
- `GET /api/v1/projects?status=ACTIVE|ARCHIVED&limit=50&offset=0`
- `GET /api/v1/projects/{global_project_id}`
- `PATCH /api/v1/projects/{global_project_id}`
- `POST /api/v1/projects/{global_project_id}/archive`
- `POST /api/v1/projects/{global_project_id}/restore`

Los listados limitan `limit` a 100 y `offset` a 100000. Errores de validación usan 422, inexistencia 404 y conflictos de slug/estado 409. La dependencia HTTP abre solo una base existente: consultar proyectos no crea un archivo de base. La API sigue siendo local y no proporciona autenticación ni autorización multiusuario.

## Persistencia y migraciones

La revisión `0003_project_registry`, posterior a las revisiones de Fundación 1B y 1C, crea `projects`, restricciones únicas de UUID y slug, restricción de estado e índices para orden cronológico y filtro por estado. No altera migraciones anteriores. Su downgrade elimina la tabla y es destructivo para los registros de proyectos; debe usarse solo con una copia y autorización operativa explícita.

## Límites conocidos

No existe aislamiento multiusuario, gestión de organizaciones, comprobación de acceso al `root_path`, resolución de enlaces simbólicos, borrado físico ni operaciones de archivos. La unicidad se refuerza en aplicación y base de datos. La API no debe exponerse a redes no confiables.
