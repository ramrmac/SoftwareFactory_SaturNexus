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
| `event_type` | Identificador minúsculo con segmentos separados por punto; en V1 solo los cuatro tipos de fábrica documentados. |
| `occurred_at` | Instante de ocurrencia con zona horaria; normalizado a UTC. |
| `recorded_at` | Instante UTC asignado por el Event System durante persistencia. |
| `source_module` | Nombre minúsculo `snake_case`, máximo 64 caracteres. En V1 productores previstos: `factory_identity`, `factory_configuration`, `event_system`. |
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
