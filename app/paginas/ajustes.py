"""Ajustes: contratos (rango de km y garantías), conductores, respaldo de la base y, para administradores,
usuarios y registro de accesos."""
import hashlib
from datetime import date

import pandas as pd
import streamlit as st
from sqlmodel import select

from app import comun
from bitacora import servicios as sv
from bitacora import usuarios
from bitacora.archivos import ArchivoNoValido, validar as validar_archivo
from bitacora.datos import respaldo
from bitacora.ingreso.actas import texto_de
from bitacora.ingreso.contratos import combinar as combinar_contratos, leer_contrato
from bitacora.dominio.modelos import Contrato, Rol
from bitacora.seguridad import NOMBRES_ROL

s = comun.s()
st.title("Ajustes")
ADMIN = comun.es_admin()
EDITA = comun.puede_editar()
pestanas = st.tabs(["Contratos", "Conductores"] + (["Respaldo", "Usuarios"] if ADMIN else []))
contratos_tab, conductores_tab = pestanas[:2]

def _garantias_de(m_rep, m_lub, m_mo) -> list[dict]:
    por_meses: dict[int, list[str]] = {}
    for cat, meses in (("repuesto", m_rep), ("lubricante", m_lub), ("mano_obra", m_mo)):
        if meses:
            por_meses.setdefault(int(meses), []).append(cat)
    return [{"cubre": cubre, "meses": meses, "tipo": "Técnica"} for meses, cubre in por_meses.items()]


def _meses_actuales(c: Contrato | None) -> dict[str, int]:
    return {cat: g["meses"] for g in (c.garantias if c else []) or [] for cat in g["cubre"]}


def _formulario_contrato(clave: str, d: dict, boton: str):
    """Campos del contrato con valores iniciales `d`. Devuelve (código, datos) al pulsar el botón, o None."""
    with st.form(clave):
        a, b, c = st.columns(3)
        codigo = a.text_input("Código de la OC o contrato", value=d.get("codigo", ""), placeholder="Ej.: IC-IEJ-901-2026")
        proveedor = b.text_input("Proveedor", value=d.get("proveedor", ""))
        fin = c.date_input("Fecha de fin del plazo", value=d.get("fecha_fin"), format="DD/MM/YYYY")
        km_desde = a.number_input("Desde el km", min_value=0, step=5000, value=d.get("km_desde"))
        km_hasta = b.number_input("Hasta el km", min_value=0, step=5000, value=d.get("km_hasta"))
        c.caption("Rango de km que cubre (por ejemplo, 40.000 a 70.000). Si la OC no lo dice, déjelo vacío.")
        st.markdown("**Garantía técnica (meses)**")
        meses = d.get("meses", {})
        a, b, c = st.columns(3)
        m_rep = a.number_input("Repuestos", min_value=0, step=1, value=meses.get("repuesto", 12))
        m_lub = b.number_input("Lubricantes", min_value=0, step=1, value=meses.get("lubricante", meses.get("repuesto", 12)))
        m_mo = c.number_input("Mano de obra", min_value=0, step=1, value=meses.get("mano_obra", 6))
        ok = st.form_submit_button(boton, type="primary")
    if not ok:
        return None
    return codigo, dict(proveedor=proveedor.strip(), fecha_fin=fin,
                        km_desde=None if km_desde is None else int(km_desde),
                        km_hasta=None if km_hasta is None else int(km_hasta),
                        garantias=_garantias_de(m_rep, m_lub, m_mo))


