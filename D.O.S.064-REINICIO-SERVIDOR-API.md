# D.O.S.064 — Reinicio de Servidor Backend API

**Proyecto:** Saturn Nexus  
**Piloto:** TaxCalculator  
**Fecha:** 2026-12-08  
**Modo:** REINICIO Y VERIFICACIÓN DEL SERVIDOR BACKEND  

## 1. Objetivo Actual

Reiniciar el servidor backend (FastAPI + Uvicorn) y verificar que está operativo antes de proceder con el registro de TaxCalculator.

**Estado actual del sistema:**
- **Backend API:** ❌ INOPERANTE (puerto 8080 desconectado, WinError 10061)
- **Frontend Vite:** Desconocido (último estado: running en D.O.S.056)
- **SQLite:** ✅ Datos persistentes en `I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3`
- **PI + Ollama:** ✅ v1.7.0 + v0.40.21, modelo `qwen3.5:4b` disponible

**Prioridad:** El backend debe estar activo para ejecutar D.O.S.063 (registro de TaxCalculator).

---

## 2. Diagnóstico Actual

**Error detectado en D.O.S.063:**
```
ConnectionRefusedError: [WinError 10061] 
No se puede establecer una conexión ya que el equipo de destino denegó expresamente dicha conexión
```

Esto indica que no hay ningún proceso escuchando el puerto 8080, o bien el proceso anterior falló silenciosamente.

**Posibles causas:**
1. El proceso uvicorn terminó abruptamente (según D.O.S.053)
2. Hay un conflicto de puertos (otros procesos usando 8080)
3. El script de arranque no ejecutó el servidor correctamente
4. Error en la configuración del proyecto que impidió el inicio

---

## 3. Procedimiento de Reinicio del Servidor API

### Paso 1: Detener cualquier proceso activo en puerto 8080

```bash
# Verificar si hay proceso usando puerto 8080 (Windows)
netstat -ano | findstr ":8080"

# Si hay proceso, forzar su cierre
taskkill /F /PID <PID> /IM python.exe

# O eliminar cualquier archivo de log existente que haya quedado sin cerrar
del "I:\PROYECTOS\SoftwareFactory_SaturNexus\backend\server.log" 2>$null
```

### Paso 2: Reiniciar el servidor API

Ejecutar desde `I:\PROYECTOS\SoftwareFactory_SaturNexus`:

```bash
# Opción A - Ejecución directa de Uvicorn (sin cron, para D.O.S.064)
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus"
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8080

# Opción B - Si existe script de arranque en backend/
# Verificar D.O.S.053 para ubicación exacta
```

**Verificación:** El servidor debe empezar inmediatamente sin mensajes de error en la consola (si se ejecuta en modo background).

### Paso 3: Esperar y verificar que el servidor responde

El servidor puede tardar unos segundos en iniciar completamente. Debe esperar aproximadamente 5-10 segundos antes de hacer una solicitud HTTP.

```bash
# Verificación inmediata del estado del servidor
python -c "
import requests
r = requests.get('http://127.0.0.1:8080/api/v1/health', timeout=5)
if r.status_code == 200:
    print('✅ SERVIDOR API ACTIVO')
else:
    print(f'❌ SERVIDOR NO RESPONDE - HTTP {r.status_code}')
"

# Verificación alternativa (sin dependencias Python)
curl http://127.0.0.1:8080/api/v1/health

# Espera y verificación en background
timeout 30 --wait-for "HTTP/1.1 200 OK" "http://127.0.0.1:8080/api/v1/health"
```

### Paso 4: Listar endpoints disponibles post-reinicio

Una vez confirmado que el servidor responde, se pueden listar los rutas disponibles para confirmar que no hay errores de inicialización:

```bash
python -c "
import requests

# Endpoint de salud
r = requests.get('http://127.0.0.1:8080/api/v1/health', timeout=5)
print(f'Status health: {r.status_code}')
if r.status_code == 200:
    data = r.json()
    print(f'Modelos disponibles (local-ai): {data.get(\"models\", [])[:3]}')  # Mostrar primeros 3 modelos
    
# Endpoint de proyectos (sin parámetros, lista vacía esperada)
r = requests.get('http://127.0.0.1:8080/api/v1/projects', timeout=5, headers={'Origin': 'http://localhost:5174'})
if r.status_code == 200:
    projects = r.json().get('items', [])
    print(f'Proyectos registrados (total): {r.json().get(\"total\", 0)}')
    
# Verificar que workspaces y tasks endpoints existen (sin ID válido, deben devolver 404)
import urllib.request
try:
    req = urllib.request.Request('http://127.0.0.1:8080/api/v1/projects/00000000-0000-0000-0000-000000000001/workspaces', method='GET')
    r = urllib.request.urlopen(req, timeout=5)
    print('✅ Endpoint /projects/{id}/workspaces respondió')
except Exception as e:
    print(f'⚠️ Endpoint workspace devolverá 404 para ID inválido (esperado): {e}')
"
```

