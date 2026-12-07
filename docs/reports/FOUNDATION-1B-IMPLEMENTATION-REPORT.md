# Fundación 1B — Informe de implementación

**Fecha:** 2026-12-07  
**Repositorio:** `I:\PROYECTOS\SoftwareFactory_SaturNexus`  
**Rama al iniciar:** `main`, limpia, Fundación 1A comprometida  
**Veredicto del primer intento:** `REJECTED` (reevaluado en la sección 13)

## 1. Resumen ejecutivo

Se añadió la infraestructura de persistencia prevista: resolución de rutas independiente del CWD, creación explícita de SQLite, engine lazy, sesiones transaccionales, metadata SQLAlchemy, contrato genérico de repositorio, Alembic con revisión inicial vacía y utilidades de integridad, backup online y restauración protegida.

No se creó ninguna base SQLite, tabla de negocio, ni conexión desde el arranque de FastAPI. Las diez pruebas de persistencia están preparadas para usar solamente `tmp_path` o `:memory:`.

El primer intento no pudo verificarse porque pip no instaló SQLAlchemy ni Alembic. El bloqueo se diagnosticó y resolvió en la reevaluación de la sección 13; allí se registran el bootstrap seguro de pip, la instalación final de dependencias y las pruebas completas.

## 2. Protección del repositorio

- Ruta absoluta confirmada antes de editar: `I:\PROYECTOS\SoftwareFactory_SaturNexus`.
- `git rev-parse --show-toplevel` confirmó el repositorio oficial.
- Rama inicial: `main`; estado limpio antes de cambios.
- No se encontraron archivos `.db`, `.sqlite` o `.sqlite3` en el proyecto fuera de dependencias/cache.
- No se consultó ni modificó `I:\PROYECTOS\SoftwareFactory` durante esta fase.
- No se realizaron commits.

## 3. Archivos creados y modificados

### Creados

- `backend/app/infrastructure/persistence/__init__.py`
- `backend/app/infrastructure/persistence/base.py`
- `backend/app/infrastructure/persistence/engine.py`
- `backend/app/infrastructure/persistence/session.py`
- `backend/app/infrastructure/persistence/database.py`
- `backend/app/infrastructure/persistence/exceptions.py`
- `backend/app/infrastructure/persistence/backup.py`
- `backend/app/infrastructure/persistence/repositories/__init__.py`
- `backend/alembic.ini`
- `backend/migrations/env.py`
- `backend/migrations/script.py.mako`
- `backend/migrations/versions/0001_initial.py`
- `backend/tests/test_persistence.py` (10 pruebas temporales)
- `docs/architecture/PERSISTENCE.md`
- `docs/reports/FOUNDATION-1B-IMPLEMENTATION-REPORT.md`

### Modificados

- `backend/pyproject.toml`: dependencias declaradas SQLAlchemy 2 y Alembic.
- `backend/app/core/config.py`: `SATURN_DATABASE_PATH` y `.env` resuelto desde la raíz del repositorio.
- `README.md`: comandos y alcance actualizado, preservando el contenido anterior.
- `.gitignore`: exclusiones para sidecars SQLite.

No se modificaron los endpoints ni la interfaz de Fundación 1A.

## 4. Arquitectura implementada

- `engine.py` resuelve rutas relativas desde la raíz derivada de `config.py`; acepta rutas absolutas y `:memory:`. Crear un Engine no conecta ni crea archivos.
- `database.py` expone `create_database()` como operación explícita. Crea directorios padres, valida conexión y devuelve un objeto `Database` que posee el Engine y expone `close()` y un scope de sesión. No crea schema.
- `session.py` confirma al salir normalmente; hace rollback y relanza la excepción ante error, y cierra siempre la sesión.
- `base.py` declara `DeclarativeBase` compartida sin modelos de negocio.
- `repositories/` declara un `Protocol` genérico sin filtrar detalles de `Session` o `Engine`.
- Los archivos de Alembic apuntan a la misma metadata. `0001_initial` es una revisión sin tablas de negocio; Alembic mantiene `alembic_version` como metadata técnica.
- Cada conexión aplica `foreign_keys=ON` y `busy_timeout=5000`. Se usa `NullPool` para archivo y `StaticPool` para compartir una única conexión `:memory:`. No se activa WAL en esta fase de baja concurrencia.
- `backup.py` utiliza SQLite `Connection.backup()`, verifica `PRAGMA integrity_check`, rechaza destinos de backup existentes y restaura mediante archivo temporal validado y `os.replace`. Exige ruta activa explícita, rechaza sobrescribirla y requiere `overwrite=True` para reemplazar otros destinos existentes.
- No se conectó persistencia al lifespan de FastAPI; salud sigue siendo independiente.