with contratos_tab:
    contratos = list(s.exec(select(Contrato).order_by(Contrato.codigo)))
    if contratos:
        st.dataframe(pd.DataFrame([{
            "Código": c.codigo, "Proveedor": c.proveedor or "—", "Desde km": comun.miles(c.km_desde) or "—",
            "Hasta km": comun.miles(c.km_hasta) or "—", "Fin": comun.ffecha(c.fecha_fin) if c.fecha_fin else "—",
            "Garantías": "; ".join(f"{', '.join(comun.CATEGORIAS.get(x, x) for x in g['cubre'])}: {g['meses']} meses"
                                   for g in c.garantias or [])} for c in contratos]),
            hide_index=True, width="stretch")

    if EDITA:
        st.markdown("**Agregar una orden de compra o contrato**")
        st.caption("Suba el PDF (o Word) de la orden de compra y, si hace falta, también el TDR: la app llena el "
                   "formulario (lo de la orden de compra manda; el TDR completa lo que falte, como el rango de km o la "
                   "garantía de lubricantes) y usted lo revisa antes de guardar. También puede escribir los datos a "
                   "mano. Los del Gestor de Pagos se crean solos al importar.")
        archivos = st.file_uploader("Orden de compra y TDR (.pdf o .docx)", type=["pdf", "docx"],
                                    accept_multiple_files=True, key="oc_archivo")
        propuesta, clave = {}, "contrato_nuevo"
        if archivos:
            leidos, huellas = [], []
            for archivo in archivos:
                destino = comun.guardar_subida(archivo, "contratos", ("pdf", "docx"))
                if destino is None:
                    continue
                huellas.append(destino.name[:12])
                try:
                    texto = texto_de(destino)
                except Exception as exc:  # archivo dañado: se sigue con los demás
                    st.error(f"No se pudo leer {archivo.name}: {exc}")
                    continue
                if not texto.strip():
                    st.warning(f"**{archivo.name}** no tiene texto (¿escaneado?): complete los datos a mano.")
                    continue
                leido = leer_contrato(texto)
                leidos.append(leido)
                st.write(f":material/description: **{archivo.name}**: {'TDR' if leido.es_tdr else 'orden de compra o contrato'}")
            clave = "contrato_" + hashlib.sha256("".join(sorted(huellas)).encode()).hexdigest()[:12]
            if leidos:
                leido = combinar_contratos(leidos)
                propuesta = {"codigo": leido.codigo, "proveedor": leido.proveedor, "fecha_fin": leido.fecha_fin,
                             "km_desde": leido.km_desde, "km_hasta": leido.km_hasta, "meses": leido.meses}
                if all(x.es_tdr for x in leidos):
                    st.info("Solo subió el TDR: el código, el proveedor y la fecha de fin están en la orden de compra.")
                if leido.faltantes:
                    st.warning("No se encontró en los documentos: " + ", ".join(leido.faltantes) + ". Revise o complete "
                               "a mano." + (" Los lubricantes se proponen con los meses de repuestos."
                                            if "garantía de lubricantes" in leido.faltantes else ""))
                else:
                    st.success("Datos leídos: revíselos y pulse **Agregar contrato**.")
        enviado = _formulario_contrato(clave, propuesta, "Agregar contrato")
        if enviado:
            try:
                sv.registrar_contrato(s, enviado[0], **enviado[1])
            except sv.ErrorValidacion as exc:
                comun.mostrar_error(exc)
            else:
                st.rerun()

        if contratos:
            with st.expander("Corregir o eliminar un contrato"):
                cid = st.selectbox("Contrato", [c.id for c in contratos],
                                   format_func=lambda i: next(c.codigo for c in contratos if c.id == i), key="contrato_editar")
                actual = next(c for c in contratos if c.id == cid)
                enviado = _formulario_contrato(f"contrato_editar_{cid}", {
                    "codigo": actual.codigo, "proveedor": actual.proveedor, "fecha_fin": actual.fecha_fin,
                    "km_desde": actual.km_desde, "km_hasta": actual.km_hasta, "meses": _meses_actuales(actual)},
                    "Guardar cambios")
                if enviado:
                    try:
                        sv.actualizar_contrato(s, cid, enviado[0], **enviado[1])
                    except sv.ErrorValidacion as exc:
                        comun.mostrar_error(exc)
                    else:
                        st.rerun()
                st.caption("Eliminar solo es posible si ningún mantenimiento usa el contrato (por ejemplo, si se creó "
                           "por error). Los cambios quedan registrados.")
                if st.button(f"Eliminar {actual.codigo}", key=f"eliminar_{cid}"):
                    try:
                        sv.eliminar_contrato(s, cid)
                    except sv.ErrorValidacion as exc:
                        comun.mostrar_error(exc)
                    else:
                        st.rerun()

