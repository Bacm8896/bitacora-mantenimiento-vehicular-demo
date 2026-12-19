"""Reportes: bitácora de mantenimientos, estado de garantías, hoja mensual de uso y Excel."""
from datetime import date

import streamlit as st

from app import comun
from bitacora import servicios as sv
from bitacora.documentos import excel, pdf
from bitacora.documentos import reportes as rep

s = comun.s()
st.title("Reportes")
v = comun.exigir_vehiculo()
hoy = date.today()
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
         "Noviembre", "Diciembre"]

f = sv.firmas(s)
EDITA = comun.puede_editar()
if EDITA and not f["elabora_nombre"]:
    st.info("Complete quién firma los reportes en **Firmas** (abajo).")


def entregar(clave: str, doc, nombre: str, con_pdf: bool) -> None:
    """Guarda en salidas/, ofrece la descarga y, si se pide, el PDF (con Word del equipo)."""
    ruta = rep.guardar(doc, nombre)
    st.session_state[clave] = {"docx": ruta, "pdf": None, "error": None}
    if con_pdf:
        try:
            st.session_state[clave]["pdf"] = pdf.a_pdf(ruta)
        except pdf.ErrorPdf as exc:
            st.session_state[clave]["error"] = str(exc)


def descargas(clave: str) -> None:
    r = st.session_state.get(clave)
    if not r:
        return
    st.success(f"Generado en `{r['docx']}`")
    a, b = st.columns(2)
    a.download_button("Descargar Word", r["docx"].read_bytes(), file_name=r["docx"].name, mime=DOCX,
                      key=f"{clave}_docx")
    if r["pdf"]:
        b.download_button("Descargar PDF", r["pdf"].read_bytes(), file_name=r["pdf"].name, mime="application/pdf",
                          key=f"{clave}_pdf")
    if r["error"]:
        st.warning(r["error"])


pestanas = st.tabs(["Bitácora de mantenimientos", "Estado de garantías", "Hoja mensual de uso", "Excel"]
                   + (["Firmas"] if EDITA else []))
bitacora_tab, garantias_tab, hoja_tab, excel_tab = pestanas[:4]

with bitacora_tab:
    st.caption("Todos los mantenimientos en orden, con sus actas, informes, facturas y garantías; resumen del gasto "
               "por año, garantías vigentes y observaciones.")
    a, b, c = st.columns(3)
    desde = a.date_input("Desde (opcional)", value=None, format="DD/MM/YYYY", key="bit_desde")
    corte = b.date_input("Hasta", value=hoy, format="DD/MM/YYYY", key="bit_corte")
    con_pdf = c.checkbox("También en PDF", value=True, key="bit_pdf", help="Usa Microsoft Word del equipo.")
    if st.button("Generar bitácora", type="primary"):
        if desde and desde > corte:
            st.error("La fecha «desde» es posterior a «hasta».")
        else:
            entregar("rep_bitacora", rep.bitacora_mantenimientos(s, v.id, corte, desde),
                     rep.nombre_archivo("Bitacora_Mantenimientos", v.placa, corte), con_pdf)
    descargas("rep_bitacora")

with garantias_tab:
    st.caption("Garantías técnicas vigentes o por vencer y garantía de fábrica, a una fecha.")
    a, b = st.columns(2)
    corte_g = a.date_input("Fecha de corte", value=hoy, format="DD/MM/YYYY", key="gar_corte")
    con_pdf_g = b.checkbox("También en PDF", value=True, key="gar_pdf")
    if st.button("Generar estado de garantías", type="primary"):
        entregar("rep_garantias", rep.estado_garantias(s, v.id, corte_g),
                 rep.nombre_archivo("Estado_Garantias", v.placa, corte_g), con_pdf_g)
    descargas("rep_garantias")

with hoja_tab:
    st.caption("En blanco: para que el conductor la llene a mano durante el mes. Llena: con lo registrado, para archivo.")
    a, b, c, d = st.columns(4)
    anio = a.number_input("Año", min_value=2000, max_value=2100, value=hoy.year, step=1, key="hoja_anio")
    mes = b.selectbox("Mes", range(1, 13), index=hoy.month - 1, format_func=lambda m: MESES[m - 1], key="hoja_mes")
    en_blanco = c.radio("Tipo", ["Llena", "En blanco"], horizontal=True, key="hoja_tipo") == "En blanco"
    con_pdf_h = d.checkbox("También en PDF", value=True, key="hoja_pdf")
    if st.button("Generar hoja mensual", type="primary"):
        nombre = f"Hoja_Uso_{'blanco_' if en_blanco else ''}{v.placa}_{int(anio)}-{int(mes):02d}.docx"
        entregar("rep_hoja", rep.hoja_mensual(s, v.id, int(anio), int(mes), en_blanco), nombre, con_pdf_h)
    descargas("rep_hoja")

with excel_tab:
    st.caption("Mantenimientos, ítems, garantías, uso diario y gasolina en hojas con filtros.")
    st.download_button("Descargar Excel", excel.libro(s, v.id, hoy), file_name=f"Bitacora_{v.placa}_{hoy}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")

if EDITA:
    with pestanas[4]:
        with st.form("firmas"):
            unidad = st.text_input("Unidad (aparece en el encabezado)", value=f["unidad"])
            a, b = st.columns(2)
            e_nom = a.text_input("Elaborado por: nombre", value=f["elabora_nombre"])
            e_car = b.text_input("Elaborado por: cargo", value=f["elabora_cargo"])
            r_nom = a.text_input("Revisado por: nombre", value=f["revisa_nombre"])
            r_car = b.text_input("Revisado por: cargo", value=f["revisa_cargo"])
            ok = st.form_submit_button("Guardar firmas", type="primary")
        if ok:
            sv.guardar_firmas(s, {"unidad": unidad, "elabora_nombre": e_nom, "elabora_cargo": e_car,
                                  "revisa_nombre": r_nom, "revisa_cargo": r_car})
            st.success("Firmas guardadas.")
