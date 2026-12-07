# Saturn Nexus — Fundación arquitectónica

## Alcance actual

Fundación 1A aporta una estructura de monolito modular, una API FastAPI con un endpoint de salud y una interfaz React que consulta ese endpoint. No implementa módulos de negocio ni persistencia.

## Arquitectura monolítica modular

El backend se ejecuta como una aplicación desplegable, organizada en capas con límites explícitos. `app/api` expone contratos HTTP; `app/core` contiene configuración y aspectos transversales; `app/modules` queda reservado para módulos de dominio; `app/infrastructure` queda reservado para adaptadores técnicos. Las carpetas reservadas todavía no contienen lógica funcional.

La interfaz React se organiza en `app` para composición, `components` para piezas compartidas, `features` para secciones futuras y `services` para acceso a API. Esta separación evita que la interfaz acople las pantallas al transporte HTTP.

## Responsabilidades

- **Backend:** configuración del servicio, rutas versionadas, validación de solicitudes y respuestas, y lógica de aplicación futura.
- **Frontend:** presentación, estado de conexión y consumo de contratos HTTP mediante servicios centralizados.
- **Persistencia:** no implementada en Fundación 1A. SQLite es la decisión objetivo para la fase posterior y deberá quedar detrás de repositorios/adaptadores de infraestructura.
- **Artefactos y logs:** los directorios `data/database`, `data/artifacts` y `data/logs` son ubicaciones previstas para ejecución local; sus contenidos se excluyen de Git. No hay bases de datos ni artefactos de ejecución incluidos.

## Comunicación

La comunicación inicial es HTTP JSON entre el frontend y `GET /api/v1/health`. El origen base del backend se define con `VITE_API_BASE_URL`; el CORS de desarrollo se define con `SATURN_CORS_ORIGINS`. El frontend distingue carga, respuesta real y error de conexión.

## Aislamiento entre proyectos

El aislamiento entre proyectos es un principio arquitectónico futuro, no una capacidad ya implementada. Al introducir administración de proyectos, cada proyecto deberá tener identidad estable, política de acceso, referencias de artefactos con alcance de proyecto y un espacio de trabajo separado. Ningún módulo debe asumir acceso global a los datos o herramientas de otros proyectos.

## Evolución

Los módulos futuros deberán introducirse detrás de contratos internos versionados y límites explícitos. Persistencia, ejecución de agentes, integraciones y políticas quedan fuera de esta fundación. La separación de carpetas prepara su ubicación sin afirmar que estén implementados.