with conductores_tab:
    todos = sv.conductores(s, solo_activos=False)
    if todos:
        st.dataframe(pd.DataFrame([{"Nombre": c.nombres, "Activo": c.activo} for c in todos]),
                     hide_index=True, width="stretch")
        if EDITA:
            with st.expander("Corregir o eliminar un conductor"):
                cid = st.selectbox("Conductor", [c.id for c in todos], key="conductor_editar",
                                   format_func=lambda i: next(c.nombres for c in todos if c.id == i))
                actual = next(c for c in todos if c.id == cid)
                with st.form(f"conductor_editar_{cid}"):
                    nuevo = st.text_input("Nombre", value=actual.nombres)
                    activo = st.checkbox("Activo (aparece en las listas de uso y gasolina)", value=actual.activo)
                    ok = st.form_submit_button("Guardar cambios", type="primary")
                if ok:
                    try:
                        sv.actualizar_conductor(s, cid, nuevo, activo)
                    except sv.ErrorValidacion as exc:
                        comun.mostrar_error(exc)
                    else:
                        st.rerun()
                st.caption("Eliminar solo es posible si el conductor no figura en el uso diario ni en la gasolina (por "
                           "ejemplo, si se creó por error); si figura, desmárquelo como activo.")
                if st.button(f"Eliminar {actual.nombres}", key=f"eliminar_conductor_{cid}"):
                    try:
                        sv.eliminar_conductor(s, cid)
                    except sv.ErrorValidacion as exc:
                        comun.mostrar_error(exc)
                    else:
                        st.rerun()
    if EDITA:
        with st.form("conductor"):
            nombres = st.text_input("Nombre del conductor")
            ok = st.form_submit_button("Agregar conductor", type="primary")
        if ok:
            try:
                sv.crear_conductor(s, nombres)
            except sv.ErrorValidacion as exc:
                comun.mostrar_error(exc)
            else:
                st.rerun()

# ---------------------------------------------------------------- respaldo
if ADMIN:
    with pestanas[2]:
        st.markdown("**Respaldo cifrado**")
        st.caption("Contiene toda la bitácora: vehículo, mantenimientos, garantías, uso, gasolina, conductores y firmas. "
                   "Se cifra con su contraseña; sin ella no se puede abrir ni restaurar, y no hay forma de recuperarla. "
                   "Guárdelo en una carpeta protegida (OneDrive institucional) y la contraseña aparte.")
        with st.form("respaldo_cifrado", clear_on_submit=True):
            a, b = st.columns(2)
            clave1 = a.text_input("Contraseña", type="password",
                                  help=f"Al menos {respaldo.MINIMO_CONTRASENA} caracteres.")
            clave2 = b.text_input("Repita la contraseña", type="password")
            preparar = st.form_submit_button("Preparar respaldo", type="primary")
        if preparar:
            if clave1 != clave2:
                st.error("Las contraseñas no coinciden.")
            else:
                try:
                    st.session_state["respaldo_listo"] = respaldo.exportar_cifrado(s, clave1)
                except ValueError as exc:
                    comun.mostrar_error(exc)
        if st.session_state.get("respaldo_listo"):
            st.download_button("Descargar respaldo cifrado", st.session_state["respaldo_listo"],
                               file_name=f"respaldo_bitacora_{date.today():%Y%m%d}.respaldo",
                               mime="application/octet-stream", on_click=lambda: st.session_state.pop("respaldo_listo"))

        archivo_db = comun.ruta_sqlite()
        if archivo_db:
            copias = sorted((archivo_db.parent / "respaldos").glob("*.db"), reverse=True)
            st.caption(f"Copias automáticas diarias de la base en esta computadora: {len(copias)}"
                       + (f" (última: {copias[0].name})" if copias else "") + ". Se guardan junto a la base, en "
                       "datos/respaldos/, y se conservan las últimas " + str(respaldo.COPIAS_A_CONSERVAR) + ".")
        else:
            st.caption("La base está en el servidor: sus copias automáticas las hace el servidor, no esta computadora.")

        st.divider()
        st.markdown("**Restaurar un respaldo**")
        archivo = st.file_uploader("Respaldo (.respaldo)", type=["respaldo", "json"], key="respaldo")
        if archivo:
            contenido = archivo.getvalue()
            try:
                validar_archivo(archivo.name, contenido, ("respaldo", "json"))
            except ArchivoNoValido as exc:
                st.error(str(exc))
                contenido = b""
            clave = ""
            if contenido and respaldo.es_cifrado(contenido):
                clave = st.text_input("Contraseña del respaldo", type="password", key="clave_restaurar")
            datos = None
            if contenido and (clave or not respaldo.es_cifrado(contenido)):
                try:
                    datos = respaldo.leer_archivo(contenido, clave)
                except (ValueError, UnicodeDecodeError) as exc:
                    st.error(str(exc))
            if datos:
                cuentas = {t: len(f) for t, f in datos["tablas"].items() if f}
                st.markdown(f"Respaldo del {datos.get('fecha', '¿?')[:10]} · versión {datos.get('version_app', '¿?')} · "
                            f"{cuentas.get('vehiculo', 0)} vehículos, {cuentas.get('mantenimiento', 0)} mantenimientos, "
                            f"{cuentas.get('usodiario', 0)} días de uso.")
                vacia = respaldo.vacia(s)
                confirmar = True
                if not vacia:
                    st.error("La base actual tiene datos y se reemplazarán por completo. Prepare antes un respaldo de "
                             "la base actual.", icon=":material/warning:")
                    confirmar = st.text_input("Escriba REEMPLAZAR para confirmar") == "REEMPLAZAR"
                if st.button("Restaurar", disabled=not confirmar):
                    try:
                        cuentas = respaldo.importar(s, datos, reemplazar=not vacia)
                    except (ValueError, KeyError) as exc:
                        s.rollback()
                        comun.mostrar_error(exc)
                    else:
                        st.success("Base restaurada: " + ", ".join(f"{t} {n}" for t, n in cuentas.items() if n) + ".")


