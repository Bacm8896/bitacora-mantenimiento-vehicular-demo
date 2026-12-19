"""Copias de seguridad del servidor (F9), cifradas con la misma contraseña y el mismo formato que el respaldo de la
app (AES-256-GCM, clave derivada con scrypt).

Cada día deja en la carpeta de respaldos:
- `bitacora-AAAAMMDD-HHMM.respaldo`: los datos de la bitácora. Se restaura desde la app (Ajustes → Respaldo).
- `bitacora-AAAAMMDD-HHMM.sql.cifrado` (solo con MariaDB): la base completa con `mariadb-dump`, incluidos usuarios
  y registro de accesos. Es para que TI recupere el servidor entero (`python -m bitacora descifrar`).

La contraseña va en `BITACORA_RESPALDO_CLAVE` (mínimo 10 caracteres) y nunca se escribe en la carpeta. Se guardan
`BITACORA_RESPALDO_DIAS` días (30 si no se indica).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import URL

from bitacora.datos import db, respaldo

DIAS_POR_DEFECTO = 30
EXTENSIONES = (".respaldo", ".sql.cifrado")


class ErrorRespaldo(RuntimeError):
    pass


def contrasena() -> str:
    clave = os.environ.get("BITACORA_RESPALDO_CLAVE", "")
    if len(clave) < respaldo.MINIMO_CONTRASENA:
        raise ErrorRespaldo(f"Falta BITACORA_RESPALDO_CLAVE (al menos {respaldo.MINIMO_CONTRASENA} caracteres).")
    return clave


def dias() -> int:
    try:
        return max(1, int(os.environ.get("BITACORA_RESPALDO_DIAS", DIAS_POR_DEFECTO)))
    except ValueError:
        return DIAS_POR_DEFECTO


def _escribir(destino: Path, contenido: bytes) -> None:
    """Escribe con permisos solo para el dueño y en un paso: una copia a medias nunca queda con el nombre final."""
    temporal = destino.with_name(destino.name + ".tmp")
    fd = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(contenido)
    os.replace(temporal, destino)


def volcado_mariadb(url: URL, programa: str | None = None, timeout: int = 600) -> str:
    """Texto SQL de toda la base con mariadb-dump. La contraseña se pasa por el entorno, no en la línea de órdenes
    (allí la vería cualquiera que liste los procesos)."""
    programa = programa or shutil.which("mariadb-dump") or shutil.which("mysqldump")
    if not programa:
        raise ErrorRespaldo("No está instalado mariadb-dump.")
    orden = [programa, "--single-transaction", "--routines", "--triggers", "--default-character-set=utf8mb4",
             "-h", url.host or "localhost", "-P", str(url.port or 3306), "-u", url.username or "", url.database or ""]
    entorno = {**os.environ, "MYSQL_PWD": url.password or ""}
    try:
        r = subprocess.run(orden, capture_output=True, text=True, timeout=timeout, env=entorno)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ErrorRespaldo(f"No se pudo copiar la base: {exc}") from exc
    if r.returncode != 0:
        raise ErrorRespaldo(f"mariadb-dump terminó con error: {r.stderr.strip()[:300]}")
    return r.stdout


def respaldar(carpeta: str | Path, ruta_db: str | None = None, ahora: datetime | None = None,
              programa_volcado: str | None = None) -> list[Path]:
    """Hace las copias del momento, borra las que pasaron de los días a conservar y devuelve las creadas."""
    clave = contrasena()
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ahora = ahora or datetime.now()
    base = carpeta / f"bitacora-{ahora:%Y%m%d-%H%M}"
    url = db.url_db(ruta_db)
    motor = db.crear_motor(url, preparar=False)
    creados = []
    try:
        with db.sesion(motor) as s:          # solo lee: no necesita usuario
            datos = respaldo.exportar_cifrado(s, clave)
        destino = base.with_suffix(".respaldo")
        _escribir(destino, datos)
        creados.append(destino)
        if db.es_mariadb(url):
            destino = base.with_name(base.name + ".sql.cifrado")
            _escribir(destino, respaldo.cifrar(volcado_mariadb(url, programa_volcado), clave))
            creados.append(destino)
    finally:
        motor.dispose()
    depurar(carpeta, ahora)
    return creados


def depurar(carpeta: Path, ahora: datetime | None = None) -> list[Path]:
    """Borra las copias más antiguas que los días a conservar. Solo toca archivos con nombre de copia."""
    limite = (ahora or datetime.now()) - timedelta(days=dias())
    borrados = []
    for archivo in Path(carpeta).glob("bitacora-*"):
        if not archivo.name.endswith(EXTENSIONES):
            continue
        try:
            fecha = datetime.strptime(archivo.name[len("bitacora-"):len("bitacora-") + 13], "%Y%m%d-%H%M")
        except ValueError:
            continue
        if fecha < limite:
            archivo.unlink()
            borrados.append(archivo)
    return borrados


def descifrar_archivo(origen: str | Path, clave: str | None = None) -> str:
    return respaldo.descifrar(Path(origen).read_bytes(), clave or contrasena())
