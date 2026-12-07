# Contrato: API de salud v1

## `GET /api/v1/health`

Endpoint de disponibilidad del proceso HTTP. No comprueba base de datos, modelos ni servicios externos.

Respuesta `200 OK`:

```json
{
  "status": "ok",
  "service": "Saturn Nexus API",
  "version": "0.1.0"
}
```

El frontend debe tratar errores HTTP o de red como desconexión y mantener visible el resto de la interfaz.
