# Instalación de dependencias Python y diagnóstico TLS

Guía reutilizable para proyectos Python en Windows cuando `pip` no puede validar el certificado de PyPI. Mantiene activa la verificación TLS y evita cambiar la configuración global del equipo.

## Diagnóstico en Saturn Nexus

El informe inicial de Fundación 1A registra `CERTIFICATE_VERIFY_FAILED` al descargar dependencias desde PyPI. Eso identifica un fallo de confianza TLS en `pip`, no un fallo de FastAPI ni de la aplicación. La primera ejecución no conservó la cadena de certificados, por lo que la causa concreta no se podía determinar solo a partir de ese informe.

La inspección posterior sí identificó el motivo local: Windows validó PyPI mediante el certificado raíz `AVG Web/Mail Shield Root` (inspección TLS de AVG), mientras que `pip 24.0` no pudo construir una cadena confiable. `curl.exe` de Windows respondió HTTP 200 por TLS nativo de Windows. La reevaluación original de 1A había logrado instalar con `truststore`, pero un intento posterior de 1B volvió a fallar con la misma opción; por tanto, esa opción sola no resolvía de forma fiable la diferencia entre el almacén de Windows y el bundle de certificados usado por pip.

## Procedimiento recomendado en Windows

Para proyectos con Python 3.11 o superior, actualiza pip de forma segura antes de instalar dependencias:

1. Crea y activa el entorno virtual del proyecto.
2. Desde la raíz del repositorio, ejecuta el bootstrap usando el Python de ese entorno:

   ```powershell
   .\scripts\bootstrap-pip.ps1 -PythonPath .\backend\.venv\Scripts\python.exe
   ```

   El script descarga la metadata y el wheel oficial de pip usando el TLS validado por Windows, compara SHA-256 con la metadata autenticada de PyPI e instala el wheel localmente sin índice. No importa certificados, cambia la configuración global ni desactiva TLS.

3. Instala el proyecto desde el directorio que contiene `pyproject.toml`:

   ```powershell
   Set-Location backend
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```

En Saturn Nexus, se verificó que el bootstrap actualizó pip 24.0 a pip 26.3 y que la nueva versión consultó el índice de PyPI correctamente usando los certificados confiados por Windows. El script es reusable en otros repositorios Python: copia `scripts/bootstrap-pip.ps1` y conserva `curl.exe`/TLS de Windows como primer paso de bootstrap.

Si el bootstrap no funciona en otro equipo, revisa el intérprete y la configuración activa antes de continuar:

```powershell
python -m pip --version
python -m pip config debug
```

No publiques la salida de configuración sin revisarla: índices privados pueden incluir datos sensibles.

Si el Windows de ese equipo tampoco valida la conexión, solicita al administrador de red la CA aprobada e instálala mediante el procedimiento administrado. No descargues ni aceptes una CA desde un sitio no verificado. Si no se dispone de una cadena confiable, detén la instalación y registra el bloqueo como **ambiental**.

## Seguridad y validación

- No uses `--trusted-host`, no desactives la verificación TLS y no cambies `pip.ini` globalmente para evitar el error.
- No repitas indefinidamente una descarga que presenta el mismo fallo. Registra el comando, versión de Python/pip, etapa de descarga y error, y escala la CA al responsable de red.
- Cuando la instalación termine, valida desde el entorno virtual del proyecto con sus pruebas y comprobaciones de runtime. Distingue en el informe entre un rechazo funcional y una verificación **bloqueada por el entorno**.
- El bootstrap verifica la metadata y el wheel mediante TLS y SHA-256; no utiliza una URL o digest proporcionado por un canal no autenticado.
