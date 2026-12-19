"""Garantías técnicas de los mantenimientos y garantía de fábrica."""
from datetime import date

import pandas as pd
import streamlit as st

from app import comun
from bitacora import servicios as sv

s = comun.s()
st.title("Garantías")
v = comun.exigir_vehiculo()
hoy = date.today()
e = sv.estado_vehiculo(s, v.id, hoy)

a, b = st.columns(2)
estados = a.multiselect("Estado", list(comun.ESTADOS_GARANTIA), default=["vigente", "por_vencer", "pendiente_acta"],
                        format_func=comun.ESTADOS_GARANTIA.get)
categorias = b.multiselect("Cubre", ["repuesto", "lubricante", "mano_obra"], format_func=comun.CATEGORIAS.get,
                           placeholder="Todas")
filas = [f for f in e.garantias if f.estado in estados
         and (not categorias or set(categorias) & set(f.garantia.cubre))]
if filas:
    def _acta(m):
        return next((r.numero for r in m.respaldos if r.tipo == "acta"), "")

    st.dataframe(pd.DataFrame([{
        "Mantenimiento": f.mantenimiento.nombre, "Ejecución": f.mantenimiento.fecha_ejecucion,
        "Acta": _acta(f.mantenimiento), "Cubre": ", ".join(comun.CATEGORIAS[c] for c in f.garantia.cubre),
        "Meses": f.garantia.meses, "Desde": f.garantia.desde, "Hasta": f.hasta,
        "Días restantes": (f.hasta - hoy).days if f.hasta and f.hasta >= hoy else None,
        "Estado": comun.ESTADOS_GARANTIA[f.estado]} for f in sorted(filas, key=lambda f: f.hasta or date.max)]),
        hide_index=True, width="stretch",
        column_config={c: st.column_config.DateColumn(format="DD/MM/YYYY") for c in ("Ejecución", "Desde", "Hasta")})
else:
    st.info("No hay garantías con esos filtros.")

st.caption("Si se daña algo cubierto por una garantía vigente, al registrar el correctivo la app avisa del posible "
           "reclamo con el número de acta del mantenimiento que la dio.")

st.subheader("Garantía de fábrica")
if e.fabrica:
    st.dataframe(pd.DataFrame([{"Descripción": ef.garantia.descripcion, "Desde": ef.garantia.desde,
                                "Hasta (fecha)": ef.hasta_fecha, "Hasta (km)": comun.miles(ef.garantia.km_hasta),
                                "Taller autorizado": ef.garantia.requiere_taller_autorizado,
                                "Estado": comun.ESTADOS_GARANTIA.get(ef.estado, ef.estado),
                                "Condiciones": ef.garantia.condiciones} for ef in e.fabrica]),
                 hide_index=True, width="stretch",
                 column_config={"Desde": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                "Hasta (fecha)": st.column_config.DateColumn(format="DD/MM/YYYY")})
    comun.mostrar_alertas([a for a in e.alertas if a.tipo.startswith("fabrica_")])
else:
    st.caption("No registrada. Agréguela en **Vehículo**.")
