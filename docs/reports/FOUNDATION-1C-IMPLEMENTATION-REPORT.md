# Fundación 1C — Informe de implementación

**Fecha:** 2026-12-07  
**Repositorio:** `I:\PROYECTOS\SoftwareFactory_SaturNexus`  
**Rama:** `main`  
**Veredicto:** `APPROVED`

## 1. Resumen ejecutivo

Se implementaron la identidad persistente de una instalación y un registro de eventos local, versionado y append-only. La inicialización es explícita e idempotente; identidad y eventos iniciales se confirman o revierten juntos. Los endpoints permiten consultar la identidad y eventos paginados sin crear una base durante una consulta. `/api/v1/health` sigue siendo independiente de persistencia.

La suite completa del backend terminó con **22 passed** y el frontend de Fundación 1A compiló correctamente. Las pruebas Alembic, API y datos usan únicamente `tmp_path` o `:memory:`. No se creó una base dentro del repositorio ni se ejecutaron migraciones contra la base de desarrollo.

## 2. Estado Git inicial y final

- Inicio: repositorio oficial confirmado por ruta y `git rev-parse`; rama `main`; estado limpio; HEAD `35507e4` (`1207`).
- Final: rama `main`; cambios de Fundación 1C presentes y sin commit.
- No se ejecutaron operaciones destructivas ni se descartó ningún cambio.
- No se realizó commit.

## 3. Archivos creados y modificados

### Nuevos

- `backend/app/modules/factory_identity/`: contrato, modelo, repositorio, servicio e inicializador CLI explícito.
- `backend/app/modules/event_system/`: contratos V1, modelo, repositorio append/query y servicio.
- `backend/app/infrastructure/persistence/types.py`: tipo UTC compartido.
- `backend/app/api/dependencies.py`, `backend/app/api/routes/factory.py`, `backend/app/api/routes/events.py`.
- `backend/migrations/versions/0002_factory_identity_events.py`.
- `backend/tests/test_foundation_identity_events.py`.
- `docs/architecture/FACTORY-IDENTITY.md`.
- `docs/architecture/EVENT-SYSTEM.md`.
- `docs/contracts/EVENT-ENVELOPE-V1.md`.
- Este informe.

### Modificados

- `backend/app/infrastructure/persistence/database.py`: apertura de una base existente sin crearla.
- `backend/app/infrastructure/persistence/exceptions.py`: excepción para base ausente.
- `backend/app/main.py`: routers de identidad y eventos.
- `backend/migrations/env.py`: metadata de ambos modelos registrada para Alembic.
- `backend/tests/test_persistence.py`: la prueba de Fundación 1B ahora se fija a `0001_initial`, independientemente del nuevo `head`.
- `backend/migrations/versions/0002_factory_identity_events.py` y tests tuvieron un ajuste para que downgrade funcione con eventos causales presentes.
- `README.md`: flujo explícito de migración/inicialización y enlaces de arquitectura.

`backend/migrations/versions/0001_initial.py` no se modificó.

## 4. Migraciones

La migración `0002_factory_identity_events`, posterior a `0001_initial`, crea:

- `factory_identity`, con UUID único, clave singleton única, nombre, versión y fechas UTC.
- `event_records`, con envelope, payload JSON e índices cronológicos generales, por tipo, módulo de origen y correlación.
- Triggers SQLite que rechazan `UPDATE` y `DELETE` sobre eventos.

La revisión inicial de Fundación 1B y `alembic_version` se conservan. Downgrade a `0001_initial` elimina las tablas 1C; es destructivo para identidad/eventos y se probó únicamente en un archivo temporal con datos causales presentes.

## 5. Arquitectura y contratos

### Factory Identity

- El CLI explícito `python -m app.modules.factory_identity` crea/abre la base y llama a `FactoryIdentityService.initialize()` después de migrar.
- La clave singleton única protege contra duplicados concurrentes. El servicio detecta varias filas o una clave inválida y reporta inconsistencia.
- Una nueva identidad crea `factory.identity.created` y `factory.initialized` con un mismo `correlation_id`; el segundo evento usa al primero como `causation_id`.
- Repetir inicialización retorna el mismo UUID y no duplica eventos.
- `update_name()` es explícito, actualiza `updated_at` y añade `factory.identity.updated` en la misma transacción. No hay API HTTP de mutación.
- Consultar identidad no crea la base ni inicializa la instalación.

### Event System

- Envelope V1: `event_id`, `event_type`, `occurred_at`, `recorded_at`, `source_module`, `correlation_id`, `causation_id`, `schema_version`, `payload`.
- UUIDs y fechas conscientes de zona; persistencia/consulta de timestamps en UTC.
- Payload limitado a 64 KiB, JSON serializable y finito. Se rechazan claves estructurales raíz y nombres de campos sensibles. No se puede detectar de forma fiable un secreto incrustado como texto; los productores deben redactar valores.
- `causation_id` se valida contra un evento ya persistido en el repositorio. No usa FK autorreferencial: pruebas demostraron que esa FK impedía bajar la tabla poblada en SQLite. El event log no ofrece borrado y el repositorio valida causalidad antes de insertar.
- Tipos admitidos: `factory.initialized`, `factory.identity.created`, `factory.identity.updated`, `factory.configuration.changed`. Este último está permitido, pero esta fase no implementa un productor de cambios de configuración.
- La consulta ordena por `occurred_at`, `recorded_at`, `event_id`. El repositorio solo expone append/get/query; triggers bloquean actualización/borrado a nivel SQLite.

