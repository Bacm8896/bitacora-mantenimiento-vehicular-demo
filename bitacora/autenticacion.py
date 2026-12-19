"""Ingreso con el correo institucional y la contraseña de la computadora (directorio activo de la institución).

La contraseña la comprueba el directorio (Active Directory) por LDAPS: la app nunca la guarda, ni la escribe en
registros. Después, la app decide si esa persona puede entrar y con qué rol (tabla `usuario`, F7).

Configuración (variables de entorno, en el servidor):
- `BITACORA_INGRESO=directorio` activa el ingreso. Sin ella la app funciona como en la computadora (usuario local).
- `BITACORA_LDAP_URL`: servidor del directorio, p. ej. `ldaps://dc1.dominio.local:636`. Solo se acepta `ldaps://`,
  o `ldap://` con `BITACORA_LDAP_STARTTLS=1`: la contraseña nunca viaja sin cifrar.
- `BITACORA_LDAP_CA`: certificado de la entidad que firmó el del directorio (archivo .pem). Si no se indica, se usan
  los certificados del sistema. El certificado siempre se verifica.
- `BITACORA_LDAP_DOMINIOS`: dominios de correo admitidos, separados por comas (p. ej. `ejemplo.test`).
- Para buscar a la persona por su correo (cuando el correo no coincide con el nombre de inicio de sesión):
  `BITACORA_LDAP_BASE` (p. ej. `DC=dominio,DC=local`), `BITACORA_LDAP_CUENTA` y `BITACORA_LDAP_CLAVE_CUENTA`
  (cuenta de servicio de solo lectura que da TI). Sin cuenta de servicio, se entra con el correo como nombre de
  inicio de sesión (userPrincipalName), que es lo habitual en Active Directory.

Protecciones: 5 intentos fallidos seguidos de un correo (o 10 desde una misma computadora) en 15 minutos bloquean
el ingreso 15 minutos; los mensajes no dicen si el correo existe; la sesión se cierra tras 30 minutos sin uso.
"""
from __future__ import annotations

import os
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import Session, func, select

from bitacora import usuarios
from bitacora.dominio.modelos import Acceso
from bitacora.seguridad import SISTEMA, Identidad, asignar, identidad

MINUTOS_SESION = 30
MINUTOS_BLOQUEO = 15
INTENTOS_POR_CORREO = 5
INTENTOS_POR_IP = 10
LARGO_MAXIMO = 256
SEGUNDOS_ESPERA = 10

MENSAJE_FALLO = "Correo o contraseña incorrectos."
MENSAJE_SIN_ACCESO = ("Su cuenta de la institución es válida, pero no tiene acceso a esta aplicación. "
                      "Pida acceso al administrador de la bitácora.")
MENSAJE_BLOQUEO = (f"Demasiados intentos fallidos. Espere {MINUTOS_BLOQUEO} minutos antes de volver a intentar.")
MENSAJE_DIRECTORIO = "No se pudo comprobar la contraseña con el directorio de la institución. Intente más tarde."


class ErrorConfiguracion(RuntimeError):
    """Falta o es insegura la configuración del ingreso: la app no deja entrar a nadie."""


class DirectorioNoDisponible(RuntimeError):
    """No se pudo hablar con el directorio (caído, red, certificado)."""


@dataclass
class Resultado:
    ok: bool
    mensaje: str = ""
    identidad: Identidad | None = None


def con_directorio() -> bool:
    return os.environ.get("BITACORA_INGRESO", "").strip().lower() == "directorio"


def en_servidor() -> bool:
    """La imagen Docker del servidor (F9) marca BITACORA_SERVIDOR=1: ahí el ingreso con correo es obligatorio."""
    return os.environ.get("BITACORA_SERVIDOR") == "1"


@dataclass(frozen=True)
class Config:
    url: str
    starttls: bool
    ca: str | None
    dominios: tuple[str, ...]
    base: str
    cuenta: str
    clave_cuenta: str


