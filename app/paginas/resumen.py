"""Inicio: km actual, próximo mantenimiento, garantías vigentes y alertas. Si no hay vehículo, se registra."""
from datetime import date

import pandas as pd
import streamlit as st

from app import comun
from bitacora import servicios as sv

s = comun.s()
st.title("Bitácora del vehículo")
v = comun.vehiculo_actual()

if v is None and not comun.puede_editar():
    st.info("Todavía no hay un vehículo registrado: lo registra un administrador.")
    st.stop()
if v is None:
    st.info("Para empezar, registre el vehículo institucional.")
    with st.form("nuevo_vehiculo"):
        a, b, c = st.columns(3)
        placa = a.text_input("Placa", placeholder="ABC-1234")
        marca = b.text_input("Marca")
        modelo = c.text_input("Modelo")
        anio = a.number_input("Año", min_value=1990, max_value=2100, value=date.today().year, step=1)
        adquisicion = b.date_input("Fecha de adquisición", value=None, format="DD/MM/YYYY")
        km_inicial = c.number_input("Km al adquirirlo", min_value=0, value=0, step=1)
        guardar = st.form_submit_button("Registrar vehículo", type="primary")
    if guardar:
        if not placa.strip():
            st.error("Escriba la placa.")
        else:
            try:
                sv.crear_vehiculo(s, placa, marca=marca, modelo=modelo, anio=int(anio),
                                  fecha_adquisicion=adquisicion, km_inicial=int(km_inicial))
            except sv.ErrorValidacion as exc:
                comun.mostrar_error(exc)
            else:
                st.rerun()
    st.stop()

hoy = date.today()
e = sv.estado_vehiculo(s, v.id, hoy)
st.caption(f"{v.placa} · {v.marca} {v.modelo} {v.anio or ''} · al {comun.ffecha(hoy)}")

def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


a, b, c, d = st.columns(4)
a.metric("Km actual", _miles(e.km_actual))
b.metric("Próximo preventivo (km)", _miles(e.plan.km_proximo),
         f"faltan {_miles(e.plan.faltan_km)} km" if e.plan.faltan_km >= 0 else f"atraso {_miles(-e.plan.faltan_km)} km",
         delta_color="off" if e.plan.estado == "al_dia" else "inverse", delta_arrow="off")
c.metric("Garantías vigentes", len(e.garantias_vigentes))
d.metric("Alertas", len(e.alertas))

st.subheader("Alertas")
comun.mostrar_alertas(e.alertas, vacio="Sin alertas.")

izq, der = st.columns(2)
with izq:
    st.subheader("Garantías vigentes")
    if e.garantias_vigentes:
        st.dataframe(pd.DataFrame([{"Mantenimiento": f.mantenimiento.nombre,
                                    "Cubre": ", ".join(comun.CATEGORIAS.get(c, c) for c in f.garantia.cubre),
                                    "Hasta": f.hasta, "Estado": comun.ESTADOS_GARANTIA[f.estado]}
                                   for f in sorted(e.garantias_vigentes, key=lambda f: f.hasta)]),
                     hide_index=True, width="stretch",
                     column_config={"Hasta": st.column_config.DateColumn(format="DD/MM/YYYY")})
    else:
        st.caption("No hay garantías vigentes.")
    for ef in e.fabrica:
        st.caption(f"{ef.garantia.descripcion}: **{comun.ESTADOS_GARANTIA.get(ef.estado, ef.estado)}**"
                   + (f" (hasta {comun.ffecha(ef.hasta_fecha)})" if ef.hasta_fecha else "")
                   + (f", hasta {comun.fkm(ef.garantia.km_hasta)}" if ef.garantia.km_hasta else ""))
with der:
    st.subheader("Últimos mantenimientos")
    ms = sv.mantenimientos_de(s, v.id)[-5:][::-1]
    if ms:
        st.dataframe(pd.DataFrame([{"Fecha": m.fecha_ejecucion, "Mantenimiento": m.nombre,
                                    "Km": comun.miles(m.km_ingreso), "Total": comun.a_dolares(m.total_c)} for m in ms]),
                     hide_index=True, width="stretch",
                     column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                    "Total": st.column_config.NumberColumn(format="$ %.2f")})
    else:
        st.caption("Aún no hay mantenimientos. Impórtelos del gestor o cargue las actas en **Mantenimientos**.")
