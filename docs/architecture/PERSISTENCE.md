# Fundación 1B — Persistencia SQLite

## Alcance

La persistencia aporta configuración, creación explícita de motores y conexiones, sesiones transaccionales, metadata SQLAlchemy, repositorio genérico, Alembic, integridad, backup y restauración. No hay modelos ni tablas de negocio. No se integra persistencia con el endpoint de salud ni con el arranque de FastAPI.

## Arquitectura

```text
app/core/config.py
  └─ SATURN_DATABASE_PATH + raíz absoluta del repositorio
app/infrastructure/persistence/
  ├─ base.py          DeclarativeBase compartida
  ├─ engine.py        resolución de rutas y construcción lazy del Engine
  ├─ session.py       sessionmaker y scope transaccional
  ├─ database.py      creación/cierre explícitos
  ├─ backup.py        integrity_check, backup API y restore protegido
  ├─ exceptions.py    excepciones de persistencia
  └─ repositories/   Protocol genérico sin exponer Session
backend/migrations/
  └─ Alembic versiona el esquema
```

Alembic usa la misma configuración y metadata de `Base`. La revisión `0001_initial` establece el punto de partida; Alembic mantiene su tabla técnica `alembic_version`. No se crea ninguna tabla de negocio. `upgrade` y `downgrade` son operaciones explícitas.

## Configuración y rutas

- `SATURN_DATABASE_PATH` define el archivo. Predeterminado: `data/database/saturn_nexus.sqlite3`.
- Rutas relativas se resuelven contra la raíz del repositorio derivada de la ubicación de `app/core/config.py`, nunca desde el CWD.
- Se aceptan rutas absolutas.
- `:memory:` usa `StaticPool` para que las sesiones del mismo Engine compartan una sola base durante su ciclo de vida. `Database.close()` termina ese ciclo y descarta esa base en memoria.
- La configuración opcional `.env` se lee desde la raíz del repositorio. Variables de entorno tienen precedencia.
- Crear un Engine no abre conexiones ni crea archivos. Importar cualquier módulo tampoco crea archivos/directorios. `create_database()` es la operación explícita que crea directorios padres y valida la conexión; no crea tablas.
- Ejecutar Alembic también es explícito y puede crear el archivo/directorios configurados. Nunca correr migraciones de pruebas contra la ruta predeterminada.

Ejemplo de configuración temporal en PowerShell:

```powershell
$env:SATURN_DATABASE_PATH = (Join-Path $env:TEMP 'saturn-test.sqlite3')
alembic -c alembic.ini upgrade head
```

## Conexiones y transacciones

`create_database()` devuelve un objeto `Database` dueño de un Engine y un `sessionmaker`; el consumidor debe llamar `close()` al terminar. `Database.session()` provee un context manager: confirma al salir normalmente, hace rollback ante cualquier excepción, la vuelve a lanzar y siempre cierra la sesión.

Los motores de archivo usan `NullPool`, apropiado para el servicio local inicial y sin conexiones retenidas. Los motores `:memory:` usan `StaticPool` y `check_same_thread=False` para compartir el mismo handle entre sesiones/hilos. Cada conexión activa `PRAGMA foreign_keys=ON` y un `busy_timeout` de 5 segundos. No se habilita WAL en esta etapa: la carga es baja y de un solo proceso, no hay evidencia que justifique sus sidecars y coordinación adicional. Si aumenta la concurrencia de escritura, se debe medir antes de cambiar journal mode o pool.

No usar `Base.metadata.create_all()` en el flujo normal. Evolucionar el esquema con migraciones Alembic revisadas.

## Migraciones

Desde `backend/`:

```powershell
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
alembic -c alembic.ini downgrade base
```

`alembic.ini` resuelve su carpeta `migrations` relativa a sí mismo. Alembic crea conexión solo durante el comando. `current` consulta la versión técnica. `downgrade base` revierte la revisión inicial; la tabla `alembic_version` permanece vacía como infraestructura de Alembic.

## Backup, integridad y restauración

`create_backup(source, destination)` usa `sqlite3.Connection.backup()`, por lo que genera una copia consistente aun si el origen usa journaling activo; el destino debe ser nuevo y distinto del origen. Después ejecuta `PRAGMA integrity_check`. `verify_integrity(path)` abre un archivo existente en solo lectura y nunca crea uno faltante.

`restore_backup(backup, destination, active_database_path=...)` requiere las tres rutas explícitas. Rechaza la base activa y la copia como destino. Si el destino ya existe, exige `overwrite=True`; también rechaza sidecars `-wal`/`-shm`. La restauración se escribe a un archivo temporal en la carpeta de destino, se verifica y luego se instala con `os.replace`.

Ejemplo Python:

```python
from app.core.config import get_settings
from app.infrastructure.persistence.backup import create_backup, restore_backup
from app.infrastructure.persistence.engine import resolve_database_path

active = resolve_database_path(get_settings().database_path)
backup = create_backup(active, r"I:\Backups\saturn-nexus.sqlite3")
restore_backup(
    backup,
    r"I:\Recovery\saturn-nexus-restored.sqlite3",
    active_database_path=active,
)
```

Las excepciones de backup/restauración conservan la causa y no se silencian. Las rutas explícitas y la opción de overwrite requieren supervisión operativa.

## Pruebas

Desde `backend/`, dentro del entorno virtual:

```powershell
python -m pytest
```

Las pruebas usan `tmp_path` o `:memory:` independientes para paths, import side effects, conexión, transacciones, migración up/down, integridad, backup y restore. No usan la base de desarrollo ni archivos de otros repositorios. Tablas con sufijo `*_probe` son fixtures temporales de infraestructura y no forman parte del esquema de Saturn Nexus.

## Límites y siguiente fase

- La revisión inicial contiene solo metadatos de Alembic.
- No existen repositorios concretos ni entidades de negocio.
- No se habilita conexión automática desde FastAPI; el endpoint health sigue siendo independiente.
- Backup/restore son funciones locales, no un servicio ni una política de retención automatizada.
- La siguiente fase puede añadir módulos y modelos de negocio, repositorios concretos y migraciones, conservando migraciones revisadas, aislamiento por proyecto y pruebas con bases temporales.
