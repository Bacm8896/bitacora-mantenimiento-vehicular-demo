"""Quién hace cada cambio y qué puede hacer.

Cada sesión de la base lleva la identidad de quien la usa (`db.sesion(motor, identidad)`). Antes de guardar,
`_revisar_cambios` comprueba los permisos para TODO lo que se va a escribir, venga de la interfaz, de la consola
o de una importación:

- Sin identidad no se guarda nada (solo se puede leer).
- `admin` (Administrador): todo. `editor` (Chofer): solo el uso diario (km y si se usó o no) y la gasolina.
  `lector` (Supervisor): solo consulta y genera reportes. Los nombres internos son los de la base (F7).
- `Evento` (bitácora de cambios) y `Acceso` (entradas y salidas) solo admiten filas nuevas: no se cambian ni se
  borran. Cada `Evento` nuevo queda firmado con el correo y la computadora (IP) de quien hizo el cambio.
- Se puede registrar un `Acceso` sin identidad (el intento de entrar ocurre antes de saber quién es).

Lo que no pasa por la sesión (borrados masivos de Core, como restaurar un respaldo o depurar accesos viejos)
pide el permiso de forma explícita con `exigir`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sqlalchemy import event
from sqlalchemy.orm import Session

from bitacora.dominio.modelos import Acceso, CargaCombustible, Evento, Rol, UsoDiario, Usuario


class Permiso(str, Enum):
    ver = "ver"
    registrar_uso = "registrar_uso"      # uso diario (km, si se usó o no) y gasolina
    editar = "editar"                    # todo lo demás: mantenimientos, contratos, vehículo...
    administrar = "administrar"


PERMISOS: dict[Rol, set[Permiso]] = {
    Rol.lector: {Permiso.ver},
    Rol.editor: {Permiso.ver, Permiso.registrar_uso},
    Rol.admin: set(Permiso),
}

NOMBRES_ROL = {Rol.admin: "Administrador", Rol.editor: "Chofer", Rol.lector: "Supervisor"}


class SinPermiso(PermissionError):
    """El usuario no tiene permiso para lo que intentó. Nada se guardó."""


@dataclass(frozen=True)
class Identidad:
    correo: str
    nombre: str
    rol: Rol
    ip: str = ""

    def puede(self, permiso: Permiso) -> bool:
        return permiso in PERMISOS[self.rol]


# Para la consola y tareas internas (traspaso, datos de demostración, depuración de accesos).
SISTEMA = Identidad(correo="sistema", nombre="Sistema", rol=Rol.admin)

_CLAVE = "bitacora.identidad"


def asignar(s: Session, identidad: Identidad | None) -> Session:
    if identidad is None:
        s.info.pop(_CLAVE, None)
    else:
        s.info[_CLAVE] = identidad
    return s


def identidad(s: Session) -> Identidad | None:
    return s.info.get(_CLAVE)


def puede(s: Session, permiso: Permiso) -> bool:
    ident = identidad(s)
    return ident is not None and ident.puede(permiso)


def exigir(s: Session, permiso: Permiso) -> Identidad:
    ident = identidad(s)
    if ident is None:
        raise SinPermiso("No se identificó al usuario: no se puede guardar.")
    if not ident.puede(permiso):
        raise SinPermiso(_mensaje(ident, permiso))
    return ident


def _mensaje(ident: Identidad, permiso: Permiso) -> str:
    if permiso is Permiso.administrar:
        return f"{ident.correo} no es administrador: solo un administrador puede hacer esto."
    if ident.puede(Permiso.registrar_uso):
        return f"{ident.correo} solo puede registrar el uso diario y la gasolina."
    return f"{ident.correo} tiene acceso de solo consulta: no puede registrar ni cambiar datos."


def _es_uso_o_gasolina(o, borrados: list) -> bool:
    """Registrar, corregir o anular un día o una carga (y su constancia). Borrar no: eso es de administrador."""
    if isinstance(o, Evento):
        return o.entidad in ("uso_diario", "combustible")
    return isinstance(o, (UsoDiario, CargaCombustible)) and o not in borrados


def _permiso_para(cambios: list, borrados: list) -> Permiso:
    if any(isinstance(o, Usuario) for o in cambios):
        return Permiso.administrar
    if all(_es_uso_o_gasolina(o, borrados) for o in cambios):
        return Permiso.registrar_uso
    return Permiso.editar


@event.listens_for(Session, "before_flush")
def _revisar_cambios(s: Session, _contexto, _instancias) -> None:
    nuevos, cambiados, borrados = list(s.new), list(s.dirty), list(s.deleted)
    # `dirty` incluye objetos sin cambios reales en columnas (solo relaciones tocadas): se filtran
    cambiados = [o for o in cambiados if s.is_modified(o, include_collections=False)]
    if not (nuevos or cambiados or borrados):
        return
    for o in cambiados + borrados:
        if isinstance(o, (Evento, Acceso)):
            raise SinPermiso("La bitácora de cambios y el registro de accesos no se pueden modificar ni borrar.")
    resto = [o for o in nuevos if not isinstance(o, Acceso)] + cambiados + borrados
    if not resto:
        return                                  # solo registros de acceso: permitido sin identidad
    ident = identidad(s)
    if ident is None:
        raise SinPermiso("No se identificó al usuario: no se puede guardar.")
    permiso = _permiso_para(resto, borrados)
    if not ident.puede(permiso):
        raise SinPermiso(_mensaje(ident, permiso))
    for o in nuevos:
        if isinstance(o, Evento):
            o.usuario = o.usuario or ident.correo
            o.ip = o.ip or ident.ip