### API

- `GET /api/v1/factory`: datos públicos; `404` si persistencia existe pero falta identidad, `503` si almacenamiento no está inicializado.
- `GET /api/v1/events`: filtros tipo, módulo, correlación e intervalo UTC; `limit` de 1–100 y `offset` de 0–100000.
- `GET /api/v1/events/{event_id}`: recuperación individual.
- No hay endpoints de escritura/borrado de eventos. Errores de almacenamiento no exponen rutas ni detalles internos.
- La dependencia HTTP solo abre un archivo existente; rechaza base ausente y `:memory:` por solicitud. La opción en memoria está prevista para tests/componentes que comparten explícitamente un mismo objeto `Database`.

## 6. Pruebas y resultados

Comando ejecutado desde `backend/`:

```powershell
python -m pytest -q
```

**Resultado: 22 passed, 1 warning.** La advertencia corresponde a deprecación de `TestClient` de Starlette con HTTPX y no falla pruebas.

Las diez pruebas 1C verifican:

1. Creación explícita de identidad y campos requeridos.
2. Persistencia del UUID al cerrar y reabrir sesiones/base temporal.
3. Idempotencia, ausencia de eventos duplicados y actualización explícita.
4. Rechazo de estado inconsistente simulado mediante repositorio de prueba.
5. Inserción/lectura de eventos, normalización, payload seguro y causation inválida.
6. Filtros por origen, correlación, tipo/tiempo y paginación cronológica.
7. Inmutabilidad ante UPDATE/DELETE y repositorio sin esos métodos.
8. Rollback de identidad cuando falla la escritura de evento.
9. Upgrade/downgrade de migración con identidad y eventos causales dentro de `tmp_path`, índices y revisión Alembic.
10. API de identidad/eventos, validación de límites y `/health` sin creación de base.

La prueba API primero apunta a una ruta temporal inexistente: health responde y las rutas de consulta devuelven estado de almacenamiento sin crear el archivo. Después migra otra base temporal, verifica identidad/eventos y limpia el override.

Las pruebas preexistentes de Fundación 1A/1B forman parte de las 22 aprobadas. También pasó:

```powershell
npm --prefix frontend run build
```

Vite compiló 33 módulos.

## 7. Evidencia de aislamiento

- Cada test que usa SQLite recibe `tmp_path`; la prueba en memoria usa `:memory:`.
- La helper Alembic establece `SATURN_DATABASE_PATH` a la ruta temporal antes de `upgrade`.
- Las consultas HTTP sin base usan una ruta faltante dentro de `tmp_path`; se afirma que permanece ausente.
- Tras la suite, una búsqueda de `.db`, `.sqlite` y `.sqlite3` fuera de `.venv`/cachés no encontró archivos en el repositorio.
- No se conectó la ruta predeterminada ni se accedió a bases del repositorio anterior.

## 8. Correcciones durante validación

La primera suite reveló dos expectativas antiguas: el repositorio devuelve una secuencia y la prueba 1B debía fijar `0001_initial` en vez del nuevo `head`. Tras corregirlas, la suite pasó. Una prueba adicional de downgrade con eventos causales reveló que la FK autorreferencial impedía borrar la tabla en SQLite; se movió la validación de causalidad al repositorio y se repitieron la prueba específica y la suite completa, ambas aprobadas.

## 9. Limitaciones conocidas

- No hay broker, publicación asíncrona, consumidor ni política de retención.
- El API es de lectura; inicialización/update se ejecutan mediante servicios locales explícitos.
- `system_version` se captura al crear la identidad y no se actualiza automáticamente en upgrades.
- La detección de secretos inspecciona nombres de claves; productores siguen siendo responsables de no incluir secretos en texto libre.
- Downgrade elimina datos 1C; no ejecutarlo sobre una instalación real sin una decisión/backup explícitos.
- Endpoint HTTP requiere archivo SQLite existente y migrado; `:memory:` no se comparte entre solicitudes.

## 10. Protección del repositorio anterior

No se ejecutaron comandos sobre `I:\PROYECTOS\SoftwareFactory`. No se copiaron archivos ni datos desde el repositorio anterior.

## 11. Criterios de aceptación

| Criterio | Estado |
|---|---|
| Identidad generada una sola vez y persistente | PASS |
| Inicialización idempotente | PASS |
| Inconsistencia reportada | PASS — prueba de servicio con repositorio inconsistente |
| Eventos válidos y persistidos | PASS |
| Consultas, filtros y paginación | PASS |
| Inmutabilidad en interfaces normales y SQLite | PASS |
| Identidad/eventos atómicos | PASS — fallo inyectado y rollback comprobado |
| Migración aplica y revierte | PASS — datos de prueba, solo temporal |
| API de identidad/eventos | PASS |
| Health independiente de SQLite | PASS |
| Fundación 1A y 1B siguen funcionando | PASS — suite y build frontend |
| Pruebas sin bases reales | PASS |
| Documentación refleja alcance y límites | PASS |

## 12. Veredicto

# APPROVED

Las funcionalidades solicitadas están implementadas y las verificaciones requeridas pasaron. No se avanzó a Factory Core ni se añadieron organizaciones, proyectos, tareas, agentes, servicios externos o dashboard.
