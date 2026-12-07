# Contrato de eventos — Envelope V1

## Envelope persistido

```json
{
  "event_id": "f096ba8d-379a-4f8a-8bc3-e7cebb99772c",
  "event_type": "factory.identity.created",
  "occurred_at": "2026-12-07T12:00:00Z",
  "recorded_at": "2026-12-07T12:00:00.012Z",
  "source_module": "factory_identity",
  "correlation_id": "019eb074-b4df-7f13-9b21-86438d81e1dc",
  "causation_id": null,
  "schema_version": 1,
  "payload": {
    "factory_id": "72d2ce93-57bf-46af-b49d-0ba54ca37870",
    "name": "Saturn Nexus"
  }
}
```

## Reglas de campos

| Campo | Regla |
|---|---|
| `event_id` | UUID generado por el sistema al persistir; único e inmutable. |
| `event_type` | Identificador minúsculo con segmentos separados por punto; solo los tipos admitidos por la fase actual. |
| `occurred_at` | Instante de ocurrencia con zona horaria; normalizado a UTC. |
| `recorded_at` | Instante UTC asignado por el Event System durante persistencia. |
| `source_module` | Nombre minúsculo `snake_case`, máximo 64 caracteres; identifica el módulo productor. |
| `correlation_id` | UUID para agrupar sucesos relacionados; se genera para una nueva cadena si el productor no entrega uno. |
| `causation_id` | UUID opcional que debe identificar un evento previamente persistido; el repositorio valida su existencia antes de insertar. |
| `schema_version` | Entero positivo; V1 inicia en `1`. Cambios incompatibles requieren nueva versión. |
| `payload` | Objeto JSON validado, máximo 65,536 bytes UTF-8. No puede definir en su nivel raíz campos del envelope. |

## Tipos de evento admitidos

- `factory.initialized`
- `factory.identity.created`
- `factory.identity.updated`
- `factory.configuration.changed`

## Seguridad y persistencia

Payload rechaza claves no string, valores no serializables, números no finitos, claves estructurales raíz y nombres de campos sensibles (`password`, `secret`, `api_key`, `token`, `authorization`, `credential`, `private_key`, incluidas variantes normalizadas). No es posible detectar con fiabilidad secretos embebidos en texto: el productor es responsable de no enviarlos.

Los envelopes persistidos son append-only. La API y el repositorio no exponen actualización ni borrado; triggers de SQLite bloquean ambos. Eventos se consultan en orden ascendente por `occurred_at`, `recorded_at` y `event_id`.

## Aclaracion de compatibilidad: nombres de eventos en V1

Esta seccion actualiza la regla de event_type y la lista de tipos admitidos descritas anteriormente. El envelope continua en schema_version 1 y conserva exactamente sus campos y tipos.

La gramatica es: ^[a-z0-9]+(?:[._-][a-z0-9]+)*$. Cada segmento contiene letras minusculas ASCII o digitos y tiene al menos un caracter. Los separadores punto, guion bajo y guion se pueden combinar, pero no estar consecutivos ni al inicio o al final. Mayusculas y espacios no se normalizan; se rechazan.

Tipos admitidos por esta fase:

- factory.initialized
- factory.identity.created
- factory.identity.updated
- factory.configuration.changed
- project.created
- project.updated
- project.archived
- project.restored
- task.created
- task.updated
- task.status_changed
- task.completed
- task.cancelled
- execution.authorized
- execution.started
- execution.succeeded
- execution.failed
- execution.reviewed
- execution.accepted
- execution.rejected
- workspace.registered
- workspace.updated
- workspace.validated
- workspace.enabled
- workspace.disabled
- workspace.inventory_scanned
- workspace.context_created

`workspace.context_created` conserva en el payload el identificador de contexto, sus hashes, tamaño y rutas relativas seleccionadas; no contiene texto de archivo. Nombres como task.configuration-updated y task.v2.status_changed cumplen la gramatica, pero no estan registrados y por ello no se aceptan como eventos en esta fase. La ampliacion no altera correlation_id, causation_id, schema_version, validacion ni limites de payload, persistencia append-only o consultas. No crea Event V2.
