"""Reglas puras: fechas, kilometraje, plan de 5.000 km, garantías y vencimientos (sin base de datos)."""
from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given, strategies as st

from bitacora.dominio.modelos import (Categoria, Contrato, DocumentoVehiculo, Garantia, GarantiaFabrica,
                                      ItemMantenimiento, Mantenimiento, TipoMantenimiento, UsoDiario, Vehiculo)
from bitacora.reglas import garantias as rg
from bitacora.reglas import km as rkm
from bitacora.reglas import plan as rplan
from bitacora.reglas.comun import fkm, palabras, sumar_meses
from bitacora.reglas.vencimientos import alertas_documentos

D = date


def uso(f, a, b, usado=True):
    return UsoDiario(vehiculo_id=1, fecha=f, usado=usado, km_inicio=a, km_fin=b)


# --- comunes ------------------------------------------------------------------------------------

def test_sumar_meses_fin_de_mes_y_cambio_de_anio():
    assert sumar_meses(D(2026, 1, 31), 1) == D(2026, 2, 28)
    assert sumar_meses(D(2028, 1, 31), 1) == D(2028, 2, 29)
    assert sumar_meses(D(2026, 8, 15), 6) == D(2027, 2, 15)
    assert sumar_meses(D(2026, 12, 10), 12) == D(2027, 12, 10)


def test_formato_km_y_palabras():
    assert fkm(55000) == "55.000 km"
    assert palabras("Cambio de PASTILLAS de freno delanteras") == {"pastillas", "freno", "delanteras"}


# --- kilometraje --------------------------------------------------------------------------------

def test_uso_valido_sin_avisos():
    usos = [uso(D(2026, 3, 2), 100, 150)]
    r = rkm.validar_uso(uso(D(2026, 3, 3), 150, 210), usos)
    assert r.ok and not r.avisos


def test_dia_sin_uso_no_lleva_km_y_dia_usado_si():
    assert not rkm.validar_uso(UsoDiario(vehiculo_id=1, fecha=D(2026, 3, 1), usado=False, km_inicio=5), []).ok
    assert rkm.validar_uso(UsoDiario(vehiculo_id=1, fecha=D(2026, 3, 1), usado=False), []).ok
    assert not rkm.validar_uso(UsoDiario(vehiculo_id=1, fecha=D(2026, 3, 1), usado=True, km_inicio=5), []).ok


def test_fin_menor_que_inicio_es_error():
    r = rkm.validar_uso(uso(D(2026, 3, 3), 200, 150), [])
    assert not r.ok and "menor" in r.errores[0]


def test_odometro_no_retrocede_respecto_al_dia_anterior_ni_al_siguiente():
    usos = [uso(D(2026, 3, 2), 100, 150), uso(D(2026, 3, 5), 300, 320)]
    assert not rkm.validar_uso(uso(D(2026, 3, 3), 140, 200), usos).ok        # antes del fin del 02/03
    assert not rkm.validar_uso(uso(D(2026, 3, 4), 150, 310), usos).ok        # pasa del inicio del 05/03
    r = rkm.validar_uso(uso(D(2026, 3, 4), 150, 300), usos)                  # cuadra con ambos
    assert r.ok and not r.avisos


def test_hueco_es_aviso_no_error():
    r = rkm.validar_uso(uso(D(2026, 3, 3), 180, 200), [uso(D(2026, 3, 2), 100, 150)])
    assert r.ok
    assert [a.tipo for a in r.avisos] == ["km_sin_registrar"]
    assert "30 km" in r.avisos[0].mensaje


def test_correccion_del_mismo_dia_no_choca_consigo_mismo():
    usos = [uso(D(2026, 3, 2), 100, 150)]
    assert rkm.validar_uso(uso(D(2026, 3, 2), 100, 160), usos).ok


def test_dias_sin_uso_no_cortan_la_continuidad():
    usos = [uso(D(2026, 3, 6), 100, 150), uso(D(2026, 3, 7), None, None, usado=False)]
    r = rkm.validar_uso(uso(D(2026, 3, 9), 150, 170), usos)
    assert r.ok and not r.avisos


def test_dia_con_demasiados_km_avisa():
    r = rkm.validar_uso(uso(D(2026, 3, 2), 0, 2000), [])
    assert r.ok and r.avisos[0].tipo == "km_dia_alto"


@given(st.lists(st.tuples(st.integers(0, 400), st.integers(0, 3)), min_size=1, max_size=40))
def test_serie_continua_nunca_da_error_ni_hueco(tramos):
    usos, km, dia = [], 1000, D(2026, 1, 1)
    for recorrido, salto_dias in tramos:
        nuevo = uso(dia, km, km + recorrido)
        r = rkm.validar_uso(nuevo, usos)
        assert r.ok and not [a for a in r.avisos if a.tipo == "km_sin_registrar"]
        usos.append(nuevo)
        km += recorrido
        dia += timedelta(days=salto_dias + 1)
    assert rkm.huecos(usos) == []


