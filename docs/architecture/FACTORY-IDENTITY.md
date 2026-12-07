# Fundación 1C — Factory Identity

## Propósito y alcance

`factory_identity` conserva la identidad estable de una instalación Saturn Nexus. No representa una organización ni depende de FastAPI. Solo expone una operación explícita de inicialización, una lectura y una actualización explícita del nombre.

La tabla `factory_identity` guarda `factory_id` UUID, `name`, `system_version`, `created_at` y `updated_at`. `singleton_key` es una clave técnica única que permite que SQLite rechace en la base una segunda identidad de instalación. El servicio también lee todas las filas y reporta inconsistencia si encuentra más de una o una clave inválida.

## Creación y persistencia

La identidad no se genera al importar módulos, arrancar FastAPI ni consultar la API. Primero se aplica Alembic; después se puede inicializar expresamente:

```powershell
cd backend
alembic -c alembic.ini upgrade head
python -m app.modules.factory_identity
```

La primera llamada genera un UUID aleatorio estable y registra `factory.identity.created` seguido por `factory.initialized`. Identidad y eventos se insertan en el mismo `Database.session()` de Fundación 1B. Si un evento falla, el scope hace rollback de toda la operación. La clave singleton protege carreras entre dos inicializadores; el perdedor vuelve a leer la identidad ya confirmada.

Las llamadas posteriores devuelven la misma identidad y no duplican eventos. `system_version` se captura del paquete al crearla. Una actualización explícita de nombre usa `update_name()`; si el nombre no cambia, no registra otro evento. Los timestamps se guardan y devuelven como UTC.

## API

- `GET /api/v1/factory` solo consulta. Responde `503` si el archivo/base no está disponible y `404` si existe persistencia pero la identidad todavía no se inicializó.
- La ruta no crea automáticamente base, identidad ni directorios.
- No se expone ruta de SQLite, configuración privada ni credenciales.
- Los endpoints requieren un archivo SQLite existente y migrado; `:memory:` se reserva para pruebas/componentes que conservan explícitamente el mismo objeto `Database`.

## Límites

- La API no ofrece mutación de identidad; `update_name()` es una operación interna explícita.
- No se actualiza automáticamente `system_version` durante cada arranque.
- Migrar la revisión hacia abajo elimina la tabla y su identidad; solo se probó en bases temporales.
