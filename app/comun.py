"""Piezas comunes de la interfaz. La interfaz solo llama a `bitacora/`: aquí no hay reglas."""
from __future__ import annotations

import hashlib
import os
import re
import threading
from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st
from sqlmodel import select

from bitacora import archivos, seguridad
from bitacora.datos import db
from bitacora.datos.db import crear_motor, ruta_db_por_defecto, sesion
from bitacora.dominio.modelos import Rol, Vehiculo
from bitacora.seguridad import Identidad, Permiso
from bitacora.reglas.comun import CRITICO, AVISO, Alerta, ffecha, fkm  # noqa: F401 (reexportados)

RAIZ = Path(__file__).resolve().parents[1]
_local = threading.local()

CATEGORIAS = {"mano_obra": "Mano de obra", "repuesto": "Repuestos", "lubricante": "Lubricantes", "otro": "Otro"}
TIPOS_MANT = {"preventivo": "Preventivo", "correctivo": "Correctivo", "siniestro": "Siniestro", "otro": "Otro"}
ORIGENES = {"manual": "Manual", "acta": "Acta", "gestor": "Gestor de Pagos"}
ESTADOS_GARANTIA = {"vigente": "Vigente", "por_vencer": "Por vencer", "vencida": "Vencida",
                    "pendiente_acta": "Falta fecha"}
ESTADOS_PLAN = {"al_dia": "Al día", "proximo": "Próximo", "vencido": "Vencido"}


@st.cache_resource
def motor(ruta: str):
    return crear_motor(ruta)


def demo() -> bool:
    """Modo demostración (iniciar.bat demo): base y salidas aparte, con datos de ejemplo ficticios."""
    return os.environ.get("BITACORA_DEMO") == "1"


def ruta_db() -> str:
    """Archivo SQLite o dirección de la base (BITACORA_DB_URL, p. ej. MariaDB en el servidor). La demostración
    siempre usa su propia base SQLite, aparte."""
    if demo():
        return str(os.environ.get("BITACORA_DB") or RAIZ / "datos" / "demo" / "bitacora.db")
    return os.environ.get("BITACORA_DB_URL") or str(os.environ.get("BITACORA_DB") or ruta_db_por_defecto())


def ruta_sqlite() -> Path | None:
    """Archivo de la base si es SQLite; None si la base está en un servidor (MariaDB)."""
    return db.ruta_sqlite(db.url_db(ruta_db()))


@st.cache_resource
def preparar(ruta: str, dia: str) -> str:
    """Una vez por día y base: copia automática; primer administrador (BITACORA_ADMIN_INICIAL) si no hay
    usuarios; depuración de accesos de más de un año; en demostración, carga el ejemplo si la base está vacía.
    Devuelve un aviso si algo falló (no impide trabajar)."""
    from bitacora import usuarios
    from bitacora.datos import ejemplo, respaldo
    avisos = []
    try:
        with sesion(motor(ruta), seguridad.SISTEMA) as ses:
            usuarios.asegurar_admin_inicial(ses)
            usuarios.depurar_accesos(ses)
    except Exception as exc:
        avisos.append(f"No se pudo revisar los usuarios: {exc}")
    try:
        archivo = db.ruta_sqlite(db.url_db(ruta))
        if archivo:                          # con MariaDB las copias las hace el servidor
            respaldo.copia_diaria(archivo)
    except Exception as exc:  # una copia fallida no impide trabajar, pero se informa
        avisos.append(f"No se pudo hacer la copia automática de la base: {exc}")
    if demo():
        os.environ.setdefault("BITACORA_SALIDAS", str(RAIZ / "salidas" / "demo"))
        with sesion(motor(ruta), seguridad.SISTEMA) as ses:
            if respaldo.vacia(ses):
                ejemplo.cargar(ses)
    return "; ".join(avisos)


def carpeta_archivos() -> Path:
    """Donde se guardan las copias de las actas subidas: BITACORA_ARCHIVOS, o junto a la base SQLite
    (datos/archivos), o datos/archivos si la base está en un servidor. Siempre fuera del repositorio."""
    if os.environ.get("BITACORA_ARCHIVOS") and not demo():
        return Path(os.environ["BITACORA_ARCHIVOS"])
    archivo = ruta_sqlite()
    return (archivo.parent if archivo else RAIZ / "datos") / "archivos"


# --- Quién usa la app ----------------------------------------------------------------------------

def identidad() -> Identidad | None:
    """Quién usa la app en esta ventana.
    - Con ingreso por correo (BITACORA_INGRESO=directorio): quien ingresó, o None si nadie ingresó todavía.
    - Sin él (la computadora de siempre): el usuario local con todos los permisos (BITACORA_USUARIO_LOCAL pone su
      correo en la bitácora de cambios). En demostración, «demostracion»."""
    from bitacora import autenticacion
    ident = st.session_state.get("identidad")
    if isinstance(ident, Identidad):
        return ident
    if autenticacion.con_directorio():
        return None
    if demo():
        return Identidad(correo="demostracion", nombre="Demostración", rol=Rol.admin)
    correo = os.environ.get("BITACORA_USUARIO_LOCAL", "").strip().lower() or "usuario local"
    return Identidad(correo=correo, nombre="Usuario local", rol=Rol.admin)


