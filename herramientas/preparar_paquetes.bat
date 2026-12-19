@echo off
rem Descarga los paquetes de la app en la carpeta paquetes\ para instalar en una computadora SIN internet.
rem Ejecutar en una computadora CON internet que tenga la misma version de Python (3.11, 64 bits) y Windows;
rem luego copiar la carpeta completa del proyecto (con paquetes\) y abrir iniciar.bat.
setlocal
cd /d "%~dp0.."
set "PY=py -3"
where py >nul 2>&1 || set "PY=python"
%PY% -m pip download --only-binary=:all: -r requirements.txt -d paquetes
if errorlevel 1 (
    echo No se pudieron descargar los paquetes.
    pause
    exit /b 1
)
%PY% -m pip download --only-binary=:all: pip setuptools wheel -d paquetes
echo.
echo Listo: paquetes\ tiene todo lo necesario para instalar sin internet.
pause
