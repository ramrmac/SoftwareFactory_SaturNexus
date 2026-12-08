# D.O.S.058 — Verificación de Inferencia Real del Adaptador Local

**Proyecto:** Saturn Nexus  
**Fecha:** 2026-12-08  
**Modo:** VALIDACIÓN CONTROLADA  
**Objetivo:** Confirmar una inferencia real desde Saturn Nexus mediante PI + Ollama.  
**Veredicto:** `NOT READY`

---

## 1. Evidencias recopiladas

### ✅ Health API funcionando correctamente

**Endpoint:** `GET /api/v1/local-ai/health`  
**Resultado HTTP:** 200 OK

```json
{
    "status": "available",
    "provider": "ollama",
    "agent_environment": "pi",
    "ollama_status": "available",
    "pi_status": "available",
    "selected_model": "qwen3.5:4b",
    "selected_model_installed": true,
    "ollama_version": "0.40.21",
    "pi_version": "1.7.0",
    "error_code": null
}
```

**Componentes validados:**
- ✅ Ollama está disponible (v0.40.21)
- ✅ PI está instalado (v1.7.0)
- ✅ Modelo `qwen3.5:4b` seleccionado y está instalado

### ✅ Listado de modelos disponible

**Endpoint:** `GET /api/v1/local-ai/models`  
**Resultado HTTP:** 200 OK

Modelos detectados en Ollama:
| Model ID | Tamaño | Seleccionado | Estado |
|----------|--------|---------------|--------|
| qwen-32k:latest | ~6.2 GB | No | Disponible |
| qwen-66k:latest | ~6.2 GB | No | Disponible |
| qwen2.5-coder:7b | ~4.4 GB | No | Disponible |
| **qwen3.5:4b** | ~3.1 GB | ✅ Sí | Seleccionado |
| qwen3.5:9b | ~6.2 GB | No | Disponible |

### ⚠️ Endpoints de inferencia reales: NO EXISTEN EN BACKEND

**Descubrimiento crítico:** Al inspeccionar el OpenAPI del backend, **no se encontraron endpoints para ejecutar inferencias**. Solo existen:
- `GET /api/v1/local-ai/health`
- `GET /api/v1/local-ai/models`

**Intento de prueba con endpoint existente:**

```bash
curl -s "http://127.0.0.1:8080/api/v1/local-ai/run-text-task" \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5174" \
  -d '{"input_text": "Respond exactly: SATURN_NEXUS_LOCAL_INFERENCE_OK"}'
```

**Resultado:** `{"detail": "Not Found"}`

Esto indica que el endpoint `/api/v1/local-ai/run-text-task` **no existe**.

### ✅ Configuración de adaptador correcta

**Archivo inspeccionado:** `backend/app/infrastructure/ai/service.py`

El servicio está implementado con la siguiente API:
```python
def run_text_task(self, input_text: str) -> TextTaskResult
def run_development_proposal_task(...)
def run_read_only_probe()
```

**Configuración de PI + Ollama:**
- `ollama_base_url`: `http://127.0.0.1:11434` (correspondiente al puerto 11434)
- `model_id`: `qwen3.5:4b`
- `pi_command`: `pi`
- Modelo seleccionado disponible en Ollama

## 2. Limitaciones encontridas

### ⚠️ Bloqueo crítico: No existe endpoint público de inferencia

El backend **no expone endpoints** para ejecutar inferencias reales mediante las rutas existentes del OpenAPI. El adaptador está implementado (`service.py`) pero no hay endpoints que lo invocuen públicamente.

**Implicación:**
- ❓ ¿Existen endpoints en otra ruta? (Ej: `/local-ai/tasks/health`, `/local-ai/run-inference`, etc.)
- ❓ ¿Se requiere crear un endpoint manualmente?
- ❓ ¿Está el adaptador solo usado internamente por otras Foundation 1K implementaciones?

### ⚠️ Restricciones de orígenes en endpoints mutantes

El backend utiliza `LocalRequestSecurityMiddleware` que verifica orígenes Origin para mutantes. Esto implica que:
1. Si se crearan endpoints para inferencia, deberían validar el origen del cliente.
2. El frontend debe incluir la cabecera Origin correcta.

### ⚠️ Sin endpoint de prueba en OpenAPI documentado

A diferencia de D.O.S.053-056 donde las rutas eran explícitas y validadas, aquí no existe documentación pública de cómo ejecutar una inferencia real.

## 3. Análisis del código del adaptador

**Servicio:** `LocalAiIntegrationService` en `backend/app/infrastructure/ai/service.py`
**Clases clave:**
- `PiCli`: Resuelve comandos y ejecuta PI con límites estrictos
- `OllamaClient`: Cliente para llamadas a Ollama API
- Métodos disponibles:
  - `check_health()` → Verifica disponibilidad de PI + Ollama
  - `get_capabilities()` → Retorna capacidades (empty)
  - `list_available_models()` → Lista modelos en Ollama
  - `run_read_only_probe()` → Probeta lectura sin herramientas
  - `run_text_task(input_text)` → Transformación de texto simple
  - `run_development_proposal_task(...)` → Propuesta estructurada para Foundation 1K

**Configuración del prompt:**
```python
def create_development_proposal_prompt(
    task_title: str,
    task_description: str,
    acceptance_criteria: tuple[str, ...],
    context_text: str,
) -> str
```

Este método genera un prompt JSON que no incluye ni herramientas ni comandos reales, solo la propuesta.