def config() -> Config:
    url = os.environ.get("BITACORA_LDAP_URL", "").strip()
    starttls = os.environ.get("BITACORA_LDAP_STARTTLS", "") == "1"
    if not url:
        raise ErrorConfiguracion("Falta BITACORA_LDAP_URL (servidor del directorio).")
    if url.lower().startswith("ldap://") and not starttls:
        raise ErrorConfiguracion("El directorio debe usarse cifrado: ldaps://, o ldap:// con BITACORA_LDAP_STARTTLS=1.")
    if not url.lower().startswith(("ldaps://", "ldap://")):
        raise ErrorConfiguracion("BITACORA_LDAP_URL debe empezar con ldaps://.")
    dominios = tuple(d.strip().lower().lstrip("@") for d in os.environ.get("BITACORA_LDAP_DOMINIOS", "").split(",")
                     if d.strip())
    if not dominios:
        raise ErrorConfiguracion("Falta BITACORA_LDAP_DOMINIOS (dominios de correo admitidos).")
    ca = os.environ.get("BITACORA_LDAP_CA") or None
    if ca and not os.path.isfile(ca):
        raise ErrorConfiguracion(f"No existe el certificado indicado en BITACORA_LDAP_CA: {ca}")
    cuenta = os.environ.get("BITACORA_LDAP_CUENTA", "")
    base = os.environ.get("BITACORA_LDAP_BASE", "")
    if cuenta and not base:
        raise ErrorConfiguracion("Con cuenta de servicio hace falta BITACORA_LDAP_BASE.")
    return Config(url=url, starttls=starttls, ca=ca, dominios=dominios, base=base, cuenta=cuenta,
                  clave_cuenta=os.environ.get("BITACORA_LDAP_CLAVE_CUENTA", ""))


# --- Directorio ------------------------------------------------------------------------------------------------

def _servidor(cfg: Config):
    from ldap3 import Server, Tls
    tls = Tls(validate=ssl.CERT_REQUIRED, version=ssl.PROTOCOL_TLS_CLIENT, ca_certs_file=cfg.ca)
    return Server(cfg.url, use_ssl=cfg.url.lower().startswith("ldaps://"), tls=tls, connect_timeout=SEGUNDOS_ESPERA)


def _conectar(servidor, usuario: str, clave: str, starttls: bool = False, estrategia=None):
    """Conexión autenticada (bind) o None si el usuario o la contraseña no son correctos."""
    from ldap3 import SIMPLE, SYNC, Connection
    from ldap3.core.exceptions import LDAPBindError, LDAPException
    cx = Connection(servidor, user=usuario, password=clave, authentication=SIMPLE, client_strategy=estrategia or SYNC,
                    receive_timeout=SEGUNDOS_ESPERA, raise_exceptions=False, read_only=True)
    try:
        cx.open()
        if starttls and not cx.start_tls():
            raise DirectorioNoDisponible("El directorio no aceptó cifrar la conexión (StartTLS).")
        if not cx.bind():
            return None
        return cx
    except LDAPBindError:
        return None
    except (LDAPException, OSError, ssl.SSLError) as exc:
        raise DirectorioNoDisponible(str(exc)) from exc


def _deshabilitada(entrada) -> bool:
    """Cuenta deshabilitada en el directorio (bit 2 de userAccountControl). El filtro de búsqueda ya las excluye;
    se revisa otra vez por si el servidor no aplica ese filtro."""
    try:
        return bool(int(entrada["userAccountControl"].value) & 2)
    except Exception:          # sin el atributo: decide el directorio al comprobar la contraseña
        return False


def verificar_en_directorio(correo: str, clave: str, cfg: Config | None = None, estrategia=None,
                            servidor=None) -> bool:
    """True si el directorio acepta ese correo y contraseña. Nunca acepta una contraseña vacía (en LDAP una
    contraseña vacía es un ingreso anónimo que «funciona» sin comprobar nada)."""
    cfg = cfg or config()
    if not clave or not correo:
        return False
    servidor = servidor or _servidor(cfg)
    nombre = correo
    if cfg.cuenta:
        from ldap3.utils.conv import escape_filter_chars
        servicio = _conectar(servidor, cfg.cuenta, cfg.clave_cuenta, cfg.starttls, estrategia)
        if servicio is None:
            raise DirectorioNoDisponible("La cuenta de servicio del directorio no es válida.")
        try:
            filtro = (f"(&(objectClass=user)(|(mail={escape_filter_chars(correo)})"
                      f"(userPrincipalName={escape_filter_chars(correo)}))"
                      "(!(userAccountControl:1.2.840.113556.1.4.803:=2)))")       # excluye cuentas deshabilitadas
            servicio.search(cfg.base, filtro, attributes=["userAccountControl"], size_limit=2)
            encontrados = [e.entry_dn for e in servicio.entries if not _deshabilitada(e)]
        finally:
            servicio.unbind()
        if len(encontrados) != 1:
            return False
        nombre = encontrados[0]
    cx = _conectar(servidor, nombre, clave, cfg.starttls, estrategia)
    if cx is None:
        return False
    cx.unbind()
    return True


