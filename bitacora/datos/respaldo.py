"""Respaldo y restauración de toda la base.

- Respaldo para llevar o guardar: JSON cifrado con contraseña (AES-256-GCM, clave derivada con scrypt). Sin la
  contraseña no se puede leer ni restaurar; si se pierde, el respaldo es irrecuperable.
- Usuarios y registro de accesos NO van en el respaldo: son de cada servidor. Restaurar un respaldo no cambia quién
  puede entrar ni borra el registro de accesos.
- Copia automática diaria: copia de la base SQLite en `datos/respaldos/` (misma carpeta protegida que la base),
  se conservan las últimas COPIAS_A_CONSERVAR.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

from sqlmodel import Session, SQLModel

import bitacora

FORMATO = "bitacora-vehicular/respaldo"
MAGIA = b"BVEH-R1"                 # cabecera del archivo cifrado
COPIAS_A_CONSERVAR = 14
MINIMO_CONTRASENA = 10


# Tablas de seguridad: no se exportan ni se reemplazan al restaurar (ver arriba).
TABLAS_SEGURIDAD = {"usuario", "acceso"}
# Eventos de la bitácora de cambios que son de la seguridad del servidor (alta de usuarios, cambios de rol,
# depuración de accesos). Una base que solo tiene estos eventos cuenta como vacía (p. ej. el servidor recién
# instalado con su primer administrador), y al restaurar o traspasar se conservan.
ENTIDADES_SEGURIDAD = ("usuario", "acceso")


class ContrasenaIncorrecta(ValueError):
    pass


def tablas_de_datos():
    return [t for t in SQLModel.metadata.sorted_tables if t.name not in TABLAS_SEGURIDAD]


def _a_json(valor):
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    return valor


def exportar(sesion: Session) -> dict:
    tablas = {}
    for tabla in tablas_de_datos():
        filas = sesion.connection().execute(tabla.select()).mappings().all()
        tablas[tabla.name] = [{k: _a_json(v) for k, v in fila.items()} for fila in filas]
    return {"formato": FORMATO, "version_app": bitacora.__version__, "fecha": datetime.now().astimezone().isoformat(),
            "tablas": tablas}


def exportar_texto(sesion: Session) -> str:
    return json.dumps(exportar(sesion), ensure_ascii=False, indent=1)


def _tipo_python(col):
    tipo = getattr(col.type, "impl_instance", col.type)     # UTCDateTime de SQLModel decora un DateTime
    try:
        return tipo.python_type
    except NotImplementedError:
        return None


def _desde_json(tabla, fila: dict) -> dict:
    salida = {}
    for col in tabla.columns:
        if col.name not in fila:
            continue
        v = fila[col.name]
        tipo = _tipo_python(col)
        if isinstance(v, str) and tipo is datetime:
            v = datetime.fromisoformat(v)
        elif isinstance(v, str) and tipo is date:
            v = date.fromisoformat(v)
        salida[col.name] = v
    return salida


def _filas_de_datos(tabla):
    """Consulta de las filas que cuentan como datos (en `evento`, sin los eventos de seguridad)."""
    q = tabla.select()
    if tabla.name == "evento":
        q = q.where(tabla.c.entidad.not_in(ENTIDADES_SEGURIDAD))
    return q


def vacia(sesion: Session) -> bool:
    cx = sesion.connection()
    return all(cx.execute(_filas_de_datos(t).limit(1)).first() is None for t in tablas_de_datos())


def _clave(contrasena: str, sal: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=sal, length=32, n=2 ** 15, r=8, p=1).derive(contrasena.encode("utf-8"))


def cifrar(texto: str, contrasena: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if len(contrasena) < MINIMO_CONTRASENA:
        raise ValueError(f"La contraseña debe tener al menos {MINIMO_CONTRASENA} caracteres.")
    sal, nonce = os.urandom(16), os.urandom(12)
    return MAGIA + sal + nonce + AESGCM(_clave(contrasena, sal)).encrypt(nonce, texto.encode("utf-8"), MAGIA)


def es_cifrado(contenido: bytes) -> bool:
    return contenido.startswith(MAGIA)


def descifrar(contenido: bytes, contrasena: str) -> str:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not es_cifrado(contenido):
        raise ValueError("El archivo no es un respaldo cifrado de la bitácora vehicular.")
    cuerpo = contenido[len(MAGIA):]
    sal, nonce, datos = cuerpo[:16], cuerpo[16:28], cuerpo[28:]
    try:
        return AESGCM(_clave(contrasena, sal)).decrypt(nonce, datos, MAGIA).decode("utf-8")
    except InvalidTag as exc:
        raise ContrasenaIncorrecta("Contraseña incorrecta o archivo dañado.") from exc


def exportar_cifrado(sesion: Session, contrasena: str) -> bytes:
    return cifrar(exportar_texto(sesion), contrasena)


def leer_archivo(contenido: bytes, contrasena: str = "") -> dict:
    """Respaldo cifrado (pide contraseña) o JSON plano de versiones anteriores."""
    texto = descifrar(contenido, contrasena) if es_cifrado(contenido) else contenido.decode("utf-8")
    datos = json.loads(texto)
    if datos.get("formato") != FORMATO:
        raise ValueError("El archivo no es un respaldo de la bitácora vehicular.")
    return datos


def copia_diaria(ruta_db: str | Path, carpeta: str | Path | None = None, hoy: date | None = None) -> Path | None:
    """Copia consistente de la base SQLite (API de respaldo de SQLite), una por día. Devuelve la ruta si la creó.
    Solo para SQLite: con MariaDB las copias las hace el servidor."""
    if "://" in str(ruta_db):
        return None
    ruta_db = Path(ruta_db)
    if not ruta_db.exists():
        return None
    carpeta = Path(carpeta) if carpeta else ruta_db.parent / "respaldos"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{ruta_db.stem}-{(hoy or date.today()):%Y%m%d}.db"
    if destino.exists():
        return None
    origen = sqlite3.connect(ruta_db)
    copia = sqlite3.connect(destino)
    try:
        with copia:
            origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    copias = sorted(carpeta.glob(f"{ruta_db.stem}-*.db"))
    for vieja in copias[:-COPIAS_A_CONSERVAR]:
        vieja.unlink()
    return destino


def importar(sesion: Session, datos: dict | str, reemplazar: bool = False, registrar: bool = True) -> dict[str, int]:
    """Restaura un respaldo. Si la base tiene datos, exige `reemplazar=True` (borra todo antes). Solo un
    administrador. Queda un evento «restaurar» con quién lo hizo."""
    from bitacora.dominio.modelos import Evento
    from bitacora.seguridad import Permiso, exigir
    exigir(sesion, Permiso.administrar)
    if isinstance(datos, str):
        datos = json.loads(datos)
    if datos.get("formato") != FORMATO:
        raise ValueError("El archivo no es un respaldo de la bitácora vehicular.")
    if not vacia(sesion) and not reemplazar:
        raise ValueError("La base ya tiene datos: confirme que desea reemplazarlos.")
    cx = sesion.connection()
    evento = SQLModel.metadata.tables["evento"]
    # Los eventos de seguridad de este servidor se conservan: van después de los del respaldo, con nuevo número.
    propios = [dict(f) for f in cx.execute(evento.select().where(evento.c.entidad.in_(ENTIDADES_SEGURIDAD))
                                           .order_by(evento.c.id)).mappings()]
    for tabla in reversed(tablas_de_datos()):
        cx.execute(tabla.delete())
    cuentas = {}
    for tabla in tablas_de_datos():
        filas = [_desde_json(tabla, f) for f in datos["tablas"].get(tabla.name, [])]
        if filas:
            cx.execute(tabla.insert(), filas)
        cuentas[tabla.name] = len(filas)
    for fila in propios:
        fila.pop("id")
        cx.execute(evento.insert().values(**fila))
    if registrar:
        sesion.add(Evento(entidad="respaldo", entidad_id=None, accion="restaurar",
                          detalle={"version_app": datos.get("version_app", ""), "fecha": datos.get("fecha", "")}))
    sesion.commit()
    sesion.expire_all()
    return cuentas
