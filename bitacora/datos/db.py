"""Conexión a la base: SQLite en la computadora (por defecto) o MariaDB en el servidor.

Qué base se usa, en este orden:
- `BITACORA_DB_URL`: dirección completa, p. ej. `mariadb+pymysql://bitacora@servidor:3306/bitacora`.
  La contraseña puede ir aparte en `BITACORA_DB_CLAVE` (así no hay que escaparla dentro de la dirección).
- `BITACORA_DB`: ruta de un archivo SQLite.
- Por defecto: `datos/bitacora.db`.

El esquema lo crean y actualizan las migraciones de Alembic (`bitacora/datos/migraciones/`). Para cambiar una
tabla: se cambia el modelo y se agrega una migración nueva (ver docs/base-de-datos.md).
"""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine, URL, make_url
from sqlmodel import Session, create_engine

from bitacora import seguridad
from bitacora.dominio import modelos  # noqa: F401  (registra las tablas)

RAIZ = Path(__file__).resolve().parents[2]
MIGRACIONES = Path(__file__).resolve().parent / "migraciones"


def ruta_db_por_defecto() -> Path:
    return Path(os.environ.get("BITACORA_DB", RAIZ / "datos" / "bitacora.db"))


def url_db(ruta: str | Path | None = None) -> URL:
    """Dirección de la base. `ruta` puede ser un archivo SQLite, `":memory:"` o una dirección completa;
    sin `ruta`, según las variables de entorno (ver arriba)."""
    if ruta is None and os.environ.get("BITACORA_DB_URL"):
        ruta = os.environ["BITACORA_DB_URL"]
    if ruta == ":memory:":
        return make_url("sqlite://")
    if isinstance(ruta, str) and "://" in ruta:
        url = make_url(ruta)
        if es_sqlite(url):
            return url
        clave = os.environ.get("BITACORA_DB_CLAVE")
        if clave and not url.password:
            url = url.set(password=clave)
        if es_mariadb(url):
            url = url.update_query_dict({"charset": "utf8mb4"})
        return url
    ruta = Path(ruta) if ruta else ruta_db_por_defecto()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    return make_url(f"sqlite:///{ruta}")


def _url(url_o_motor) -> URL:
    if isinstance(url_o_motor, Engine):
        return url_o_motor.url
    return url_o_motor if isinstance(url_o_motor, URL) else make_url(str(url_o_motor))


def es_sqlite(url_o_motor) -> bool:
    return _url(url_o_motor).get_backend_name() == "sqlite"


def es_mariadb(url_o_motor) -> bool:
    return _url(url_o_motor).get_backend_name() in ("mariadb", "mysql")


def ruta_sqlite(url_o_motor) -> Path | None:
    """Archivo de la base si es SQLite en disco; None si es MariaDB o una base en memoria."""
    url = _url(url_o_motor)
    return Path(url.database) if es_sqlite(url) and url.database else None


def describir(url_o_motor) -> str:
    """Dirección para mostrar o registrar, sin contraseña."""
    return _url(url_o_motor).render_as_string(hide_password=True)


def crear_motor(ruta: str | Path | URL | None = None, preparar: bool = True) -> Engine:
    """Motor listo para usar. `ruta=":memory:"` para pruebas; sin ruta, según las variables de entorno.
    Con `preparar=True` crea o actualiza las tablas (migraciones)."""
    url = ruta if isinstance(ruta, URL) else url_db(ruta)
    if es_sqlite(url):
        motor = create_engine(url, connect_args={"check_same_thread": False})
        en_disco = bool(url.database)

        @event.listens_for(motor, "connect")
        def _pragmas(conexion, _registro):  # integridad referencial y escrituras seguras
            cursor = conexion.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            if en_disco:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()
    else:
        # pre_ping y recycle: el servidor cierra las conexiones que pasan mucho tiempo sin uso
        motor = create_engine(url, pool_pre_ping=True, pool_recycle=3600)
    if preparar:
        preparar_esquema(motor)
    return motor


def _config_alembic(conexion):
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRACIONES))
    cfg.attributes["connection"] = conexion
    return cfg


def preparar_esquema(motor: Engine) -> None:
    """Deja la base en la última versión del esquema. Sirve para una base vacía y para una base SQLite de la
    versión 1.0.0 (sin control de versiones): la primera migración crea lo que falte sin tocar los datos."""
    from alembic import command
    with motor.begin() as cx:
        command.upgrade(_config_alembic(cx), "head")


def version_esquema(motor: Engine) -> str | None:
    from alembic.runtime.migration import MigrationContext
    with motor.connect() as cx:
        return MigrationContext.configure(cx).get_current_revision()


def sesion(motor, identidad: "seguridad.Identidad | None" = None) -> Session:
    """Sesión de trabajo. `identidad` es quién la usa: sin ella solo se puede leer (ver bitacora/seguridad.py)."""
    return seguridad.asignar(Session(motor, expire_on_commit=False), identidad)
