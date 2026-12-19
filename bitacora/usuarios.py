"""Usuarios de la app en el servidor y registro de accesos.

Se entra con el correo institucional (la contraseña la comprueba el directorio de la institución, F8); aquí solo se
decide quién puede entrar y con qué rol. Los usuarios no se borran: se desactivan, para que la bitácora de
cambios siga diciendo quién fue.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, func, select

from bitacora.dominio.modelos import Acceso, Evento, Rol, Usuario
from bitacora.seguridad import SISTEMA, Identidad, Permiso, asignar, exigir, identidad
from bitacora.servicios import ErrorValidacion

DIAS_ACCESOS = 365                 # el registro de accesos se conserva un año
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalizar_correo(correo: str) -> str:
    return (correo or "").strip().lower()


def _validar_correo(correo: str) -> str:
    correo = normalizar_correo(correo)
    if not _CORREO.match(correo):
        raise ErrorValidacion([f"«{correo}» no es un correo válido."])
    return correo


def listar(s: Session) -> list[Usuario]:
    return list(s.exec(select(Usuario).order_by(Usuario.activo.desc(), Usuario.correo)))


def buscar(s: Session, correo: str) -> Usuario | None:
    return s.exec(select(Usuario).where(Usuario.correo == normalizar_correo(correo))).first()


def identidad_de(u: Usuario, ip: str = "") -> Identidad:
    return Identidad(correo=u.correo, nombre=u.nombre or u.correo, rol=u.rol, ip=ip)


def _admins_activos(s: Session) -> int:
    return s.exec(select(func.count()).select_from(Usuario)
                  .where(Usuario.rol == Rol.admin, Usuario.activo == True)).one()  # noqa: E712


def _evento(s: Session, u: Usuario, accion: str, **detalle) -> None:
    s.add(Evento(entidad="usuario", entidad_id=u.id, accion=accion, detalle={"correo": u.correo, **detalle}))


def crear(s: Session, correo: str, nombre: str = "", rol: Rol = Rol.lector) -> Usuario:
    exigir(s, Permiso.administrar)
    correo = _validar_correo(correo)
    if buscar(s, correo):
        raise ErrorValidacion([f"Ya existe el usuario {correo}."])
    u = Usuario(correo=correo, nombre=(nombre or "").strip(), rol=Rol(rol))
    s.add(u)
    s.flush()
    _evento(s, u, "crear", rol=u.rol.value)
    s.commit()
    return u


def _usuario(s: Session, usuario_id: int) -> Usuario:
    u = s.get(Usuario, usuario_id)
    if u is None:
        raise ErrorValidacion([f"No existe el usuario {usuario_id}."])
    return u


def _cuida_ultimo_admin(s: Session, u: Usuario) -> None:
    if u.rol == Rol.admin and u.activo and _admins_activos(s) <= 1:
        raise ErrorValidacion(["Debe quedar al menos un administrador activo."])


def cambiar_rol(s: Session, usuario_id: int, rol: Rol) -> Usuario:
    exigir(s, Permiso.administrar)
    u = _usuario(s, usuario_id)
    rol = Rol(rol)
    if u.rol == rol:
        return u
    if rol != Rol.admin:
        _cuida_ultimo_admin(s, u)
    antes = u.rol.value
    u.rol = rol
    s.add(u)
    _evento(s, u, "cambiar_rol", antes=antes, despues=rol.value)
    s.commit()
    return u


def activar(s: Session, usuario_id: int, activo: bool) -> Usuario:
    exigir(s, Permiso.administrar)
    u = _usuario(s, usuario_id)
    if u.activo == activo:
        return u
    if not activo:
        _cuida_ultimo_admin(s, u)
    u.activo = activo
    s.add(u)
    _evento(s, u, "activar" if activo else "desactivar")
    s.commit()
    return u


def asegurar_admin_inicial(s: Session, correo: str | None = None) -> Usuario | None:
    """Si no hay ningún usuario, crea el primer administrador con `correo` (o BITACORA_ADMIN_INICIAL).
    No hace nada si ya hay usuarios o si no se indicó el correo."""
    correo = correo or os.environ.get("BITACORA_ADMIN_INICIAL", "")
    if not correo.strip() or s.exec(select(Usuario).limit(1)).first() is not None:
        return None
    previa = identidad(s)
    asignar(s, SISTEMA)
    try:
        return crear(s, correo, rol=Rol.admin)
    finally:
        asignar(s, previa)


def registrar_acceso(s: Session, correo: str, resultado: str, ip: str = "", detalle: str = "") -> None:
    """Deja constancia de un intento de entrada o de una salida (se permite sin identidad)."""
    s.add(Acceso(correo=normalizar_correo(correo), resultado=resultado, ip=ip or "", detalle=detalle or ""))
    s.commit()


def accesos(s: Session, limite: int = 200) -> list[Acceso]:
    return list(s.exec(select(Acceso).order_by(Acceso.momento.desc(), Acceso.id.desc()).limit(limite)))


def depurar_accesos(s: Session, ahora: datetime | None = None, dias: int = DIAS_ACCESOS) -> int:
    """Borra los registros de acceso de más de `dias` días. Solo administrador (o el sistema). Devuelve cuántos."""
    exigir(s, Permiso.administrar)
    limite = ((ahora or datetime.now()).astimezone() - timedelta(days=dias)).replace(tzinfo=None)  # hora local
    n = s.connection().execute(delete(Acceso).where(Acceso.momento < limite)).rowcount
    if n:
        s.add(Evento(entidad="acceso", entidad_id=None, accion="depurar", detalle={"borrados": n, "dias": dias}))
    s.commit()
    return n
