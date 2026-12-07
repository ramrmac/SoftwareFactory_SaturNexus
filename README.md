# Saturn Nexus

Saturn Nexus es una Software Factory centralizada en preparación. Las fundaciones 1A y 1B establecen la aplicación mínima, la comunicación frontend/backend y la infraestructura de persistencia SQLite. No incluyen módulos de negocio.

## Stack

- Backend: Python 3.11+, FastAPI, Uvicorn y Pydantic Settings.
- Pruebas backend: Pytest y HTTPX.
- Frontend: React, TypeScript, Vite y npm.
- Persistencia: SQLite con SQLAlchemy 2 y migraciones Alembic.

## Estructura

```text
backend/
  app/                 Aplicación y capas preparadas para crecer
    api/routes/        Endpoints HTTP
    core/              Configuración y aspectos transversales
    modules/           Espacio para módulos de dominio posteriores
    infrastructure/
      persistence/     SQLite, sesiones, migraciones y backup
  migrations/          Revisiones Alembic
  tests/               Pruebas del backend
frontend/
  src/app/             Composición de la interfaz
  src/components/      Componentes compartidos
  src/features/        Secciones de producto posteriores
  src/services/        Cliente centralizado de API
docs/architecture/    Arquitectura
docs/decisions/       Registros de decisiones
docs/contracts/       Contratos de API
docs/reports/         Informes de entrega
data/                  Directorios de ejecución ignorados por Git
scripts/               Scripts de desarrollo
```

## Requisitos

- Python 3.11 o superior.
- Node.js y npm.
- No se requieren Ollama, PI, Docker, un servidor SQLite separado, credenciales ni servicios cloud.

## Iniciar backend

En PowerShell, desde la raíz del repositorio:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
alembic -c alembic.ini upgrade head
uvicorn app.main:app --reload
```

Si pip falla en Windows con `CERTIFICATE_VERIFY_FAILED` y el certificado necesario está en el almacén del sistema, usa `python -m pip install --use-feature=truststore -e ".[dev]"`. Este método conserva la validación TLS.

Si `pip` en Windows falla con `CERTIFICATE_VERIFY_FAILED`, y el certificado raíz necesario ya está instalado en el almacén de certificados de Windows, instala usando el almacén de confianza del sistema:

```powershell
python -m pip install --use-feature=truststore -e ".[dev]"
```

Este método mantiene activa la validación TLS. No uses `--trusted-host` ni desactives la verificación de certificados. Consulta el [informe de resolución de Fundación 1A](docs/reports/FOUNDATION-1A-RESOLUTION-REPORT.md) para el resultado de la reevaluación.

El backend queda disponible en `http://127.0.0.1:8000`. Salud: `http://127.0.0.1:8000/api/v1/health`. OpenAPI y Swagger UI se habilitan en el entorno `development` en `/openapi.json` y `/docs`.

Configuración centralizada por variables de entorno:

| Variable | Valor predeterminado | Descripción |
|---|---|---|
| `SATURN_ENVIRONMENT` | `development` | Entorno; deshabilita OpenAPI fuera de desarrollo. |
| `SATURN_API_V1_PREFIX` | `/api/v1` | Prefijo de la API. |
| `SATURN_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Orígenes permitidos, separados por comas. |
| `SATURN_DATABASE_PATH` | `data/database/saturn_nexus.sqlite3` | Archivo SQLite; rutas relativas se resuelven desde la raíz del repositorio. `:memory:` habilita una base en memoria. |

Importar la aplicación o los módulos de persistencia no crea directorios ni archivos. La conexión/creación se solicita explícitamente con `create_database()`; Alembic crea el archivo al ejecutar una migración. El endpoint `/api/v1/health` no depende de la base.

## Persistencia y migraciones

La configuración, sesiones, metadata, repositorios y backup se describen en [docs/architecture/PERSISTENCE.md](docs/architecture/PERSISTENCE.md). La instalación incluye SQLAlchemy 2 y Alembic. Desde `backend/`, aplica o revierte la revisión:

```powershell
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
alembic -c alembic.ini downgrade base
```

La revisión inicial solo registra la versión técnica de Alembic; no hay tablas de negocio. Los comandos de migración y creación de base son explícitos. Las pruebas usan únicamente rutas temporales.

Las funciones `create_backup`, `verify_integrity` y `restore_backup` usan la API SQLite de backup. La restauración exige destino y ruta activa explícitos, rechaza la base activa y no sustituye un destino existente sin `overwrite=True`.

## Iniciar frontend

Desde la raíz, en otra terminal:

```powershell
cd frontend
npm install
npm run dev
```

Vite sirve la interfaz en `http://localhost:5173`. La URL del backend se configura con `VITE_API_BASE_URL`; el valor predeterminado es `http://127.0.0.1:8000`. Para cambiarla, defina esa variable en el entorno antes de iniciar Vite o use un archivo `.env.local` local (ignorado por Git).

## Pruebas

Desde `backend/`, con el entorno virtual activo:

```powershell
python -m pytest
```

## Implementado

- Aplicación FastAPI con configuración centralizada.
- `GET /api/v1/health`, independiente de persistencia y servicios externos.
- CORS limitado a los orígenes de desarrollo configurados.
- Cliente centralizado del frontend para consultar salud.
- Interfaz inicial que muestra conexión, carga o error sin bloquear la página.
- Pruebas unitarias del endpoint y la configuración de la API.
- Persistencia SQLite explícita con SQLAlchemy 2, sesiones con commit/rollback y migraciones Alembic.
- Verificación de integridad, backup consistente y restauración protegida.

## Fuera de alcance / pendiente

No están implementados autenticación, modelos de negocio, proyectos, tareas, agentes, orquestación, dashboard administrativo, integraciones con PI/Ollama ni servicios cloud. La revisión inicial no crea tablas de negocio. No se crea una base de desarrollo hasta que se invoque explícitamente una conexión o migración.
