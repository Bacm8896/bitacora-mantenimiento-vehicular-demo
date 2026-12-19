"""Mantenimientos: historial y detalle, importar del gestor, cargar actas y registro manual."""
import hashlib
from datetime import date

import pandas as pd
import streamlit as st
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app import comun, formulario_mant
from bitacora import servicios as sv
from bitacora.archivos import ArchivoNoValido, validar as validar_archivo
from bitacora.dominio.modelos import Contrato, Evento, Origen
from bitacora.ingreso import actas, facturas
from bitacora.ingreso import gestor as ig
from bitacora.reglas import garantias as rg

s = comun.s()
st.title("Mantenimientos")
v = comun.exigir_vehiculo()

EDITA = comun.puede_editar()
pestanas = st.tabs(["Historial"] + (["Importar del gestor", "Cargar documentos", "Registro manual"] if EDITA else []))
historial = pestanas[0]

# ---------------------------------------------------------------- historial
with historial:
    ver_anulados = st.toggle("Mostrar anulados", value=False)
    ms = sv.mantenimientos_de(s, v.id, incluir_anulados=ver_anulados)[::-1]
    if not ms:
        st.info("Aún no hay mantenimientos. Impórtelos del gestor, cargue las actas o regístrelos a mano.")
    else:
        def _acta(m):
            return next((r.numero for r in m.respaldos if r.tipo == "acta"), "")

        st.dataframe(pd.DataFrame([{
            "Fecha": m.fecha_ejecucion, "Mantenimiento": m.nombre, "Tipo": comun.TIPOS_MANT[m.tipo.value],
            "Km": comun.miles(m.km_ingreso), "Total": comun.a_dolares(m.total_c), "Acta": _acta(m),
            "Origen": comun.ORIGENES[m.origen.value], "Pago": m.estado_pago,
            "Estado": "Anulado" if m.anulado else ""} for m in ms]),
            hide_index=True, width="stretch",
            column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY"),
                           "Total": st.column_config.NumberColumn(format="$ %.2f")})

        por_id = {m.id: m for m in ms}
        mid = st.selectbox("Ver detalle", list(por_id),
                           format_func=lambda i: f"{comun.ffecha(por_id[i].fecha_ejecucion)} · {por_id[i].nombre}")
        m = por_id[mid]
        hoy = date.today()
        a, b, c = st.columns(3)
        a.markdown(f"**Tipo:** {comun.TIPOS_MANT[m.tipo.value]}  \n**Km programado:** {comun.fkm(m.km_programado)}  \n"
                   f"**Km de ingreso:** {comun.fkm(m.km_ingreso)}")
        contrato = s.get(Contrato, m.contrato_id) if m.contrato_id else None
        b.markdown(f"**Ejecución:** {comun.ffecha(m.fecha_ejecucion)}  \n**Acta:** {comun.ffecha(m.fecha_acta)}  \n"
                   f"**Contrato:** {contrato.codigo if contrato else '—'}")
        c.markdown(f"**Taller:** {m.taller or '—'}{'' if m.taller_autorizado else ' (no autorizado)'}  \n"
                   f"**Total:** {comun.usd(m.total_c)}  \n**Origen:** {comun.ORIGENES[m.origen.value]}")
        if m.anulado:
            st.error(f"Anulado: {m.motivo_anulacion}")
        if m.items:
            st.dataframe(pd.DataFrame([{"Descripción": i.descripcion,
                                        "Categoría": comun.CATEGORIAS[i.categoria.value],
                                        "Correctivo": i.correctivo, "Partida": i.partida,
                                        "Valor sin IVA": comun.a_dolares(i.valor_c)} for i in m.items]),
                         hide_index=True, width="stretch",
                         column_config={"Valor sin IVA": st.column_config.NumberColumn(format="$ %.2f")})
        if m.garantias:
            st.dataframe(pd.DataFrame([{"Cubre": ", ".join(comun.CATEGORIAS[c] for c in g.cubre),
                                        "Meses": g.meses, "Desde": g.desde, "Hasta": rg.hasta(g),
                                        "Estado": comun.ESTADOS_GARANTIA[rg.estado(g, hoy)]} for g in m.garantias]),
                         hide_index=True, width="stretch",
                         column_config={"Desde": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                        "Hasta": st.column_config.DateColumn(format="DD/MM/YYYY")})
        if m.respaldos:
            st.dataframe(pd.DataFrame([{"Tipo": r.tipo, "Número": r.numero, "Fecha": r.fecha,
                                        "Valor": comun.a_dolares(r.valor_c) if r.valor_c is not None else None,
                                        "Archivo": r.archivo} for r in m.respaldos]),
                         hide_index=True, width="stretch",
                         column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                        "Valor": st.column_config.NumberColumn(format="$ %.2f")})
            for r in m.respaldos:
                ruta = comun.archivo_guardado(r.archivo)
                if ruta:
                    st.download_button(f"Descargar {r.tipo} {r.numero}", ruta.read_bytes(), file_name=ruta.name,
                                       key=f"desc_{r.id}")

        if EDITA and not m.anulado:
            if m.origen == Origen.gestor:
                st.caption("Viene del Gestor de Pagos: para corregirlo, corríjalo allá y vuelva a importar.")
            else:
                with st.expander("Corregir"):
                    numeros = {t: next((r.numero for r in m.respaldos if r.tipo == t), "") for t in ("acta", "informe")}
                    with st.form(f"corregir_{m.id}"):
                        a, b, c = st.columns(3)
                        nombre = a.text_input("Nombre", value=m.nombre)
                        km_prog = b.number_input("Km del plan", min_value=0, step=5000, value=m.km_programado)
                        km_ing = c.number_input("Km de ingreso", min_value=0, step=1, value=m.km_ingreso)
                        f_ejec = a.date_input("Fecha de ejecución", value=m.fecha_ejecucion, format="DD/MM/YYYY")
                        f_acta = b.date_input("Fecha del acta", value=m.fecha_acta, format="DD/MM/YYYY")
                        total = c.number_input("Total con IVA ($)", min_value=0.0, step=0.01, format="%.2f",
                                               value=comun.a_dolares(m.total_c))
                        nro_acta = a.text_input("Número de acta", value=numeros["acta"])
                        nro_inf = b.text_input("Número de informe", value=numeros["informe"])
                        orden = c.text_input("Orden de trabajo", value=m.orden_trabajo)
                        taller = a.text_input("Taller", value=m.taller)
                        autorizado = st.checkbox("Taller autorizado", value=m.taller_autorizado)
                        obs = st.text_area("Observación", value=m.observacion, height=68)
                        motivo = st.text_input("Motivo de la corrección")
                        ok = st.form_submit_button("Guardar corrección")
                    if ok:
                        nuevos = {"nombre": nombre.strip(), "km_programado": km_prog, "km_ingreso": km_ing,
                                  "fecha_ejecucion": f_ejec, "fecha_acta": f_acta, "total_c": comun.a_centavos(total),
                                  "taller": taller, "orden_trabajo": orden, "taller_autorizado": autorizado,
                                  "observacion": obs}
                        cambios = {k: val for k, val in nuevos.items() if getattr(m, k) != val}
                        nros = {t: v.strip() for t, v in (("acta", nro_acta), ("informe", nro_inf))
                                if v.strip() != numeros[t]}
                        if not cambios and not nros:
                            st.info("No hay cambios.")
                        else:
                            try:
                                # todo o nada: si un número falla, no queda guardado ningún otro cambio
                                if cambios:
                                    sv.corregir_mantenimiento(s, m.id, cambios, motivo, guardar=False)
                                for t, v in nros.items():
                                    sv.corregir_numero_respaldo(s, m.id, t, v, motivo, guardar=False)
                                s.commit()
                            except sv.ErrorValidacion as exc:
                                s.rollback()
                                comun.mostrar_error(exc)
                            except IntegrityError:
                                s.rollback()
                                st.error("No se pudo guardar: uno de los números ya está en otro mantenimiento.")
                            else:
                                st.success("Corrección guardada.")
                                st.rerun()
            with st.expander("Anular"):
                with st.form(f"anular_{m.id}"):
                    motivo = st.text_input("Motivo de la anulación")
                    ok = st.form_submit_button("Anular mantenimiento")
                if ok:
                    try:
                        sv.anular_mantenimiento(s, m.id, motivo)
                    except sv.ErrorValidacion as exc:
                        comun.mostrar_error(exc)
                    else:
                        st.rerun()
        eventos = list(s.exec(select(Evento).where(Evento.entidad == "mantenimiento", Evento.entidad_id == m.id)
                              .order_by(Evento.momento)))
        if eventos:
            with st.expander("Historial de cambios"):
                st.dataframe(pd.DataFrame([{"Fecha": ev.momento, "Acción": ev.accion, "Detalle": str(ev.detalle)}
                                           for ev in eventos]), hide_index=True, width="stretch")

