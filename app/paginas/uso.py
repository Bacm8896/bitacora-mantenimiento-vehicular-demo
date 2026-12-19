"""Uso diario: formulario del día, vista del mes y días sin uso en bloque."""
import calendar
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from app import comun
from bitacora import servicios as sv
from bitacora.ingreso import uso
from bitacora.reglas import km as rkm

s = comun.s()
st.title("Uso diario")
v = comun.exigir_vehiculo()
hoy = date.today()
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]

usos = sv.usos_de(s, v.id)
conductores = sv.conductores(s)



def _alertas_mantenimiento():
    """Aviso de mantenimiento próximo o vencido según el km actual (para tramitar el turno a tiempo)."""
    e = sv.estado_vehiculo(s, v.id, hoy)
    return [a for a in e.alertas if a.tipo in ("mantenimiento_proximo", "mantenimiento_vencido")]


al_abrir = _alertas_mantenimiento()
comun.mostrar_alertas(al_abrir)

# ---------------------------------------------------------------- formulario del día
if comun.puede_registrar_uso():
    st.subheader("Registrar un día")
    st.caption("Anote el km que marca el **odómetro al terminar el día** (en la tarde o a la mañana siguiente, "
               "antes de salir). La app calcula los km usados contra la lectura anterior.")
    dia = st.date_input("Día que se usó", value=hoy, max_value=hoy, format="DD/MM/YYYY", key="uso_fecha")
    existente = next((u for u in usos if u.fecha == dia), None)
    anterior = sv.lectura_anterior(s, v.id, dia)
    if existente:
        st.caption("Este día ya está registrado: al guardar se corrige (queda constancia del cambio).")
    with st.form(f"uso_{dia.isoformat()}"):
        usado = st.radio("¿Se usó el vehículo?", ["Sí", "No"], horizontal=True,
                         index=0 if not existente or existente.usado else 1) == "Sí"
        a, b, c = st.columns(3)
        km_fin = a.number_input("Km del odómetro al terminar el día", min_value=0, step=1,
                                value=existente.km_fin if existente and existente.usado else None)
        if anterior is None:
            km_partida = b.number_input("Km con que empezó (primera lectura)", min_value=0, step=1,
                                        value=existente.km_inicio if existente and existente.usado
                                        else sv.km_partida_sugerido(s, v.id, dia),
                                        help="Solo la primera vez: el km del odómetro antes de este día. Se propone "
                                             "el último conocido (mantenimiento o km inicial); corríjalo si hace falta.")
        else:
            km_partida = None
            b.text_input("Lectura anterior", value=comun.fkm(anterior), disabled=True)
        ids = [None] + [x.id for x in conductores]
        conductor = c.selectbox("Conductor", ids, format_func=lambda i: "—" if i is None
                                else next(x.nombres for x in conductores if x.id == i),
                                index=ids.index(existente.conductor_id) if existente and existente.conductor_id in ids else 0)
        obs = st.text_input("Observación (destino, novedades, fallas)", value=existente.observacion if existente else "")
        guardar = st.form_submit_button("Guardar día", type="primary")
    if guardar:
        try:
            if usado:
                if km_fin is None:
                    raise sv.ErrorValidacion(["Indique el km del odómetro al terminar el día."])
                u, avisos = sv.registrar_lectura(s, v.id, dia, int(km_fin), conductor_id=conductor, observacion=obs,
                                                 km_partida=None if km_partida is None else int(km_partida))
            else:
                u, avisos = sv.registrar_uso(s, v.id, dia, usado=False, conductor_id=conductor, observacion=obs)
        except sv.ErrorValidacion as exc:
            comun.mostrar_error(exc)
        else:
            detalle = (f": {comun.fkm(u.km_fin - u.km_inicio)} usados (de {comun.fkm(u.km_inicio)} a "
                       f"{comun.fkm(u.km_fin)})" if u.usado else ": no se usó")
            st.success(f"Guardado el {comun.ffecha(dia)}{detalle}.")
            comun.mostrar_alertas(avisos + [a for a in _alertas_mantenimiento() if a not in al_abrir])
    if not conductores and comun.puede_editar():
        st.caption("Registre los conductores en **Ajustes** para elegirlos aquí.")

# ---------------------------------------------------------------- vista del mes
st.subheader("Mes")
a, b = st.columns(2)
anio = a.number_input("Año", min_value=2000, max_value=2100, value=hoy.year, step=1)
mes = b.selectbox("Mes", range(1, 13), index=hoy.month - 1, format_func=lambda m: MESES[m - 1].capitalize())
r = uso.resumen_mes(s, v.id, int(anio), int(mes))
a, b, c, d = st.columns(4)
a.metric("Km usados", comun.fkm(r.km_recorridos))
b.metric("Días usados", r.dias_usados)
c.metric("Días sin registrar", len([f for f in r.dias_sin_registro if f <= hoy]))
d.metric("Gasolina", comun.usd(r.gasolina_c))
ESTADOS = {uso.USADO: "Usado", uso.SIN_USO: "No se usó", uso.SIN_REGISTRO: "Sin registrar"}
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
st.dataframe(pd.DataFrame([{"Fecha": f.fecha, "Día": DIAS[f.fecha.weekday()], "Estado": ESTADOS[f.estado],
                            "Km anterior": comun.miles(f.km_inicio), "Km al terminar": comun.miles(f.km_fin),
                            "Km usados": comun.miles(f.recorrido) if f.estado == uso.USADO else "",
                            "Conductor": f.conductor, "Observación": f.observacion}
                           for f in r.filas if f.fecha <= hoy]),
             hide_index=True, width="stretch", height=420,
             column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY")})

desde = date(int(anio), int(mes), 1)
hasta = min(date(int(anio), int(mes), calendar.monthrange(int(anio), int(mes))[1]), hoy)
pendientes = [f for f in r.dias_sin_registro if f <= hoy]
if pendientes and desde <= hasta and comun.puede_registrar_uso():
    with st.expander("Marcar días sin uso en bloque"):
        st.caption("Solo se marcan días que aún no tienen registro; lo ya registrado no se toca.")
        fines = [f for f in uso.fines_de_semana(desde, hasta) if f in pendientes]
        if st.button(f"Marcar fines de semana sin registrar ({len(fines)})", disabled=not fines):
            n = uso.marcar_sin_uso(s, v.id, fines)
            st.success(f"{n} días marcados como «no se usó».")
            st.rerun()
        elegidos = st.multiselect("Otros días (feriados, vacaciones)", pendientes, format_func=comun.ffecha)
        if st.button("Marcar los elegidos", disabled=not elegidos):
            n = uso.marcar_sin_uso(s, v.id, elegidos)
            st.success(f"{n} días marcados como «no se usó».")
            st.rerun()

huecos = [a for a in rkm.huecos(usos) if desde - timedelta(days=31) <= a.ref["hasta"] <= hasta]
if huecos:
    st.subheader("Kilómetros sin registrar")
    comun.mostrar_alertas(huecos)