def ip_cliente() -> str:
    """IP de la computadora de quien usa la app. Detrás del servidor web (nginx, F9) la da la cabecera
    X-Real-IP, que solo se cree si BITACORA_PROXY=1 (si no, cualquiera podría inventarla)."""
    try:
        if os.environ.get("BITACORA_PROXY") == "1":
            real = st.context.headers.get("X-Real-IP")
            if isinstance(real, str) and real.strip():
                return real.strip()[:64]
        ip = st.context.ip_address
        return ip[:64] if isinstance(ip, str) else ""
    except Exception:
        return ""


def puede(permiso: Permiso) -> bool:
    ident = identidad()
    return ident is not None and ident.puede(permiso)


def puede_editar() -> bool:
    return puede(Permiso.editar)


def puede_registrar_uso() -> bool:
    return puede(Permiso.registrar_uso)


def es_admin() -> bool:
    return puede(Permiso.administrar)


def aviso_solo_lectura() -> None:
    st.info("Su usuario es de **solo consulta**: puede ver todo y generar reportes, pero no registrar cambios.",
            icon=":material/visibility:")


@contextmanager
def sesion_de_ingreso():
    """Sesión sin identidad para la página de ingreso: solo puede leer y registrar accesos."""
    with sesion(motor(ruta_db())) as s:
        yield s


@contextmanager
def sesion_de_ejecucion():
    with sesion(motor(ruta_db()), identidad()) as s:
        _local.sesion = s
        try:
            yield s
        finally:
            _local.sesion = None


def s():
    return _local.sesion


def vehiculos() -> list[Vehiculo]:
    return list(s().exec(select(Vehiculo).order_by(Vehiculo.placa)))


def vehiculo_actual() -> Vehiculo | None:
    """El vehículo elegido en la barra lateral (o el único)."""
    vs = vehiculos()
    if not vs:
        return None
    vid = st.session_state.get("vehiculo_id")
    return next((v for v in vs if v.id == vid), vs[0])


def exigir_vehiculo() -> Vehiculo:
    v = vehiculo_actual()
    if v is None:
        st.info("Primero registre el vehículo en **Inicio**.")
        st.stop()
    return v


# --- Formato y entrada ---------------------------------------------------------------------------

def usd(centavos: int | None) -> str:
    if centavos is None:
        return "—"
    entero, cent = divmod(abs(centavos), 100)
    return f"{'-' if centavos < 0 else ''}$ {entero:,}".replace(",", ".") + f",{cent:02d}"


def miles(n: int | None) -> str:
    """48000 → «48.000» para tablas (texto: el formato de número del navegador usaría comas)."""
    return "" if n is None else f"{n:,}".replace(",", ".")


def a_centavos(valor) -> int:
    """Texto o número en dólares («136,26», «1.234,50», 136.26) → centavos."""
    if valor in (None, ""):
        return 0
    if isinstance(valor, (int, float, Decimal)):
        return int((Decimal(str(valor)) * 100).quantize(Decimal(1)))
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return int((Decimal(texto) * 100).quantize(Decimal(1)))
    except InvalidOperation as exc:
        raise ValueError(f"Valor no válido: «{valor}»") from exc


def a_dolares(centavos: int | None) -> float:
    return round((centavos or 0) / 100, 2)


def nombre_archivo(nombre: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", nombre).strip("_.") or "archivo"


def guardar_subida(subido, subcarpeta: str, tipos: tuple[str, ...]) -> Path | None:
    """Revisa un archivo subido (tipo real, tamaño) y lo guarda en `carpeta_archivos()/subcarpeta`, con su huella
    al inicio del nombre. Si no vale, muestra por qué y devuelve None. Solo para quien puede modificar."""
    if not puede_editar():
        return None
    datos = subido.getvalue()
    try:
        archivos.validar(subido.name, datos, tipos)
    except archivos.ArchivoNoValido as exc:
        st.error(str(exc), icon=":material/block:")
        return None
    carpeta = carpeta_archivos() / subcarpeta
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{hashlib.sha256(datos).hexdigest()[:12]}_{nombre_archivo(subido.name)}"
    if not destino.exists():
        destino.write_bytes(datos)
    return destino


def archivo_guardado(relativo: str | None) -> Path | None:
    """Ruta de un archivo guardado, solo si está dentro de la carpeta de archivos y existe."""
    ruta = archivos.ruta_dentro(carpeta_archivos(), relativo)
    return ruta if ruta and ruta.is_file() else None


def mostrar_alertas(alertas: list[Alerta], vacio: str | None = None) -> None:
    if not alertas and vacio:
        st.success(vacio, icon=":material/check_circle:")
    for a in alertas:
        if a.nivel == CRITICO:
            st.error(a.mensaje, icon=":material/error:")
        elif a.nivel == AVISO:
            st.warning(a.mensaje, icon=":material/warning:")
        else:
            st.info(a.mensaje, icon=":material/info:")


def mostrar_sin_permiso(exc: Exception) -> None:
    st.error(f"No se guardó: {exc}", icon=":material/lock:")


def mostrar_error(exc: Exception) -> None:
    errores = getattr(exc, "errores", None) or [str(exc)]
    st.error("No se guardó:\n\n" + "\n".join(f"- {e}" for e in errores))


def fecha(etiqueta: str, valor: date | None = None, **kw):
    return st.date_input(etiqueta, value=valor, format="DD/MM/YYYY", **kw)