@given(st.integers(1, 5000))
def test_cualquier_retroceso_es_error(retroceso):
    usos = [uso(D(2026, 3, 2), 10000, 10100)]
    assert not rkm.validar_uso(uso(D(2026, 3, 3), 10100 - retroceso, 10200), usos).ok


def test_huecos_de_toda_la_serie_y_km_actual():
    usos = [uso(D(2026, 3, 2), 100, 150), uso(D(2026, 3, 3), 150, 160), uso(D(2026, 3, 4), 200, 220)]
    assert [a.ref["km"] for a in rkm.huecos(usos)] == [40]
    v = Vehiculo(placa="X", km_inicial=10)
    m = Mantenimiento(vehiculo_id=1, fecha_ejecucion=D(2026, 3, 5), km_ingreso=230)
    assert rkm.km_actual(v, usos, [m]) == 230
    m.anulado = True
    assert rkm.km_actual(v, usos, [m]) == 220


def test_km_de_ingreso_al_taller_cuadra_con_el_uso():
    usos = [uso(D(2026, 3, 2), 49800, 49950), uso(D(2026, 3, 4), 49960, 50010)]
    bien = Mantenimiento(vehiculo_id=1, fecha_ejecucion=D(2026, 3, 3), km_ingreso=49955)
    mal = Mantenimiento(vehiculo_id=1, fecha_ejecucion=D(2026, 3, 3), km_ingreso=45000)
    mismo_dia = Mantenimiento(vehiculo_id=1, fecha_ejecucion=D(2026, 3, 4), km_ingreso=49990)
    assert rkm.validar_km_mantenimiento(bien, usos) == []
    assert rkm.validar_km_mantenimiento(mismo_dia, usos) == []
    assert rkm.validar_km_mantenimiento(mal, usos)[0].tipo == "km_mantenimiento_no_cuadra"


# --- plan de mantenimiento ----------------------------------------------------------------------

def prev(km, fecha=D(2026, 1, 1), **kw):
    return Mantenimiento(vehiculo_id=1, tipo=TipoMantenimiento.preventivo, km_programado=km,
                         km_ingreso=km + 100, fecha_ejecucion=fecha, **kw)


def test_plan_cada_5000_desde_el_ultimo_preventivo():
    v = Vehiculo(placa="X")
    ep = rplan.estado_plan(v, [prev(45000), prev(50000, D(2026, 6, 1))], 52000)
    assert (ep.km_proximo, ep.estado, ep.faltan_km) == (55000, rplan.AL_DIA, 3000)
    assert rplan.estado_plan(v, [prev(50000)], 54000).estado == rplan.PROXIMO
    assert rplan.estado_plan(v, [prev(50000)], 55001).estado == rplan.VENCIDO


def test_plan_ignora_correctivos_y_anulados_y_parte_del_km_inicial():
    v = Vehiculo(placa="X", km_inicial=10)
    correctivo = Mantenimiento(vehiculo_id=1, tipo=TipoMantenimiento.correctivo, km_ingreso=9000,
                               fecha_ejecucion=D(2026, 1, 1))
    anulado = prev(10000, anulado=True)
    assert rplan.estado_plan(v, [correctivo, anulado], 3000).km_proximo == 5000
    assert rplan.alertas_plan(rplan.estado_plan(v, [], 5200))[0].tipo == "mantenimiento_vencido"


def test_contrato_que_cubre_el_proximo_preventivo():
    c = Contrato(codigo="OC-1", km_desde=55000, km_hasta=80000)
    assert rplan.alertas_contrato(60000, [c]) == []
    alerta = rplan.alertas_contrato(85000, [c])[0]
    assert alerta.tipo == "sin_contrato" and "80.000 km" in alerta.mensaje
    assert rplan.alertas_rango_contrato(prev(50000), c)[0].tipo == "fuera_de_rango_contrato"


# --- garantías ----------------------------------------------------------------------------------

def test_garantia_vigente_hasta_el_ultimo_dia_inclusive():
    g = Garantia(mantenimiento_id=1, cubre=["mano_obra"], meses=6, desde=D(2026, 8, 15))
    assert rg.hasta(g) == D(2027, 2, 15)
    assert rg.estado(g, D(2026, 9, 1)) == rg.VIGENTE
    assert rg.estado(g, D(2027, 1, 20)) == rg.POR_VENCER
    assert rg.estado(g, D(2027, 2, 15)) == rg.POR_VENCER
    assert rg.estado(g, D(2027, 2, 16)) == rg.VENCIDA
    assert rg.estado(Garantia(mantenimiento_id=1, cubre=["repuesto"], meses=12), D(2026, 9, 1)) == rg.PENDIENTE