## 5. Dependencias

Declaradas en `backend/pyproject.toml`:

- `SQLAlchemy>=2.0,<3.0`
- `alembic>=1.13,<2.0`

Al cerrar el primer intento, el entorno contenía FastAPI/Pydantic Settings de Fundación 1A, pero no SQLAlchemy ni Alembic. La reevaluación posterior instaló las dependencias que faltaban; véase la sección 13.

Intentos:

1. `python -m pip install -e ".[dev]" --disable-pip-version-check --use-feature=truststore`: falló al descargar `setuptools` en el entorno aislado de build con `CERTIFICATE_VERIFY_FAILED`.
2. `PIP_USE_FEATURE=truststore python -m pip install -e ".[dev]" --disable-pip-version-check`: no avanzó después de más de 60 segundos y se interrumpió. No se desactivó TLS, no se usó `--trusted-host`, y no se modificó configuración global.

## 6. Comandos utilizados

Comandos del primer intento desde `backend/`:

```powershell
python -m pip install -e ".[dev]" --disable-pip-version-check --use-feature=truststore
$env:PIP_USE_FEATURE = 'truststore'
python -m pip install -e ".[dev]" --disable-pip-version-check
python -m compileall -q app migrations tests
python -m pytest -q
python -m pytest -q tests/test_config.py tests/test_health.py
```

Además se parseó `pyproject.toml` con `tomllib`, se validó con la biblioteca estándar que un URI `file:///...?...mode=ro` funciona con SQLite en un directorio temporal y se buscó la existencia de archivos de base de datos en el repositorio.

No se ejecutaron comandos Alembic en la primera ejecución. La reevaluación no conectó una base de desarrollo; las migraciones up/down corrieron dentro de pruebas aisladas en rutas temporales.

## 7. Pruebas y resultados

| Verificación | Resultado |
|---|---|
| Python compila `app`, `migrations` y `tests` | **PASS** — `compileall` sin errores. |
| Metadata de dependencias | **PASS** — TOML válido y SQLAlchemy/Alembic declarados. |
| URI SQLite read-only con archivo temporal | **PASS** — `PRAGMA integrity_check` devolvió `ok`. |
| Pruebas existentes de Fundación 1A | **PASS** — 2 passed; una advertencia de deprecación Starlette/HTTPX. |
| Build frontend de Fundación 1A | **PASS** — Vite compiló 33 módulos. |
| Suite completa tras añadir persistencia | **BLOCKED en el primer intento** — reevaluación y resultado actual en sección 13. |
| Diez pruebas de persistencia | **NOT RUN en el primer intento** — reevaluación en sección 13. |
| Aplicar/revertir migración inicial | **NOT RUN en el primer intento** — reevaluación en sección 13. |
| Crear conexión, commit/rollback, pool en memoria | **NOT RUN en el primer intento** — reevaluación en sección 13. |
| Verificar backup/restore e integridad del backup | **NOT RUN en el primer intento** — reevaluación en sección 13. |
| No crear una base durante importación/pruebas | **PASS por inspección** — validación automatizada añadida en la reevaluación. |

Las pruebas declaradas en `test_persistence.py` cubren: ruta absoluta; ruta relativa no dependiente del CWD; importación sin side effects; creación explícita/conexión; commit, rollback y cierre; `:memory:` compartida; migración up/down; integrity check y corrupción; backup consistente; restore con protección de base activa y overwrite explícito. Todas usan temporales o memoria.

## 8. Problemas encontrados

En el primer intento, la descarga falló por TLS incluso usando `truststore`. El diagnóstico posterior identificó que el TLS nativo de Windows confiaba en `AVG Web/Mail Shield Root`, pero el pip 24.0 instalado no aceptaba esa cadena. La sección 13 documenta el método de bootstrap que lo resolvió sin relajar TLS.

## 9. Limitaciones conocidas

- Las pruebas pasaron en el entorno virtual local, pero no sustituyen pruebas en otras versiones/plataformas.
- No existe una entidad de dominio ni una tabla de negocio en esta fase.
- La tabla técnica `alembic_version` se crea solo al migrar. Al bajar a `base`, Alembic conserva la tabla vacía.
- No se habilita WAL; la decisión deberá revisarse con mediciones si aumenta la concurrencia.