## 4. Mecanismos existentes para probar inferencias

### A. Health endpoint como validación de estado

**Endpoint:** `GET /api/v1/local-ai/health`  
**Capacidad:** Verificar disponibilidad sin ejecutar inferencia real.

```json
{
    "status": "available",
    "ollama_status": "available",
    "pi_status": "available",
    "selected_model_installed": true,
    ...
}
```

### B. Listado de modelos para validar disponibilidad del modelo

**Endpoint:** `GET /api/v1/local-ai/models`  
**Capacidad:** Verificar que el modelo seleccionado está presente en Ollama.

### C. No existe endpoint para ejecutar inferencia real

El código implementado (`run_text_task`, `run_development_proposal_task`) **no tiene representación pública** en OpenAPI. Esto implica que:

1. **Opción 1:** El backend requiere un endpoint adicional no expuesto actualmente.
2. **Opción 2:** El adaptador se usa internamente (ej: pruebas automatizadas, Foundation 1K implementations).
3. **Opción 3:** La inferencia real solo funciona mediante una implementación de prueba específica no documentada públicamente.

## 5. Pruebas fallidas confirmadas

### Prueba #1: Endpoint no existe

```bash
curl -s http://127.0.0.1:8080/api/v1/local-ai/run-text-task \
  -H "Content-Type: application/json" \
  -d '{"input_text": "test"}'
```

**Resultado:** HTTP 404 Not Found  
**Implicación:** El endpoint no existe en el backend.

### Prueba #2: Con Origin (como si fuera frontend)

```bash
curl -s http://127.0.0.1:8080/api/v1/local-ai/run-text-task \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5174" \
  -d '{"input_text": "Respond exactly: SATURN_NEXUS_LOCAL_INFERENCE_OK"}'
```

**Resultado:** HTTP 404 Not Found  
**Implicación:** El endpoint no existe independientemente de la cabecera.

## 6. Restricciones encontradas

| Restricción | Impacto | Nivel |
|-------------|---------|-------|
| No existe endpoint público para inferencia real | ❌ Bloquea pruebas automáticas de inferencia | CRÍTICO |
| El adaptador está implementado pero no expuesto | ❓ ¿Es usado internamente? | ALTO |
| Sin documentación pública sobre uso de `run_text_task` | ⚠️ Incertidumbre operativa | MEDIO |

## 7. Confirmación de cambios sin modificar archivos

| Acción realizada | Estado |
|------------------|--------|
| Inspección de endpoints existentes (`GET /api/v1/local-ai/health`, `GET /api/v1/local-ai/models`) | ✅ Comprobado, no modificado |
| Lectura de implementación del adaptador (`service.py`) | ✅ Leída, no modificada |
| Inspección de código PI (`pi.py`) | ✅ Leído, no modificado |
| Prueba de inferencia mediante endpoint inexistente | ⚠️ Fallida por no existir |
| Modificación de cualquier archivo backend/frontend/infraestructura | ❌ NINGUNA realizada |
| Registro en SQLite | ❌ NINGUN registro escrito |

## 8. Veredicto final

**`NOT READY`**

### Razones principales para NOT READY:

1. **No existe endpoint público de inferencia real:** El backend expone solo `health` y `models`, pero no hay endpoint para ejecutar inferencias mediante PI + Ollama.
2. **La implementación del adaptador existe pero no está expuesta públicamente:** El código en `service.py` tiene los métodos correctos (`run_text_task`, `run_development_proposal_task`), pero estos **no se invocan por endpoints públicos**.
3. **Incertidumbre sobre cómo probar la inferencia real:** Se desconoce si:
   - Existe un endpoint no documentado en OpenAPI.
   - Se requiere crear uno manualmente (lo cual violaría "no modificar código").
   - El adaptador solo se usa internamente y sin endpoints públicos nunca funciona.

### Restricciones encontradas que impiden el piloto:

| Bloqueo | Descripción | Resolución requerida |
|---------|-------------|----------------------|
| **Endpoint de inferencia no existe** | `POST /api/v1/local-ai/run-text-task` devuelve 404 No Found | Crear endpoint o usar uno existente |
| **Sin documentación sobre cómo invocar el adaptador** | No hay información pública sobre la API de inferencia | Documentar endpoint o método de invocación |

### Lo que SÍ está confirmado:

- ✅ Backend respondiendo correctamente (200 OK)
- ✅ PI instalado y accesible (v1.7.0)
- ✅ Ollama disponible (v0.40.21)
- ✅ Modelo `qwen3.5:4b` instalado en Ollama
- ✅ Adaptador implementado correctamente en código

### Próximos pasos (sin ejecutar nada)

Para aprobar el piloto, se requiere **una de las siguientes opciones**:

1. **Opción A:** Crear/identificar endpoint público para inferencia real y actualizar OpenAPI.
2. **Opción B:** Documentar cómo invocar `LocalAiIntegrationService.run_text_task()` internamente (ej: pruebas automatizadas).
3. **Opción C:** Especificar un método alternativo de prueba que no requiera endpoints públicos (ej: pruebas unitarias del backend, ejecución manual de scripts Python).

---

*Informe generado: D.O.S.058-INFERENCE-VERIFICATION-FINAL.md  
Repositorio: I:\PROYECTOS\SoftwareFactory_SaturNexus  
Modo: SOLO LECTURA — NO MODIFICAR NINGUN ARCHIVO*
