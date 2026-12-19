@echo off
rem Bitacora de Mantenimiento Vehicular: instala la primera vez y abre la app en el navegador.
rem   iniciar.bat        -> base real (datos\bitacora.db), http://localhost:8641
rem   iniciar.bat demo   -> modo demostracion con datos ficticios, http://localhost:8642
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Bitacora vehicular

set "PUERTO=8641"
if /i "%~1"=="demo" (
    set "BITACORA_DEMO=1"
    set "PUERTO=8642"
    title Bitacora vehicular - DEMOSTRACION
)

rem Si ya esta abierta, solo se muestra en el navegador. Si otro programa usa el puerto, se prueba el
rem siguiente de la misma paridad (real: 8641, 8643...; demo: 8642, 8644...) para no cruzar real y demo.
set /a "INTENTOS=0"
:probar_puerto
powershell -NoProfile -ExecutionPolicy Bypass -File "herramientas\puerto.ps1" -Puerto %PUERTO% -Raiz "%CD%"
if errorlevel 2 goto :puerto_ocupado
if not errorlevel 1 (
    start "" "http://localhost:%PUERTO%"
    exit /b 0
)
goto :puerto_libre
:puerto_ocupado
set /a "INTENTOS+=1"
if %INTENTOS% geq 10 (
    echo.
    echo  No hay un puerto libre entre los probados. Cierre algun programa y vuelva a abrir la bitacora.
    pause
    exit /b 1
)
echo  El puerto %PUERTO% lo usa otro programa; se prueba otro.
set /a "PUERTO+=2"
goto :probar_puerto
:puerto_libre

rem Se instala la primera vez y de nuevo cuando cambia requirements.txt (p. ej. al actualizar la app).
fc /b requirements.txt ".venv\instalado.ok" >nul 2>&1
if errorlevel 1 (
    call :instalar
    if errorlevel 1 goto :fallo
)

echo.
echo  Bitacora vehicular abierto en http://localhost:%PUERTO%
echo  No cierre esta ventana mientras use la app. Para salir, cierrela.
echo.
if not defined BITACORA_SIN_NAVEGADOR start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 90; $i++) { try { Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:%PUERTO%/_stcore/health' -TimeoutSec 1 | Out-Null; Start-Process 'http://localhost:%PUERTO%'; break } catch { Start-Sleep -Seconds 1 } }"
".venv\Scripts\python.exe" -m streamlit run app\inicio.py --server.port %PUERTO%
exit /b %errorlevel%


:instalar
echo.
echo  Se instala lo necesario (unos minutos, solo la primera vez o tras una actualizacion).
echo.
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY (
    where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo  No se encontro Python. Instale Python 3.11 o superior desde python.org
    echo  marcando "Add python.exe to PATH", y vuelva a abrir este archivo.
    exit /b 1
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo  Se necesita Python 3.11 o superior.
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 exit /b 1
)
if exist "paquetes\" (
    echo  Instalando desde la carpeta paquetes\, sin internet...
    ".venv\Scripts\python.exe" -m pip install --no-index --find-links paquetes -r requirements.txt
) else (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
)
if errorlevel 1 exit /b 1
copy /y requirements.txt ".venv\instalado.ok" >nul
if not defined BITACORA_SIN_ACCESOS powershell -NoProfile -ExecutionPolicy Bypass -File "herramientas\crear_acceso_directo.ps1"
exit /b 0


:fallo
echo.
echo  No se pudo instalar. Revise los mensajes de arriba o consulte docs\manual.md (Problemas frecuentes).
pause
exit /b 1
