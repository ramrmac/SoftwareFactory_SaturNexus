# ADR-001: Stack tecnológico y forma de despliegue

- **Estado:** Aceptado para Fundación 1A; SQLite queda como decisión objetivo para la fase de persistencia.
- **Fecha:** 2026-12-07
- **Contexto:** establecer una primera base local, pequeña y verificable, con API y una interfaz web, sin gasto externo.

## Decisiones

1. **Backend Python + FastAPI.** Python 3.11 o superior; Uvicorn sirve la aplicación ASGI y Pydantic Settings centraliza configuración.
2. **Frontend React + TypeScript.** Vite proporciona el entorno de desarrollo y la compilación.
3. **SQLite como base de datos oficial prevista.** Su implementación corresponde a Fundación 1B; no se crea base, esquema ni migración en Fundación 1A.
4. **Monolito modular.** Un despliegue inicial con módulos separados por responsabilidad y contratos internos claros; no se introduce una arquitectura distribuida prematuramente.
5. **PI + Ollama como primera integración prevista.** Permanecen fuera de esta entrega y no se conectan durante Fundación 1A.
6. **Cloud opcional con gasto externo cero.** No se integra cloud en esta fase. Cualquier futura integración debe ser opcional, desactivable y no depender de cuotas gratuitas ilimitadas.

## Consecuencias

- Backend y frontend pueden desarrollarse y ejecutarse por separado usando contratos HTTP.
- La configuración de entorno no se codifica en las pantallas ni en rutas de negocio.
- La persistencia futura debe aislarse tras infraestructura para preservar límites modulares.
- Las decisiones de integración futura deben respetar privacidad, control humano y límites de gasto.

## Alternativas consideradas

- Microservicios: se difieren por el coste operativo y la falta de evidencia de necesidad en esta fase.
- Base de datos en Fundación 1A: se difiere explícitamente a Fundación 1B.
- Proveedores cloud: excluidos de esta entrega por la restricción de gasto externo cero.
