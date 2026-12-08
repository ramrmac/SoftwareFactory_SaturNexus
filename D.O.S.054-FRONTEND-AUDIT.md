# D.O.S.054 — Auditoría del Frontend y Dashboard

**Proyecto:** Saturn Nexus  
**Fecha:** 2026-12-08  
**Modo:** Inspección técnica, solo lectura  
**Veredicto:** `READY_WITH_RESTRICTIONS`

## 1. Resumen ejecutivo

El frontend existe como aplicación React + TypeScript + Vite y compila correctamente con las dependencias ya instaladas. La pantalla principal integra cuatro dashboards funcionales:

- Workspace y Context Manager.
- Agent Manager.
- Development Workflow.
- Workspace Change Manager.

La interfaz no utiliza un sistema de rutas ni un sidebar: es una pantalla única con secciones verticales. Los dashboards consultan y modifican datos reales mediante el cliente HTTP de `frontend/src/services/api.ts`.

La principal restricción operativa es que el backend verificado de Saturn Nexus opera en `http://127.0.0.1:8080`, pero el valor predeterminado del frontend es `http://127.0.0.1:8000`. Solo se conecta correctamente si se define `VITE_API_BASE_URL` con el puerto correcto. No existe archivo `.env` en el frontend.

## 2. Estructura real

```text
frontend/
├── index.html
├── package.json
├── package-lock.json
├── tsconfig.json
├── tsconfig.node.json
├── vite.config.ts
└── src/
    ├── main.tsx
    ├── styles.css
    ├── app/App.tsx
    ├── services/api.ts
    └── components/
        ├── ConnectionStatus.tsx
        ├── WorkspaceDashboard.tsx
        ├── AgentManagerDashboard.tsx
        ├── DevelopmentWorkflowDashboard.tsx
        └── WorkspaceChangeDashboard.tsx
```

`App.tsx` monta las secciones en una sola página. No se encontraron `react-router`, rutas declarativas, navegación lateral ni páginas separadas.

## 3. Pantallas y módulos

| Módulo | Pantalla/ruta | Estado | Datos | API y operaciones | Bloqueos |
|---|---|---|---|---|---|
| Dashboard general | `/` implícita, pantalla única | Parcial | Health real; resumen visual | `GET /api/v1/health` | No hay métricas agregadas ni actividad global |
| Proyectos | Selector dentro de Workspace/Proposals/Workflow | Parcial | Reales mediante `GET /api/v1/projects` | Solo `GET`; no crear, editar, archivar ni restaurar | No existe pantalla propia de proyectos |
| Workspaces | Sección Workspace & Context Manager | Implementada | Reales | `GET`, `POST`, `POST validate/enable/disable`, inventario | La ruta debe existir y validarse; no hay edición de límites |
| Tareas | Selectores de tareas READY | Parcial | Reales | `GET /api/v1/projects/{id}/tasks` | No crear, editar, transicionar, autorizar ni completar tareas |
| Agentes | Agentes registrados | Implementada | Reales | `GET`, `POST initialize-default`, `POST select`, enable/disable | No edita perfiles ni capacidades aunque la API los ofrece |
| Ejecuciones | No existe pantalla | Inexistente | — | No hay cliente de executions | No se administran autorización, ejecución ni revisión de ejecuciones |
| Propuestas de cambios | Propuestas de cambios en archivos | Implementada | Reales | Crear, listar, diff, revisar y aplicar | Aplicar es una acción disponible; requiere control humano operativo |
| Revisiones/aprobaciones | Integradas en propuestas y workflow | Parcial | Reales | Review/apply de change proposals | No hay bandeja global de revisión ni historial consolidado |
| Workflows | Flujo de desarrollo asistido | Implementada | Reales | Listar, iniciar, cancelar; recuperar propuesta/diff; revisar/aplicar | No hay vista de detalle por ID ni actualización automática/polling |
| IA local | No existe pantalla | Inexistente | — | No se usan `GET /api/v1/local-ai/health` ni `/models` | No se puede inspeccionar estado/modelos PI-Ollama desde UI |
| Eventos/actividad | No existe pantalla | Inexistente | — | No se usan `/api/v1/events` | No hay auditoría visible de actividad |
| Configuración | No existe pantalla | Inexistente | — | — | No hay configuración de API, agentes o IA desde navegador |

## 4. Cliente HTTP

El cliente está centralizado en `frontend/src/services/api.ts` y tiene manejo común de errores HTTP: intenta leer `detail` de FastAPI, incluyendo errores de validación, y lanza `Error` para estados no exitosos.

Tipos y funciones presentes para:

