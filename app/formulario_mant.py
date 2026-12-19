"""Formulario de mantenimiento, compartido por «Cargar documentos» y «Registro manual»."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from sqlmodel import select

from app import comun
from bitacora import servicios as sv
from bitacora.dominio.modelos import Categoria, Contrato, Origen, TipoMantenimiento, Vehiculo

COL_CAT = {"Mano de obra": "mano_obra", "Repuestos": "repuesto", "Lubricantes": "lubricante", "Otro": "otro"}
CAT_COL = {v: k for k, v in COL_CAT.items()}


COLUMNAS_ITEMS = ["Factura", "Descripción", "Categoría", "Correctivo", "Partida", "Cantidad", "P. unitario",
                  "Valor sin IVA"]


def _filas_items(items: list[dict]) -> pd.DataFrame:
    filas = [{"Factura": i.get("factura", ""), "Descripción": i.get("descripcion", ""),
              "Categoría": CAT_COL.get(i.get("categoria", "otro"), "Otro"),
              "Correctivo": bool(i.get("correctivo", False)), "Partida": i.get("partida", ""),
              "Cantidad": str(i.get("cantidad") or "1"),
              "P. unitario": comun.a_dolares(i["precio_unitario_c"]) if i.get("precio_unitario_c") is not None else None,
              "Valor sin IVA": comun.a_dolares(i.get("valor_c", 0))} for i in items]
    df = pd.DataFrame(filas, columns=COLUMNAS_ITEMS)
    df["P. unitario"] = df["P. unitario"].astype("float64")
    return df


def _filas_garantias(garantias: list[dict]) -> pd.DataFrame:
    filas = [{"Repuestos": "repuesto" in g["cubre"], "Lubricantes": "lubricante" in g["cubre"],
              "Mano de obra": "mano_obra" in g["cubre"], "Meses": g["meses"], "Desde": g.get("desde"),
              "Hasta": g.get("hasta")} for g in garantias]
    df = pd.DataFrame(filas, columns=["Repuestos", "Lubricantes", "Mano de obra", "Meses", "Desde", "Hasta"])
    for col in ("Desde", "Hasta"):
        df[col] = pd.to_datetime(df[col]).dt.date
    return df


def _nulo(x):
    return x is None or (not isinstance(x, (list, dict)) and pd.isna(x))


def formulario(clave: str, vehiculo: Vehiculo, defaults: dict, origen: Origen) -> sv.MantenimientoIn | None:
    """Devuelve el mantenimiento armado al pulsar «Guardar» (o None). `defaults` usa los nombres de
    `MantenimientoIn` más `items`/`garantias` como listas de dicts y `nro_acta`, `nro_informe`, `archivo`."""
    s = comun.s()
    contratos = list(s.exec(select(Contrato).order_by(Contrato.codigo)))
    ids_contrato = [None] + [c.id for c in contratos]
    nombres_contrato = {c.id: c.codigo for c in contratos}
    tipos = [t.value for t in TipoMantenimiento]

    with st.form(f"form_{clave}"):
        a, b, c = st.columns(3)
        tipo = a.selectbox("Tipo", tipos, index=tipos.index(defaults.get("tipo", "preventivo")),
                           format_func=comun.TIPOS_MANT.get)
        nombre = b.text_input("Nombre", value=defaults.get("nombre", ""), placeholder="Mantenimiento 30.000 km")
        contrato_id = c.selectbox("Contrato / OC", ids_contrato,
                                  index=ids_contrato.index(defaults.get("contrato_id"))
                                  if defaults.get("contrato_id") in ids_contrato else 0,
                                  format_func=lambda i: "— Sin contrato —" if i is None else nombres_contrato[i])
        km_prog = a.number_input("Km programado (hito del plan)", min_value=0, step=5000,
                                 value=defaults.get("km_programado"))
        km_ing = b.number_input("Km de ingreso al taller", min_value=0, step=1, value=defaults.get("km_ingreso"))
        total = c.number_input("Total con IVA ($)", min_value=0.0, step=0.01, format="%.2f",
                               value=comun.a_dolares(defaults["total_c"]) if defaults.get("total_c") else None,
                               help="Vacío: suma de los ítems (sin IVA).")
        f_ejec = a.date_input("Fecha de ejecución", value=defaults.get("fecha_ejecucion"), format="DD/MM/YYYY")
        f_acta = b.date_input("Fecha del acta", value=defaults.get("fecha_acta"), format="DD/MM/YYYY")
        taller = c.text_input("Taller", value=defaults.get("taller", ""))
        nro_acta = a.text_input("Número de acta", value=defaults.get("nro_acta", ""))
        nro_informe = b.text_input("Número de informe", value=defaults.get("nro_informe", ""))
        orden = c.text_input("Orden de trabajo", value=defaults.get("orden_trabajo", ""))
        autorizado = st.checkbox("Taller autorizado por la marca", value=defaults.get("taller_autorizado", True))

        st.markdown("**Trabajos y repuestos** (valores sin IVA; «Valor sin IVA» es el subtotal de la línea)")
        items_df = st.data_editor(
            _filas_items(defaults.get("items", [])), num_rows="dynamic", width="stretch", key=f"items_{clave}",
            column_config={"Categoría": st.column_config.SelectboxColumn(options=list(COL_CAT), required=True,
                                                                         default="Otro"),
                           "Correctivo": st.column_config.CheckboxColumn(default=False),
                           "Cantidad": st.column_config.TextColumn(default="1"),
                           "P. unitario": st.column_config.NumberColumn(format="$ %.2f", min_value=0),
                           "Valor sin IVA": st.column_config.NumberColumn(format="$ %.2f", min_value=0)})
        st.markdown("**Garantías**")
        st.caption("Escriba las del acta (desde y hasta tal cual). Si la deja vacía y elige un contrato, se usan "
                   "las garantías del contrato contadas desde la fecha de ejecución.")
        gar_df = st.data_editor(
            _filas_garantias(defaults.get("garantias", [])), num_rows="dynamic", width="stretch",
            key=f"gar_{clave}",
            column_config={"Repuestos": st.column_config.CheckboxColumn(default=False),
                           "Lubricantes": st.column_config.CheckboxColumn(default=False),
                           "Mano de obra": st.column_config.CheckboxColumn(default=False),
                           "Meses": st.column_config.NumberColumn(min_value=1, step=1),
                           "Desde": st.column_config.DateColumn(format="DD/MM/YYYY"),
                           "Hasta": st.column_config.DateColumn(format="DD/MM/YYYY")})
        observacion = st.text_area("Observación", value=defaults.get("observacion", ""), height=68)
        guardar = st.form_submit_button("Guardar mantenimiento", type="primary")

    if not guardar:
        return None
    if f_ejec is None:
        st.error("Indique la fecha de ejecución.")
        return None
    items = []
    for _, r in items_df.iterrows():
        if _nulo(r["Descripción"]) or not str(r["Descripción"]).strip():
            continue
        items.append(sv.ItemIn(descripcion=str(r["Descripción"]).strip(),
                               categoria=Categoria(COL_CAT.get(r["Categoría"], "otro")),
                               correctivo=bool(r["Correctivo"]) if not _nulo(r["Correctivo"]) else False,
                               partida="" if _nulo(r["Partida"]) else str(r["Partida"]),
                               cantidad="1" if _nulo(r["Cantidad"]) or not str(r["Cantidad"]).strip()
                               else str(r["Cantidad"]).strip(),
                               precio_unitario_c=None if _nulo(r["P. unitario"]) else comun.a_centavos(r["P. unitario"]),
                               factura="" if _nulo(r["Factura"]) else str(r["Factura"]).strip(),
                               valor_c=0 if _nulo(r["Valor sin IVA"]) else comun.a_centavos(r["Valor sin IVA"])))
    garantias = []
    for _, r in gar_df.iterrows():
        cubre = [Categoria(COL_CAT[col]) for col in ("Repuestos", "Lubricantes", "Mano de obra")
                 if not _nulo(r[col]) and bool(r[col])]
        if not cubre:
            continue
        desde = None if _nulo(r["Desde"]) else r["Desde"]
        hasta = None if _nulo(r["Hasta"]) else r["Hasta"]
        meses = None if _nulo(r["Meses"]) else int(r["Meses"])
        if meses is None and desde and hasta:
            meses = max(1, (hasta.year - desde.year) * 12 + hasta.month - desde.month)
        if meses is None:
            st.error("En cada garantía indique los meses, o las fechas desde y hasta.")
            return None
        garantias.append(sv.GarantiaIn(cubre=cubre, meses=meses, desde=desde, hasta=hasta))
    respaldos = []
    if nro_acta.strip() or defaults.get("archivo"):
        respaldos.append(sv.RespaldoIn(tipo="acta", numero=nro_acta.strip(), fecha=f_acta,
                                       archivo=defaults.get("archivo", "")))
    if nro_informe.strip():
        respaldos.append(sv.RespaldoIn(tipo="informe", numero=nro_informe.strip(), fecha=f_acta,
                                       archivo=defaults.get("archivo_informe", "")))
    respaldos += [sv.RespaldoIn(**r) for r in defaults.get("respaldos_extra", [])]   # facturas y memorando
    try:
        return sv.MantenimientoIn(
            vehiculo_id=vehiculo.id, contrato_id=contrato_id, tipo=TipoMantenimiento(tipo), nombre=nombre.strip(),
            km_programado=None if km_prog is None else int(km_prog),
            km_ingreso=None if km_ing is None else int(km_ing),
            fecha_ejecucion=f_ejec, fecha_acta=f_acta, taller=taller.strip(), taller_autorizado=autorizado,
            orden_trabajo=orden.strip(), total_c=None if total is None else comun.a_centavos(total),
            origen=origen, clave_origen=f"acta:{nro_acta.strip()}" if origen == Origen.acta and nro_acta.strip()
            else None,
            observacion=observacion.strip(), items=items, respaldos=respaldos,
            garantias=garantias if garantias or contrato_id is None else None)
    except ValueError as exc:
        comun.mostrar_error(exc)
        return None


def guardar(propuesta: sv.MantenimientoIn) -> bool:
    try:
        r = sv.registrar_mantenimiento(comun.s(), propuesta)
    except sv.ErrorValidacion as exc:
        comun.mostrar_error(exc)
        return False
    st.success(f"Guardado: {r.mantenimiento.nombre or 'mantenimiento'} del "
               f"{comun.ffecha(r.mantenimiento.fecha_ejecucion)}.")
    comun.mostrar_alertas(r.avisos)
    return True


def defaults_de_acta(a, contrato_id: int | None, archivo: str, respaldos_extra: list[dict] | None = None) -> dict:
    """ActaLeida → valores iniciales del formulario (lo que falte queda vacío)."""
    return {
        "tipo": "correctivo" if a.correctivo else "preventivo",
        "nombre": (f"Mantenimiento {a.km:,} km".replace(",", ".") if a.km
                   else "Mantenimiento correctivo" if a.correctivo else ""),
        "contrato_id": contrato_id, "km_programado": a.km, "fecha_ejecucion": a.fecha_ejecucion or a.fecha_acta,
        "fecha_acta": a.fecha_acta, "taller": a.proveedor, "total_c": a.total_c, "nro_acta": a.numero,
        "archivo": archivo, "km_ingreso": a.km_ingreso, "nro_informe": a.numero_informe,
        "orden_trabajo": a.orden_trabajo, "respaldos_extra": respaldos_extra or [],
        "items": [{"descripcion": i.descripcion, "categoria": i.categoria.value, "correctivo": i.correctivo,
                   "partida": i.partida, "valor_c": i.valor_c, "cantidad": i.cantidad,
                   "precio_unitario_c": i.precio_unitario_c, "factura": i.factura} for i in a.items],
        "garantias": [{"cubre": [c.value for c in g.cubre], "meses": g.meses, "desde": g.desde, "hasta": g.hasta}
                      for g in a.garantias],
    }

