"""Bitácora de Mantenimiento Vehicular — interfaz.

Ejecutar desde la raíz del proyecto:  streamlit run app/inicio.py
La base es datos/bitacora.db (o BITACORA_DB, o BITACORA_DB_URL para MariaDB). Todo funciona sin internet.
Con BITACORA_INGRESO=directorio (servidor de la intranet) se entra con el correo institucional (ver
docs/usuarios-y-permisos.md); sin ella, la computadora trabaja como usuario local.
"""
import sys
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="Bitácora vehicular", page_icon=":material/directions_car:", layout="wide")

import bitacora  # noqa: E402
from app import comun  # noqa: E402
from bitacora import autenticacion  # noqa: E402
from bitacora.seguridad import NOMBRES_ROL, SinPermiso  # noqa: E402

PAGINAS = Path(__file__).parent / "paginas"

problema = comun.preparar(comun.ruta_db(), date.today().isoformat())

# --- Ingreso (solo en el servidor) ------------------------------------------------------------------------------
if autenticacion.en_servidor() and not autenticacion.con_directorio():
    # La imagen del servidor (F9) marca BITACORA_SERVIDOR=1: ahí nunca se trabaja sin ingreso, porque cualquiera en
    # la red entraría como administrador.
    st.error("Este es el servidor de la bitácora y el ingreso con correo no está activado (BITACORA_INGRESO).",
             icon=":material/settings:")
    st.stop()
if autenticacion.con_directorio():
    try:
        autenticacion.config()
    except autenticacion.ErrorConfiguracion as exc:          # mal configurado: no se deja entrar a nadie
        st.error(f"El ingreso no está configurado: {exc}", icon=":material/settings:")
        st.stop()
    ident = st.session_state.get("identidad")
    if ident is not None:
        motivo = ""
        if autenticacion.expirada(st.session_state.get("ultima_actividad")):
            motivo = f"La sesión se cerró tras {autenticacion.MINUTOS_SESION} minutos sin uso. Ingrese de nuevo."
        else:
            with comun.sesion_de_ingreso() as s:
                actual = autenticacion.vigente(ident, s)
            if actual is None:
                motivo = "Su acceso a la aplicación cambió. Ingrese de nuevo o consulte al administrador."
            else:
                st.session_state["identidad"] = actual           # el rol se aplica de inmediato si cambió
        if motivo:
            with comun.sesion_de_ingreso() as s:
                autenticacion.salir(s, ident, "sesión vencida" if "minutos" in motivo else "acceso cambiado")
            st.session_state.clear()
            st.session_state["aviso_ingreso"] = motivo
            ident = None
    if ident is None:
        st.navigation([st.Page(PAGINAS / "ingreso.py", title="Ingreso", icon=":material/login:")],
                      position="hidden").run()
        st.stop()
    st.session_state["ultima_actividad"] = datetime.now()

paginas = [
    st.Page(PAGINAS / "resumen.py", title="Inicio", icon=":material/dashboard:", default=True),
    st.Page(PAGINAS / "mantenimientos.py", title="Mantenimientos", icon=":material/build:"),
    st.Page(PAGINAS / "garantias.py", title="Garantías", icon=":material/verified:"),
    st.Page(PAGINAS / "uso.py", title="Uso diario", icon=":material/calendar_month:"),
    st.Page(PAGINAS / "gasolina.py", title="Gasolina", icon=":material/local_gas_station:"),
    st.Page(PAGINAS / "reportes.py", title="Reportes", icon=":material/description:"),
    st.Page(PAGINAS / "vehiculo.py", title="Vehículo", icon=":material/directions_car:"),
    st.Page(PAGINAS / "ajustes.py", title="Ajustes", icon=":material/settings:"),
    st.Page(PAGINAS / "ayuda.py", title="Ayuda", icon=":material/help:"),
]
if comun.puede_registrar_uso() and not comun.puede_editar():      # chofer: solo lo que necesita para su trabajo
    paginas = [p for p in paginas if p.title in ("Inicio", "Uso diario", "Gasolina", "Ayuda")]
navegacion = st.navigation(paginas)


def _salir():
    ident = st.session_state.get("identidad")
    if ident is not None:
        with comun.sesion_de_ingreso() as s:
            autenticacion.salir(s, ident)
    st.session_state.clear()


with comun.sesion_de_ejecucion() as ses:
    with st.sidebar:
        if comun.demo():
            st.warning("**Modo demostración**: datos ficticios en una base aparte. Lo que haga aquí no afecta "
                       "la base real.", icon=":material/school:")
        if problema:
            st.error(problema, icon=":material/backup:")
        vs = comun.vehiculos()
        if len(vs) > 1:
            actual = comun.vehiculo_actual()
            st.selectbox("Vehículo", [v.id for v in vs], index=[v.id for v in vs].index(actual.id),
                         format_func=lambda i: next(v.placa for v in vs if v.id == i), key="vehiculo_id")
        elif vs:
            st.caption(f"Vehículo **{vs[0].placa}**")
        ident = comun.identidad()
        st.caption(f":material/person: {ident.nombre} · {NOMBRES_ROL[ident.rol]}")
        if not comun.puede_registrar_uso():
            comun.aviso_solo_lectura()
        if autenticacion.con_directorio():
            st.button("Salir", icon=":material/logout:", on_click=_salir)
        st.caption(f"Bitácora de Mantenimiento Vehicular · v{bitacora.__version__}")
        st.caption(f"Desarrollada por {bitacora.__autor__}")
        if not autenticacion.con_directorio():
            st.caption("Funciona sin conexión a internet.")
    try:
        navegacion.run()
    except SinPermiso as exc:          # último resguardo: la base ya rechazó el cambio, se informa sin traza
        ses.rollback()
        comun.mostrar_sin_permiso(exc)