- Health, proyectos, tareas y workspaces.
- Inventario y contexto de workspace.
- Agentes, perfiles/capacidades representados en tipos y selección compatible.
- Propuestas, operaciones, diff, revisión y aplicación.
- Workflows y sus estados.

Los componentes mantienen estados de carga (`busy`), error, aviso y estados vacíos en los selectores/listas principales. No existe una capa de caché ni polling global.

## 5. Comparación con OpenAPI

Se consultó `http://127.0.0.1:8080/openapi.json` mientras FastAPI estaba iniciado. OpenAPI publicó 48 rutas bajo `/api/v1`, incluyendo proyectos, tareas, workspaces, agentes, ejecuciones, propuestas, workflows, eventos, IA local y health.

Las rutas usadas por el frontend corresponden a rutas publicadas por OpenAPI, entre ellas:

```text
GET  /api/v1/health
GET  /api/v1/projects
GET  /api/v1/projects/{id}/tasks
GET  /api/v1/projects/{id}/workspaces
POST /api/v1/projects/{id}/workspaces
POST /api/v1/workspaces/{id}/validate|enable|disable|inventory
POST /api/v1/workspaces/{id}/contexts
GET  /api/v1/workspace-contexts/{id}
GET  /api/v1/tasks/{id}/workspace-contexts
GET/POST /api/v1/agents y /api/v1/agents/select
GET/POST /api/v1/workspaces/{id}/change-proposals
GET/POST /api/v1/change-proposals/{id}/diff|review|apply
GET  /api/v1/projects/{id}/development-workflows
POST /api/v1/development-workflows
POST /api/v1/development-workflows/{id}/cancel
```

No se detectó uso frontend de las rutas OpenAPI de ejecuciones, eventos, IA local, CRUD de proyectos/tareas, autorización de ejecución ni detalle GET de un workflow.

### Discrepancia de conexión

```ts
const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000')
```

La API operativa verificada en D.O.S.053 utiliza `127.0.0.1:8080`. No hay `.env` ni proxy Vite que corrija automáticamente esta diferencia. Por tanto, una ejecución estándar del frontend sin variable de entorno intentará conectarse al puerto incorrecto.

## 6. Build

Dependencias existentes: confirmadas en `frontend/node_modules`.

El primer comando `npm run build` fue bloqueado por la política de ejecución de PowerShell para `npm.ps1`. Se ejecutó el equivalente `npm.cmd run build`, sin instalar ni actualizar paquetes:

```text
> tsc -b && vite build
vite v5.4.21 building for production...
✓ 37 modules transformed.
✓ built in 873ms
```

Resultado: build aprobado. La ejecución no dejó cambios rastreados en Git.

No se generaron capturas de pantalla: la auditoría se realizó mediante inspección estática, OpenAPI y build; no se utilizó navegador ni se modificó la aplicación para iniciar una sesión visual.

## 7. Funcionalidades pendientes priorizadas

1. Corregir o configurar explícitamente la URL base para el puerto operativo `8080`.
2. Crear navegación y vistas separadas para proyectos, tareas, ejecuciones y revisiones.
3. Añadir administración de tareas: creación con `workspace_id`, transiciones, autorización y finalización.
4. Añadir bandeja global de propuestas y revisiones con filtros por proyecto, workspace y estado.
5. Añadir observabilidad de IA local: salud, modelos y configuración efectiva de PI/Ollama.
6. Añadir vista de ejecuciones y evidencia persistida.
7. Añadir actividad/eventos y actualización automática de workflows.
8. Añadir manejo de configuración y variables de entorno visible/validable en desarrollo.

## 8. Recomendación

La siguiente implementación debe comenzar por resolver la configuración de conexión `VITE_API_BASE_URL` y después incorporar una navegación de administración basada en los contratos OpenAPI ya existentes. El orden recomendado es tareas/proyectos, ejecuciones/evidencia, revisiones globales y finalmente eventos/configuración de IA.

No se recomienda construir una nueva arquitectura de frontend: la separación existente entre componentes y `services/api.ts` es suficiente para ampliar el dashboard de forma incremental.

## 9. Git y alcance

- Rama inspeccionada: `main`.
- No se modificó código, configuración, SQLite ni documentación histórica.
- No se registraron proyectos, tareas ni workflows.
- No se ejecutaron inferencias.
- No se instalaron dependencias ni se hicieron commits o push.
- El build no produjo cambios rastreados.

## 10. Veredicto

`READY_WITH_RESTRICTIONS`

El frontend existe, compila y contiene integración real con varios módulos centrales. No puede considerarse un centro de control completo: faltan ejecuciones, eventos, IA local, administración de proyectos/tareas y navegación; además, el puerto predeterminado del cliente no coincide con el backend operativo verificado.
