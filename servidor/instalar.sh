#!/usr/bin/env bash
# Instalador de la bitácora vehicular en un servidor Linux con Docker (F9).
#   cd servidor && ./instalar.sh
# Se puede correr otra vez para actualizar: no cambia servidor/.env ni los certificados que ya existan.
# Servidor sin internet: cargue antes la imagen (docker load -i bitacora-vehicular.tar) y use
#   SIN_CONSTRUIR=1 ./instalar.sh
set -euo pipefail
cd "$(dirname "$0")"

aviso() { printf '\n== %s\n' "$*"; }
falla() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
clave_al_azar() { head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32; }
poner() {   # poner VARIABLE valor  -> escribe o reemplaza la línea en .env sin pasar el valor por sed
    python3 - "$1" "$2" <<'PY'
import sys, pathlib
var, valor = sys.argv[1], sys.argv[2]
p = pathlib.Path(".env"); lineas = p.read_text().splitlines()
nueva = f"{var}={valor}"
for i, l in enumerate(lineas):
    if l.startswith(f"{var}=") or l.startswith(f"# {var}="):
        lineas[i] = nueva; break
else:
    lineas.append(nueva)
p.write_text("\n".join(lineas) + "\n")
PY
}
valor() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }

# --- 1. Requisitos ---------------------------------------------------------------------------------------------
command -v docker >/dev/null || falla "Falta Docker. Instálelo (https://docs.docker.com/engine/install/) y vuelva a correr."
docker compose version >/dev/null 2>&1 || falla "Falta Docker Compose v2 (docker compose)."
docker info >/dev/null 2>&1 || falla "Este usuario no puede usar Docker. Use sudo o agréguelo al grupo docker."
command -v openssl >/dev/null || falla "Falta openssl."
command -v python3 >/dev/null || falla "Falta python3 (solo para preparar la configuración)."

# --- 2. Configuración (servidor/.env) --------------------------------------------------------------------------
if [ ! -f .env ]; then
    aviso "Configuración inicial"
    umask 077
    cp env.ejemplo .env
    poner BITACORA_DB_CLAVE "$(clave_al_azar)"
    poner MARIADB_CLAVE_ROOT "$(clave_al_azar)"
    read -rp "Correo institucional del primer administrador: " correo
    [[ "$correo" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || falla "Correo no válido."
    poner BITACORA_ADMIN_INICIAL "$correo"
    read -rp "Dirección del directorio activo (p. ej. ldaps://dc1.dominio.local:636): " ldap
    [[ "$ldap" =~ ^ldaps?:// ]] || falla "La dirección debe empezar con ldaps://"
    poner BITACORA_LDAP_URL "$ldap"
    [[ "$ldap" =~ ^ldap:// ]] && poner BITACORA_LDAP_STARTTLS 1
    read -rp "Dominio(s) de correo admitidos, separados por comas: " dominios
    [ -n "$dominios" ] || falla "Falta el dominio de correo."
    poner BITACORA_LDAP_DOMINIOS "$dominios"
    while true; do
        read -rsp "Contraseña para cifrar las copias diarias (mínimo 10 caracteres): " c1; echo
        read -rsp "Repítala: " c2; echo
        [ "$c1" = "$c2" ] && [ ${#c1} -ge 10 ] && break
        echo "No coinciden o es muy corta. Intente de nuevo."
    done
    poner BITACORA_RESPALDO_CLAVE "$c1"
    unset c1 c2
    chmod 600 .env
    echo "Configuración guardada en servidor/.env (solo la lee este usuario)."
    echo "Si el directorio necesita cuenta de servicio, complete BITACORA_LDAP_BASE/CUENTA/CLAVE_CUENTA en .env."
else
    echo "servidor/.env ya existe: se usa tal cual."
fi
chmod 600 .env

# --- 3. Certificados ---------------------------------------------------------------------------------------------
mkdir -p certificados respaldos
chmod 755 certificados                       # la app (usuario 10001) lee el certificado del directorio
chmod 700 respaldos
if [ ! -f certificados/servidor.crt ] || [ ! -f certificados/servidor.key ]; then
    aviso "Certificado HTTPS"
    nombre="$(hostname -f 2>/dev/null || hostname)"
    ips="$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9.]+$' | sed 's/^/IP:/' | paste -sd, -)"
    san="DNS:${nombre}${ips:+,${ips}}"
    openssl req -x509 -newkey rsa:3072 -nodes -days 825 -sha256 \
        -keyout certificados/servidor.key -out certificados/servidor.crt \
        -subj "/CN=${nombre}" -addext "subjectAltName=${san}" -addext "extendedKeyUsage=serverAuth" 2>/dev/null
    chmod 600 certificados/servidor.key
    echo "Se creó un certificado provisional para ${san}."
    echo "El navegador mostrará una advertencia hasta reemplazarlo por uno de la institución"
    echo "(certificados/servidor.crt y certificados/servidor.key) y volver a correr ./instalar.sh."
fi
ca="$(valor BITACORA_LDAP_CA)"
if [ "$ca" = "/certificados/directorio-ca.pem" ] && [ ! -f certificados/directorio-ca.pem ]; then
    aviso "Falta el certificado del directorio"
    echo "Copie el certificado de la entidad que firmó el del directorio en servidor/certificados/directorio-ca.pem."
    echo "Hasta entonces la app no deja entrar a nadie (lo indica en pantalla)."
fi
[ -f certificados/directorio-ca.pem ] && chmod 644 certificados/directorio-ca.pem
[ -f certificados/servidor.crt ] && chmod 644 certificados/servidor.crt

# --- 4. Construir y arrancar -------------------------------------------------------------------------------------
if [ "${SIN_CONSTRUIR:-}" = "1" ]; then
    docker image inspect bitacora-vehicular:local >/dev/null 2>&1 || falla "No está cargada la imagen bitacora-vehicular:local."
else
    aviso "Construyendo la imagen (la primera vez tarda unos minutos)"
    docker compose build app
fi
# La copia diaria corre con el usuario 10001 de la imagen: la carpeta de respaldos debe ser suya.
docker run --rm --user 0 -v "$PWD/respaldos:/r" --entrypoint chown bitacora-vehicular:local 10001:10001 /r
aviso "Arrancando"
docker compose up -d --no-build

for _ in $(seq 1 60); do
    estado="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q app)" 2>/dev/null || true)"
    [ "$estado" = "healthy" ] && break
    sleep 3
done
[ "${estado:-}" = "healthy" ] || falla "La app no arrancó. Revise: docker compose logs app"

puerto="$(valor BITACORA_PUERTO)"
aviso "Listo"
echo "Abra https://$(hostname -f 2>/dev/null || hostname):${puerto:-8641} desde las computadoras de la intranet."
echo "Copias diarias cifradas en servidor/respaldos. Estado: docker compose ps · Registros: docker compose logs"
