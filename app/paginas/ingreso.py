"""Ingreso con el correo institucional y la contraseña de la computadora."""
from datetime import datetime

import streamlit as st

from app import comun
from bitacora import autenticacion

st.title("Bitácora vehicular")
st.markdown("Ingrese con su **correo institucional** y la **contraseña de su computadora**.")
aviso = st.session_state.pop("aviso_ingreso", None)
if aviso:
    st.info(aviso, icon=":material/schedule:")

with st.form("ingreso", clear_on_submit=True):     # la contraseña no queda guardada en la página
    correo = st.text_input("Correo institucional", max_chars=autenticacion.LARGO_MAXIMO, autocomplete="username")
    clave = st.text_input("Contraseña", type="password", max_chars=autenticacion.LARGO_MAXIMO,
                          autocomplete="current-password")
    enviar = st.form_submit_button("Ingresar", type="primary")

if enviar:
    with comun.sesion_de_ingreso() as s:
        resultado = autenticacion.ingresar(s, correo, clave, ip=comun.ip_cliente())
    del clave
    if resultado.ok:
        st.session_state["identidad"] = resultado.identidad
        st.session_state["ultima_actividad"] = datetime.now()
        st.rerun()
    else:
        st.error(resultado.mensaje, icon=":material/lock:")

st.caption("La contraseña la comprueba el directorio de la institución; esta aplicación no la guarda.")
