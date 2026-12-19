"""Vehículo: ficha y plan de mantenimiento, documentos con vencimiento y garantía de fábrica."""
from datetime import date

import pandas as pd
import streamlit as st

from app import comun
from bitacora import servicios as sv
from bitacora.dominio.modelos import TipoDocumento
from bitacora.reglas.vencimientos import NOMBRES, alertas_documentos, vigentes

s = comun.s()
st.title("Vehículo")
v = comun.exigir_vehiculo()
hoy = date.today()

EDITA = comun.puede_editar()
pestanas = st.tabs(["Ficha y plan", "Documentos", "Garantía de fábrica"] + (["Otro vehículo"] if EDITA else []))
ficha, documentos, fabrica = pestanas[:3]

with ficha:
    if EDITA:
        with st.form("ficha"):
            st.markdown(f"**Placa:** {v.placa}")
            a, b, c = st.columns(3)
            marca = a.text_input("Marca", value=v.marca)
            modelo = b.text_input("Modelo", value=v.modelo)
            anio = c.number_input("Año", min_value=1990, max_value=2100, step=1, value=v.anio)
            chasis = a.text_input("Chasis", value=v.chasis)
            motor = b.text_input("Motor", value=v.motor)
            adquisicion = c.date_input("Fecha de adquisición", value=v.fecha_adquisicion, format="DD/MM/YYYY")
            km_inicial = a.number_input("Km al adquirirlo", min_value=0, step=1, value=v.km_inicial)
            st.markdown("**Plan de mantenimiento preventivo**")
            a, b, c = st.columns(3)
            intervalo = a.number_input("Cada cuántos km", min_value=500, step=500, value=v.intervalo_km)
            aviso = b.number_input("Avisar cuando falten (km)", min_value=0, step=100, value=v.aviso_km)
            tolerancia = c.number_input("Atraso admitido (km)", min_value=0, step=100, value=v.tolerancia_atraso_km,
                                        help="Con la garantía de fábrica vigente, un preventivo hecho con más atraso "
                                             "genera una alerta.")
            guardar = st.form_submit_button("Guardar", type="primary")
        if guardar:
            try:
                sv.actualizar_vehiculo(s, v.id, {
                    "marca": marca.strip(), "modelo": modelo.strip(), "anio": None if anio is None else int(anio),
                    "chasis": chasis.strip(), "motor": motor.strip(), "fecha_adquisicion": adquisicion,
                    "km_inicial": int(km_inicial or 0), "intervalo_km": int(intervalo), "aviso_km": int(aviso),
                    "tolerancia_atraso_km": int(tolerancia)})
            except sv.ErrorValidacion as exc:
                comun.mostrar_error(exc)
            else:
                st.success("Ficha guardada.")

    else:
        a, b, c = st.columns(3)
        a.markdown(f"**Placa:** {v.placa}  \n**Marca:** {v.marca or '—'}  \n**Modelo:** {v.modelo or '—'}  \n"
                   f"**Año:** {v.anio or '—'}")
        b.markdown(f"**Chasis:** {v.chasis or '—'}  \n**Motor:** {v.motor or '—'}  \n"
                   f"**Fecha de adquisición:** {comun.ffecha(v.fecha_adquisicion)}  \n"
                   f"**Km al adquirirlo:** {comun.fkm(v.km_inicial)}")
        c.markdown(f"**Mantenimiento cada:** {comun.fkm(v.intervalo_km)}  \n**Avisar cuando falten:** "
                   f"{comun.fkm(v.aviso_km)}  \n**Atraso admitido:** {comun.fkm(v.tolerancia_atraso_km)}")

with documentos:
    docs = list(v.documentos)
    comun.mostrar_alertas(alertas_documentos(docs, hoy))
    if docs:
        actuales = {d.id for d in vigentes(docs)}
        st.dataframe(pd.DataFrame([{"Documento": NOMBRES.get(d.tipo.value, d.tipo.value), "Número": d.numero,
                                    "Emisión": d.emision, "Vencimiento": d.vencimiento,
                                    "Vigente": d.id in actuales} for d in
                                   sorted(docs, key=lambda d: (d.tipo.value, d.vencimiento or date.min))]),
                     hide_index=True, width="stretch",
                     column_config={"Emisión": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                    "Vencimiento": st.column_config.DateColumn(format="DD/MM/YYYY")})
    if EDITA:
        st.caption("Al renovar un documento, registre el nuevo: se toma como vigente el de vencimiento más reciente.")
        with st.form("documento"):
            a, b = st.columns(2)
            tipo = a.selectbox("Documento", [t.value for t in TipoDocumento], format_func=lambda t: NOMBRES.get(t, t))
            numero = b.text_input("Número")
            emision = a.date_input("Emisión", value=None, format="DD/MM/YYYY")
            vencimiento = b.date_input("Vencimiento", value=None, format="DD/MM/YYYY")
            ok = st.form_submit_button("Agregar documento")
        if ok:
            sv.registrar_documento(s, v.id, TipoDocumento(tipo), numero=numero.strip(), emision=emision,
                                   vencimiento=vencimiento)
            st.rerun()

with fabrica:
    for gf in v.garantias_fabrica:
        st.markdown(f"**{gf.descripcion}** — desde {comun.ffecha(gf.desde)}"
                    + (f", {gf.meses} meses" if gf.meses else "") + (f", hasta {comun.fkm(gf.km_hasta)}" if gf.km_hasta else "")
                    + (". Exige taller autorizado." if gf.requiere_taller_autorizado else ""))
        if gf.condiciones:
            st.caption(gf.condiciones)
    if EDITA:
        st.caption("Datos del certificado o manual de garantía del vehículo.")
        with st.form("fabrica"):
            a, b, c = st.columns(3)
            desde = a.date_input("Desde", value=v.fecha_adquisicion, format="DD/MM/YYYY")
            meses = b.number_input("Meses de cobertura", min_value=0, step=12, value=None)
            km_hasta = c.number_input("Hasta el km", min_value=0, step=10000, value=None)
            descripcion = st.text_input("Descripción", value="Garantía de fábrica")
            autorizado = st.checkbox("Exige mantenimientos en taller autorizado", value=True)
            condiciones = st.text_area("Condiciones", height=68)
            ok = st.form_submit_button("Agregar garantía de fábrica")
        if ok:
            if desde is None:
                st.error("Indique desde cuándo rige.")
            else:
                try:
                    sv.registrar_garantia_fabrica(s, v.id, desde, meses=int(meses) if meses else None,
                                                  km_hasta=int(km_hasta) if km_hasta else None,
                                                  descripcion=descripcion.strip() or "Garantía de fábrica",
                                                  requiere_taller_autorizado=autorizado, condiciones=condiciones.strip())
                except sv.ErrorValidacion as exc:
                    comun.mostrar_error(exc)
                else:
                    st.rerun()

if EDITA:
    with pestanas[3]:
        st.caption("Para llevar la bitácora de otro vehículo. Luego se elige en la barra lateral.")
        with st.form("otro_vehiculo"):
            a, b, c = st.columns(3)
            placa = a.text_input("Placa")
            marca = b.text_input("Marca ")
            km0 = c.number_input("Km al adquirirlo ", min_value=0, step=1, value=0)
            ok = st.form_submit_button("Registrar vehículo")
        if ok:
            try:
                nuevo_v = sv.crear_vehiculo(s, placa, marca=marca.strip(), km_inicial=int(km0))
            except sv.ErrorValidacion as exc:
                comun.mostrar_error(exc)
            else:
                st.success(f"Vehículo {nuevo_v.placa} registrado.")