# --- Ingreso completo ------------------------------------------------------------------------------------------

def _fallidos_recientes(s: Session, ahora: datetime, correo: str | None = None, ip: str | None = None) -> int:
    desde = (ahora - timedelta(minutes=MINUTOS_BLOQUEO)).replace(tzinfo=None)
    q = select(func.count()).select_from(Acceso).where(Acceso.momento >= desde, Acceso.resultado == "rechazado")
    if correo is not None:
        q = q.where(Acceso.correo == correo)
    if ip is not None:
        q = q.where(Acceso.ip == ip)
    return s.exec(q).one()


def bloqueado(s: Session, correo: str, ip: str = "", ahora: datetime | None = None) -> bool:
    ahora = (ahora or datetime.now()).astimezone()
    if _fallidos_recientes(s, ahora, correo=correo) >= INTENTOS_POR_CORREO:
        return True
    return bool(ip) and _fallidos_recientes(s, ahora, ip=ip) >= INTENTOS_POR_IP


def ingresar(s: Session, correo: str, clave: str, ip: str = "", ahora: datetime | None = None) -> Resultado:
    """Comprueba correo y contraseña, y que la persona tenga acceso activo. Deja constancia en `acceso`."""
    correo = usuarios.normalizar_correo(correo)[:LARGO_MAXIMO]
    ip = (ip or "")[:64]
    cfg = config()
    if bloqueado(s, correo, ip, ahora):
        usuarios.registrar_acceso(s, correo, "bloqueado", ip)
        return Resultado(False, MENSAJE_BLOQUEO)
    dominio = correo.rpartition("@")[2]
    if not clave or len(clave) > LARGO_MAXIMO or "@" not in correo or dominio not in cfg.dominios:
        usuarios.registrar_acceso(s, correo, "rechazado", ip, "correo o contraseña con formato no válido")
        return Resultado(False, MENSAJE_FALLO)
    try:
        valido = verificar_en_directorio(correo, clave, cfg)
    except DirectorioNoDisponible as exc:
        usuarios.registrar_acceso(s, correo, "error", ip, f"directorio: {str(exc)[:200]}")
        return Resultado(False, MENSAJE_DIRECTORIO)
    if not valido:
        usuarios.registrar_acceso(s, correo, "rechazado", ip, "el directorio no aceptó la contraseña")
        return Resultado(False, MENSAJE_FALLO)
    u = usuarios.buscar(s, correo)
    if u is None or not u.activo:
        usuarios.registrar_acceso(s, correo, "sin_permiso", ip,
                                  "no está en la lista de usuarios" if u is None else "usuario desactivado")
        return Resultado(False, MENSAJE_SIN_ACCESO)
    previa = identidad(s)
    asignar(s, SISTEMA)
    try:
        u.ultimo_acceso = datetime.now().astimezone()
        s.add(u)
        s.commit()
    finally:
        asignar(s, previa)
    usuarios.registrar_acceso(s, correo, "ingreso", ip)
    return Resultado(True, identidad=usuarios.identidad_de(u, ip))


def salir(s: Session, ident: Identidad, motivo: str = "") -> None:
    usuarios.registrar_acceso(s, ident.correo, "salida", ident.ip, motivo)


def vigente(ident: Identidad, s: Session) -> Identidad | None:
    """Vuelve a leer el usuario en cada página: si lo desactivaron o le cambiaron el rol, se aplica de inmediato."""
    u = usuarios.buscar(s, ident.correo)
    if u is None or not u.activo:
        return None
    return usuarios.identidad_de(u, ident.ip)


def expirada(ultima_actividad: datetime | None, ahora: datetime | None = None) -> bool:
    if ultima_actividad is None:
        return True
    return (ahora or datetime.now()) - ultima_actividad > timedelta(minutes=MINUTOS_SESION)