if ADMIN:
    with pestanas[3]:
        st.markdown("Quién puede entrar a la app en el servidor y qué puede hacer. Se entra con el correo "
                    "institucional y la contraseña de la computadora. Los usuarios no se borran: se desactivan.")
        st.caption("**Administrador**: acceso completo · **Chofer**: solo registra el uso diario (km del día y si se "
                   "usó o no) y la gasolina con su factura · **Supervisor**: ve todo y genera los reportes, sin modificar nada.")
        lista = usuarios.listar(s)
        if lista:
            st.dataframe(pd.DataFrame([{
                "Correo": u.correo, "Nombre": u.nombre, "Rol": NOMBRES_ROL[u.rol],
                "Activo": "Sí" if u.activo else "No",
                "Último ingreso": u.ultimo_acceso.strftime("%d/%m/%Y %H:%M") if u.ultimo_acceso else "—",
            } for u in lista]), hide_index=True, width="stretch")
        else:
            st.info("Todavía no hay usuarios. Agregue al menos un administrador.")

        with st.form("nuevo_usuario", clear_on_submit=True):
            st.markdown("**Agregar usuario**")
            a, b, c = st.columns(3)
            correo = a.text_input("Correo institucional", placeholder="nombre.apellido@...")
            nombre = b.text_input("Nombre")
            rol = c.selectbox("Rol", list(Rol), index=list(Rol).index(Rol.lector), format_func=NOMBRES_ROL.get)
            if st.form_submit_button("Agregar", type="primary"):
                try:
                    u = usuarios.crear(s, correo, nombre, rol)
                    st.success(f"Usuario {u.correo} agregado.")
                    st.rerun()
                except sv.ErrorValidacion as exc:
                    s.rollback()
                    comun.mostrar_error(exc)

        if lista:
            st.markdown("**Cambiar un usuario**")
            a, b, c = st.columns([2, 2, 1])
            uid = a.selectbox("Usuario", [u.id for u in lista],
                              format_func=lambda i: next(u.correo for u in lista if u.id == i))
            elegido = next(u for u in lista if u.id == uid)
            nuevo_rol = b.selectbox("Rol", list(Rol), index=list(Rol).index(elegido.rol), format_func=NOMBRES_ROL.get,
                                    key=f"rol_{uid}")
            activo = c.toggle("Activo", value=elegido.activo, key=f"activo_{uid}")
            if st.button("Guardar cambios del usuario"):
                try:
                    usuarios.cambiar_rol(s, uid, nuevo_rol)
                    usuarios.activar(s, uid, activo)
                    st.success("Cambios guardados.")
                    st.rerun()
                except sv.ErrorValidacion as exc:
                    s.rollback()
                    comun.mostrar_error(exc)

        st.divider()
        st.markdown("**Registro de accesos** (se conservan un año)")
        registros = usuarios.accesos(s)
        if registros:
            st.dataframe(pd.DataFrame([{
                "Fecha y hora": r.momento.strftime("%d/%m/%Y %H:%M:%S"), "Correo": r.correo,
                "Resultado": r.resultado, "Computadora (IP)": r.ip, "Detalle": r.detalle,
            } for r in registros]), hide_index=True, width="stretch")
        else:
            st.caption("Todavía no hay ingresos registrados (el ingreso con correo llega en la siguiente fase).")
