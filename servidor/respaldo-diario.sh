#!/bin/sh
# Copia cifrada de la base todos los días a la hora indicada (BITACORA_RESPALDO_HORA, 02:00 si no se indica).
# Corre dentro del contenedor «respaldo» (docker-compose.yml). Ver bitacora/datos/respaldo_servidor.py.
set -u
HORA="${BITACORA_RESPALDO_HORA:-02:00}"
echo "Copias diarias a las ${HORA} en /respaldos."
python -m bitacora respaldar --carpeta /respaldos || echo "La copia inicial falló; se reintenta a la hora indicada."
while true; do
    ahora=$(date +%s)
    proxima=$(date -d "today ${HORA}" +%s)
    [ "$proxima" -le "$ahora" ] && proxima=$(date -d "tomorrow ${HORA}" +%s)
    sleep $((proxima - ahora))
    python -m bitacora respaldar --carpeta /respaldos || echo "La copia de hoy falló."
done