**Validación esperada:**
- `health` endpoint → HTTP 200 con JSON válido
- `projects` endpoint → HTTP 200 con objeto `{items: [], total: 0}`
- Endpoints CRUD funcionales (devuelven 404 para IDs inválidos, no crash)

---

## 4. Si el Reinicio Falla

### Causa A: Error de importación al iniciar uvicorn

**Sintoma:** El proceso empieza pero muere inmediatamente con stack trace en logs.

**Acciones:**
```bash
# Leer log completo del intento fallido (si existe)
type "I:\PROYECTOS\SoftwareFactory_SaturNexus\backend\server.log" 2>$null

# Verificar que los módulos de proyecto existen y son ejecutables
python -c "import app; import app.api.main; print('Módulos importados correctamente')"

# Si hay errores de SQLAlchemy (migraciones no aplicadas)
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus"
alembic upgrade head  # Verificar migraciones pendientes
```

### Causa B: Conflicto de puertos

**Sintoma:** Error "Address already in use" al iniciar uvicorn.

**Acciones:**
```bash
# Identificar el proceso que usa el puerto 8080
netstat -ano | findstr ":8080"

# Terminar ese proceso específico (obtenga el PID del output)
taskkill /F /PID <PID> /IM python.exe

# Esperar 2 segundos y reiniciar uvicorn
timeout /t 3 /nobreak
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus"
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8080
```

### Causa C: Problemas de SQLite/Migraciones

**Sintoma:** Error `AlembicError` al intentar abrir base de datos o migraciones pendientes.

**Acciones:**
```bash
# Verificar estado de Alembic
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus"
alembic history  # Listar migraciones aplicadas/pendientes
alembic current   # Estado actual

# Si hay migraciones pendientes, aplicarlas
alembic upgrade head

# Si hay corrupt data (raro pero posible)
python -c "
from sqlalchemy import create_engine, text
engine = create_engine('sqlite:///data/database/saturn_nexus.sqlite3')
with engine.connect() as conn:
    result = conn.execute(text('SELECT * FROM alembic_version'))
    version = result.fetchone()
    print(f'Alembic version actual: {version[0] if version else \"NO CONFIGURADO\"}')
"

# Verificar migraciones aplicadas
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus"
alembic history | findstr "0011_task_workspace_association"
```

### Causa D: Error en la configuración de Uvicorn

**Sintoma:** La aplicación no puede inicializar FastAPI por error de configuración.

**Acciones:**
```bash
# Verificar el file de main.py que configura FastAPI (D.O.S.053-062 verifican su existencia)
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus/backend/app"
type app/api/main.py 2>$null

# Si hay errores sintácticos en Python, el script fallará al importar
python -c "import app.api.main; print('Main mod loaded')"  # Verificar sin crash inicial
```

---

## 5. Post-Reinicio: Listo para D.O.S.063

Una vez confirmado que el servidor responde a `GET /api/v1/health`:

1. **Confirmar estado:** Los endpoints de proyectos/workspaces/tasks deben ser accesibles (404 para IDs inválidos, no crash)
2. **Ejecutar D.O.S.063:** Registrar proyecto TaxCalculator vía endpoint CRUD verificado en D.O.S.062
3. **Crear workspace:** Asociado al proyecto correcto con ruta correcta
4. **Crear tarea T1:** Incluir `workspace_id` implícito en la creación de tarea
5. **Validar asociaciones:** Comprobar que todos los identificadores son UUID válidos y que las relaciones son correctas

---

## 6. Veredicto Esperado

**Caso A (Servidor reiniciado exitosamente):** `READY_FOR_DOS_063_EXECUTION`  
- Backend API respondiendo HTTP 200
- Endpoints CRUD funcionales
- Base de datos intacta
- PI + Ollama disponibles
- TaxCalculator README.md listo como contexto inicial

**Caso B (Servidor NO puede reiniciarse):** `BLOCKED - CRITICO`  
- Servidor backend inoperante tras múltiples intentos
- Posible problema con el entorno Python, permisos de archivos, o dependencias faltantes
- Se requiere intervención externa (verificar D.O.S.053 para errores previos en arranque)

**Causa más probable del fallo inicial:** El proceso uvicorn anterior dejó un archivo de log (`server.log`) incompleto o quedó bloqueando algún recurso que impide reiniciar correctamente.

---

*Documento generado: D.O.S.064-REINICIO-SERVIDOR-API.md  
Objetivo: Reactivar backend API para permitir ejecución de D.O.S.063 (registro TaxCalculator)*