TIPOS_ACTA = ("pdf", "docx", "xml")

if not EDITA:                         # solo consulta: las demás pestañas guardan archivos y datos
    st.stop()
importar, acta, manual = pestanas[1:]

# ---------------------------------------------------------------- importar del gestor
with importar:
    st.caption("En el Gestor de Pagos: **Historial y saldos → Pagos → Exportar a bitácora**. Suba aquí ese archivo. "
               "Se puede subir las veces que haga falta: lo ya importado no se duplica, solo se actualiza.")
    subido = st.file_uploader("Archivo del gestor (.json)", type=["json"], key="json_gestor")
    if subido is not None:
        try:
            validar_archivo(subido.name, subido.getvalue(), ("json",))
            archivo = ig.leer(subido.getvalue())
        except (ig.ErrorArchivo, ArchivoNoValido) as exc:
            st.error(str(exc))
        else:
            filas = ig.previsualizar(s, archivo)
            etiquetas = {ig.NUEVO: "Nuevo", ig.ACTUALIZAR: "Se actualiza", ig.SIN_CAMBIOS: "Sin cambios",
                         ig.ERROR: "No se importa"}
            st.dataframe(pd.DataFrame([{"Mantenimiento": f.paquete.mantenimiento.nombre,
                                        "Fecha": f.paquete.mantenimiento.fecha_ejecucion,
                                        "Acción": etiquetas[f.accion], "Detalle": f.mensaje} for f in filas]),
                         hide_index=True, width="stretch",
                         column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY")})
            pendientes = sum(f.accion in (ig.NUEVO, ig.ACTUALIZAR) for f in filas)
            if st.button(f"Importar ({pendientes})", type="primary", disabled=not pendientes):
                r = ig.importar(s, archivo)
                st.success(f"Nuevos: {r.nuevos} · actualizados: {r.actualizados} · sin cambios: {r.sin_cambios}")
                for e in r.errores:
                    st.error(e)
                comun.mostrar_alertas(r.avisos)

# ---------------------------------------------------------------- cargar acta
with acta:
    st.caption("Suba los documentos de **un mismo mantenimiento**: acta, informe de satisfacción, memorando de pago "
               "y/o facturas (PDF, Word o XML del SRI). Basta con uno; con más, la app junta los datos (las facturas "
               "dan el km real de ingreso y la fecha). Revise el formulario, complete lo que falte y guarde. "
               "Un PDF escaneado no tiene texto: llénelo a mano.")
    subidos = st.file_uploader("Documentos (.pdf, .docx o .xml)", type=list(TIPOS_ACTA),
                               accept_multiple_files=True, key="acta_archivos")
    if subidos:
        documentos, leidas_facturas, huellas, archivos = [], [], [], {}
        for subido in subidos:
            destino = comun.guardar_subida(subido, "actas", TIPOS_ACTA)
            if destino is None:
                continue
            huellas.append(destino.name[:12])
            relativo = str(destino.relative_to(comun.carpeta_archivos()))
            try:
                texto = "" if destino.suffix.lower() == ".xml" else actas.texto_de(destino)
                if destino.suffix.lower() == ".xml" or facturas.es_factura(texto):
                    f = facturas.leer(destino, texto or None)
                    leidas_facturas.append(f)
                    archivos[("factura", f.numero)] = relativo
                    st.write(f":material/receipt: **{subido.name}**: factura {f.numero or '¿?'}")
                elif not texto.strip():
                    st.warning(f"**{subido.name}**: no tiene texto (¿escaneado?). Ingrese sus datos a mano.")
                else:
                    d = actas.leer_acta(texto)
                    documentos.append(d)
                    tipo = "acta definitiva" if d.documento == "acta" and d.tipo_acta == "definitiva" else d.documento
                    archivos.setdefault((tipo, ""), relativo)
                    st.write(f":material/description: **{subido.name}**: {tipo}")
            except Exception as exc:  # archivo dañado o no legible: se informa y se sigue con los demás
                st.error(f"No se pudo leer {subido.name}: {exc}")
        leida = actas.combinar(documentos, leidas_facturas)
        if leida.faltantes:
            st.warning("No se encontró en los documentos: " + ", ".join(leida.faltantes) + ". Complételo a mano.")
        for aviso in leida.avisos:
            st.warning(aviso)
        contrato = s.exec(select(Contrato).where(Contrato.codigo == leida.orden_compra)).first() \
            if leida.orden_compra else None
        if leida.orden_compra and contrato is None:
            st.info(f"Los documentos son de la OC {leida.orden_compra}, que no está registrada en **Ajustes**. "
                    "Puede guardarlo sin contrato: las garantías se toman del acta o del informe.")
        if leida.placa and leida.placa.replace("-", "") != v.placa.replace("-", ""):
            st.warning(f"Los documentos mencionan la placa {leida.placa}, distinta de {v.placa}.")
        extra = [{"tipo": "factura", "numero": f.numero, "fecha": f.fecha_emision, "valor_c": f.total_c,
                  "archivo": archivos.get(("factura", f.numero), "")} for f in leidas_facturas]
        if leida.numero_memo or ("memorando", "") in archivos:
            extra.append({"tipo": "memorando", "numero": leida.numero_memo,
                          "archivo": archivos.get(("memorando", ""), "")})
        if leida.acta_definitiva:
            extra.append({"tipo": "acta definitiva", "numero": leida.acta_definitiva,
                          "fecha": leida.fecha_acta_definitiva, "archivo": archivos.get(("acta definitiva", ""), "")})
        defaults = formulario_mant.defaults_de_acta(leida, contrato.id if contrato else None,
                                                    archivos.get(("acta", ""), ""), extra)
        defaults["archivo_informe"] = archivos.get(("informe", ""), "")
        clave = hashlib.sha256("".join(sorted(huellas)).encode()).hexdigest()[:12]
        propuesta = formulario_mant.formulario(f"acta_{clave}", v, defaults, Origen.acta)
        if propuesta is not None:
            formulario_mant.guardar(propuesta)

# ---------------------------------------------------------------- registro manual
with manual:
    st.caption("Para un mantenimiento sin acta en PDF/Word (por ejemplo, un arreglo pagado por caja chica o un siniestro).")
    propuesta = formulario_mant.formulario("manual", v, {"taller_autorizado": True}, Origen.manual)
    if propuesta is not None:
        formulario_mant.guardar(propuesta)