## 10. Procedimiento para continuar

Desde la raíz del repositorio en Windows:

```powershell
.\scripts\bootstrap-pip.ps1 -PythonPath .\backend\.venv\Scripts\python.exe
Set-Location backend
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
```

El bootstrap descarga el wheel oficial usando Schannel, verifica su SHA-256 contra metadata autenticada de PyPI y lo instala offline. Las pruebas Alembic fijan `SATURN_DATABASE_PATH` a `tmp_path`; no se deben ejecutar migraciones manuales contra la ruta predeterminada durante la validación.

## 11. Criterios de aceptación

| Criterio | Estado |
|---|---|
| SQLAlchemy funciona | **PASS** — 2.1.10 importado y probado. |
| Alembic funciona | **PASS** — 1.20.1; revisión inicial aplicada y revertida dentro de pytest/`tmp_path`. |
| Creación de base explícita | **PASS** — prueba temporal aprobada. |
| Rutas independientes del CWD | **PASS** — prueba temporal aprobada. |
| Import sin efectos secundarios | **PASS** — prueba en subprocess aprobada. |
| SQLite en memoria | **PASS** — la misma base vive entre scopes de sesión. |
| Commit y rollback | **PASS** — persistencia, rollback y cierre probados. |
| Migraciones aplican y revierten | **PASS** — prueba up/down aprobada en archivo temporal. |
| Backup y restauración probados | **PASS** — integridad, protección de destino y restauración aprobadas. |
| Pruebas no acceden a bases reales | **PASS** — las pruebas usan `tmp_path` o `:memory:`; búsqueda final no encontró SQLite en el repositorio. |
| Fundación 1A continúa funcionando | **PASS** — pruebas de salud/configuración pasan dentro de la suite completa; build frontend previamente aprobado. |
| Documentación coherente | **PASS** — README, arquitectura y reportes describen el alcance y el procedimiento de instalación seguro. |

## 12. Veredicto final

# REJECTED — primer intento (superado por la reevaluación siguiente)

El primer intento terminó rechazado porque no se pudieron descargar las dependencias. Ese veredicto histórico queda superado por la reevaluación siguiente.

## 13. Reevaluación posterior

**Fecha:** 2026-12-07. Se resolvió el bloqueo de descarga sin desactivar TLS ni modificar certificados/configuración global:

1. Windows `curl.exe` validó PyPI mediante Schannel; la cadena local terminaba en `AVG Web/Mail Shield Root`.
2. Se descargó metadata de pip y su wheel universal desde PyPI usando Schannel.
3. Se comparó SHA-256 del wheel con el digest incluido en la metadata obtenida por TLS autenticado.
4. El wheel se instaló offline en el entorno virtual, actualizando pip 24.0 a 26.3. Después pip consultó el índice de PyPI y completó la instalación editable, incluidas las dependencias aisladas de build.
5. El script reutilizable `scripts/bootstrap-pip.ps1` repitió correctamente el procedimiento desde un entorno virtual temporal limpio que inicialmente tenía pip 24.0.

| Reevaluación | Resultado |
|---|---|
| Bootstrap desde venv limpio pip 24.0 | **PASS** — script instaló pip 26.3. |
| PyPI tras bootstrap | **PASS** — índice consultado sin opciones inseguras. |
| Instalación backend | **PASS** — SQLAlchemy 2.1.10 y Alembic 1.20.1 instalados. |
| Compilación backend | **PASS** — `compileall` de `app`, `migrations` y `tests`. |
| Suite backend completa | **PASS** — 12 passed. |
| Migración up/down | **PASS** — incluida en pytest, solo con archivo temporal. |
| Integridad, backup y restore | **PASS** — pruebas temporales aprobadas. |
| Archivos SQLite en el repositorio | **PASS** — ninguno encontrado después de las pruebas. |
| TLS y configuración global | **PASS** — validación TLS activa; no se importó ninguna CA ni se alteró configuración global. |

Las pruebas emitieron una advertencia de deprecación de Starlette/HTTPX; no afecta los resultados. El build frontend de Fundación 1A ya había finalizado correctamente y no se modificó código del frontend.

### Veredicto final reevaluado

# APPROVED

Se cumplieron los criterios de aceptación de Fundación 1B. No se ejecutaron migraciones contra la base de desarrollo, no se crearon entidades de negocio y no se avanzó a Factory Core.
