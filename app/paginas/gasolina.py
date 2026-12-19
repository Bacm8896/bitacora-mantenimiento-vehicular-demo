"""Gasolina pagada por caja chica: registro de cargas, gasto del mes y rendimiento."""
from datetime import date

import pandas as pd
import streamlit as st
from sqlmodel import select

from app import comun
from bitacora import servicios as sv
from bitacora.dominio.modelos import CargaCombustible
from bitacora.ingreso import uso
from bitacora.reglas.combustible import rendimientos

s = comun.s()
st.title("Gasolina")
v = comun.exigir_vehiculo()
hoy = date.today()
conductores = sv.conductores(s)

if comun.puede_registrar_uso():
    with st.form("carga"):
        a, b, c = st.columns(3)
        fecha = a.date_input("Fecha", value=hoy, max_value=hoy, format="DD/MM/YYYY")
        valor = b.number_input("Valor ($)", min_value=0.0, step=0.01, format="%.2f", value=None)
        galones = c.number_input("Galones", min_value=0.0, step=0.001, format="%.3f", value=None)
        km = a.number_input("Km al cargar (opcional)", min_value=0, step=1, value=None)
        factura = b.text_input("Número de factura")
        reposicion = c.text_input("Reposición de caja chica")
        gasolinera = a.text_input("Gasolinera")
        ids = [None] + [x.id for x in conductores]
        conductor = b.selectbox("Conductor", ids, format_func=lambda i: "—" if i is None
                                else next(x.nombres for x in conductores if x.id == i))
        guardar = st.form_submit_button("Registrar carga", type="primary")
    if guardar:
        try:
            sv.registrar_carga_combustible(s, v.id, fecha, comun.a_centavos(valor), km=km,
                                           galones=str(galones or 0), factura=factura.strip(),
                                           reposicion_caja_chica=reposicion.strip(), gasolinera=gasolinera.strip(),
                                           conductor_id=conductor)
        except sv.ErrorValidacion as exc:
            comun.mostrar_error(exc)
        else:
            st.success("Carga registrada.")

st.subheader("Cargas del mes")
a, b = st.columns(2)
anio = a.number_input("Año", min_value=2000, max_value=2100, value=hoy.year, step=1, key="gas_anio")
mes = b.selectbox("Mes", range(1, 13), index=hoy.month - 1, key="gas_mes")
r = uso.resumen_mes(s, v.id, int(anio), int(mes))
a, b, c = st.columns(3)
a.metric("Gasto del mes", comun.usd(r.gasolina_c))
b.metric("Galones", f"{r.galones:.3f}".replace(".", ","))
c.metric("Km por galón (referencia)", f"{r.km_por_galon}".replace(".", ",") if r.km_por_galon else "—")
if r.cargas:
    st.dataframe(pd.DataFrame([{"Fecha": x.fecha, "Valor": comun.a_dolares(x.valor_c), "Galones": x.galones,
                                "Km": comun.miles(x.km), "Factura": x.factura, "Caja chica": x.reposicion_caja_chica,
                                "Gasolinera": x.gasolinera} for x in r.cargas]),
                 hide_index=True, width="stretch",
                 column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                "Valor": st.column_config.NumberColumn(format="$ %.2f")})
    if comun.puede_registrar_uso():
        with st.expander("Anular una carga"):
            por_id = {x.id: x for x in r.cargas}
            with st.form("anular_carga"):
                cid = st.selectbox("Carga", list(por_id), format_func=lambda i: f"{comun.ffecha(por_id[i].fecha)} · "
                                   f"{comun.usd(por_id[i].valor_c)} · factura {por_id[i].factura or '—'}")
                motivo = st.text_input("Motivo")
                ok = st.form_submit_button("Anular")
            if ok:
                try:
                    sv.anular_carga_combustible(s, cid, motivo)
                except sv.ErrorValidacion as exc:
                    comun.mostrar_error(exc)
                else:
                    st.rerun()
else:
    st.caption("Sin cargas en este mes.")

todas = list(s.exec(select(CargaCombustible).where(CargaCombustible.vehiculo_id == v.id)))
rend = rendimientos(todas)[-10:]
if rend:
    st.subheader("Rendimiento entre cargas")
    st.caption("Supone tanque lleno en cada carga: sirve para detectar consumos raros, no es una medición exacta.")
    st.dataframe(pd.DataFrame([{"Fecha": x.carga.fecha, "Km recorridos": comun.miles(x.km_recorridos),
                                "Km/galón": float(x.km_por_galon)} for x in rend]),
                 hide_index=True, width="stretch",
                 column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY")})