def test_garantias_del_contrato_solo_para_categorias_presentes():
    c = Contrato(codigo="OC", garantias=[{"cubre": ["repuesto", "lubricante"], "meses": 12},
                                         {"cubre": ["mano_obra"], "meses": 6}])
    solo_chequeo = [ItemMantenimiento(mantenimiento_id=1, descripcion="Chequeo", categoria=Categoria.mano_obra)]
    gs = rg.garantias_desde_contrato(c, solo_chequeo, D(2026, 8, 15))
    assert [(g.cubre, g.meses) for g in gs] == [(["mano_obra"], 6)]
    con_aceite = solo_chequeo + [ItemMantenimiento(mantenimiento_id=1, descripcion="Aceite",
                                                   categoria=Categoria.lubricante)]
    gs = rg.garantias_desde_contrato(c, con_aceite, D(2026, 8, 15))
    assert sorted((tuple(g.cubre), g.meses) for g in gs) == [(("lubricante",), 12), (("mano_obra",), 6)]


def test_fabrica_vence_por_fecha_o_km_lo_primero():
    gf = GarantiaFabrica(vehiculo_id=1, desde=D(2025, 1, 15), meses=36, km_hasta=100000)
    assert rg.estado_fabrica(gf, D(2026, 12, 1), 50000).estado == rg.VIGENTE
    assert rg.estado_fabrica(gf, D(2026, 12, 1), 99500).estado == rg.POR_VENCER
    assert rg.estado_fabrica(gf, D(2026, 12, 1), 100001).estado == rg.VENCIDA
    assert rg.estado_fabrica(gf, D(2028, 1, 16), 60000).estado == rg.VENCIDA


def test_fabrica_alerta_taller_no_autorizado_y_atraso():
    v = Vehiculo(placa="X", tolerancia_atraso_km=1000)
    gf = GarantiaFabrica(vehiculo_id=1, desde=D(2025, 1, 15), meses=36)
    m = Mantenimiento(vehiculo_id=1, tipo=TipoMantenimiento.preventivo, km_programado=50000, km_ingreso=51500,
                      fecha_ejecucion=D(2026, 6, 1), taller_autorizado=False)
    tipos = {a.tipo for a in rg.alertas_mantenimiento_fabrica(m, v, [gf])}
    assert tipos == {"fabrica_taller_no_autorizado", "fabrica_atraso"}
    vencida = GarantiaFabrica(vehiculo_id=1, desde=D(2020, 1, 1), meses=12)
    assert rg.alertas_mantenimiento_fabrica(m, v, [vencida]) == []


# --- documentos ---------------------------------------------------------------------------------

def test_documentos_por_vencer_vencidos_y_renovados():
    hoy = D(2026, 12, 15)
    docs = [DocumentoVehiculo(id=1, vehiculo_id=1, tipo="soat", vencimiento=D(2026, 12, 31)),
            DocumentoVehiculo(id=2, vehiculo_id=1, tipo="matricula", vencimiento=D(2026, 11, 30)),
            DocumentoVehiculo(id=3, vehiculo_id=1, tipo="revision_tecnica", vencimiento=D(2026, 6, 1)),
            DocumentoVehiculo(id=4, vehiculo_id=1, tipo="revision_tecnica", vencimiento=D(2027, 6, 1))]
    tipos = sorted((a.tipo, a.ref["documento_id"]) for a in alertas_documentos(docs, hoy))
    assert tipos == [("documento_por_vencer", 1), ("documento_vencido", 2)]


def test_mantenimiento_proximo_indica_tramitar_turno_con_el_taller_del_contrato():
    from bitacora.dominio.modelos import Contrato
    v = Vehiculo(placa="XXX-0000", km_inicial=50100, intervalo_km=5000, aviso_km=1000)
    oc = Contrato(codigo="IC-PRUEBA-901-2026", proveedor="TALLER DE PRUEBA", km_desde=40000, km_hasta=70000)
    ep = rplan.estado_plan(v, [], 54300)
    assert (ep.km_proximo, ep.estado) == (55000, rplan.PROXIMO)
    msj = rplan.alertas_plan(ep, [oc])[0].mensaje
    assert "Cerca del mantenimiento de 55.000 km" in msj and "faltan 700 km" in msj
    assert "Tramite el turno en el taller con TALLER DE PRUEBA (OC IC-PRUEBA-901-2026)" in msj
    assert rplan.alertas_plan(rplan.estado_plan(v, [], 53900), [oc]) == []
