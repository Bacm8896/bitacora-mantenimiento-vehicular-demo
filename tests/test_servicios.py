"""Servicios con base en memoria: registro, garantías desde el acta, reclamos, correcciones y estado."""
from __future__ import annotations

from datetime import date

import pytest
from sqlmodel import select

from bitacora import cli
from bitacora import servicios as sv
from bitacora.dominio.modelos import Categoria, Evento, Garantia, Origen, TipoMantenimiento
from bitacora.reglas import garantias as rg
from tests.conftest import ADMIN, preventivo

D = date


def test_vehiculo_con_placa_unica_en_mayusculas(s, vehiculo):
    assert vehiculo.placa == "TST-0001"
    with pytest.raises(sv.ErrorValidacion):
        sv.crear_vehiculo(s, "TST-0001")


def test_contrato_con_garantia_mal_definida_se_rechaza(s):
    with pytest.raises(sv.ErrorValidacion):
        sv.registrar_contrato(s, "OC-X", garantias=[{"cubre": ["llantas"], "meses": 6}])
    with pytest.raises(sv.ErrorValidacion):
        sv.registrar_contrato(s, "OC-Y", garantias=[{"cubre": ["repuesto"], "meses": 0}])


def test_uso_diario_se_corrige_y_deja_evento(s, vehiculo):
    sv.registrar_uso(s, vehiculo.id, D(2026, 3, 2), km_inicio=100, km_fin=150)
    u, _ = sv.registrar_uso(s, vehiculo.id, D(2026, 3, 2), km_inicio=100, km_fin=160)
    assert len(sv.usos_de(s, vehiculo.id)) == 1 and u.km_fin == 160
    acciones = [e.accion for e in s.exec(select(Evento).where(Evento.entidad == "uso_diario"))]
    assert acciones == ["crear", "corregir"]
    with pytest.raises(sv.ErrorValidacion):
        sv.registrar_uso(s, vehiculo.id, D(2026, 3, 3), km_inicio=120, km_fin=200)
    _, avisos = sv.registrar_uso(s, vehiculo.id, D(2026, 3, 4), km_inicio=190, km_fin=200)
    assert avisos[0].tipo == "km_sin_registrar"


def test_mantenimiento_con_contrato_crea_garantias_desde_la_ejecucion(s, vehiculo, contrato):
    r = sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id))
    m = r.mantenimiento
    assert m.total_c == 1518 + 1200 + 4500
    gs = {tuple(g.cubre): (g.meses, rg.hasta(g)) for g in m.garantias}
    assert gs == {("repuesto", "lubricante"): (12, D(2028, 2, 10)), ("mano_obra",): (6, D(2027, 8, 10))}


def test_garantias_explicitas_reemplazan_las_del_contrato(s, vehiculo, contrato):
    """Para actas antiguas con otros términos: se indican las garantías a mano."""
    d = preventivo(vehiculo.id, 45000, D(2026, 1, 10), D(2026, 1, 12), contrato.id,
                   garantias=[sv.GarantiaIn(cubre=[Categoria.repuesto], meses=3)])
    m = sv.registrar_mantenimiento(s, d).mantenimiento
    assert [(g.cubre, g.meses) for g in m.garantias] == [(["repuesto"], 3)]


def test_sin_acta_la_garantia_corre_desde_la_ejecucion_y_se_ajusta_al_corregirla(s, vehiculo, contrato):
    """Decisión del 15/12/2026: la garantía corre desde la ejecución (como el acta firmada), haya acta o no."""
    m = sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), None, contrato.id)).mantenimiento
    assert {rg.estado(g, D(2027, 3, 1)) for g in m.garantias} == {rg.VIGENTE}
    sv.corregir_mantenimiento(s, m.id, {"fecha_ejecucion": D(2027, 2, 9)}, motivo="Fecha de ingreso según la factura")
    assert {rg.hasta(g) for g in m.garantias} == {D(2028, 2, 9), D(2027, 8, 9)}


def test_fechas_y_duplicados_se_validan(s, vehiculo, contrato):
    with pytest.raises(sv.ErrorValidacion, match="acta"):
        sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 1)))
    d = preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id,
                   origen=Origen.gestor, clave_origen="gestor:12")
    sv.registrar_mantenimiento(s, d)
    with pytest.raises(sv.ErrorValidacion, match="reimpórtelo"):
        sv.registrar_mantenimiento(s, d)


def test_importado_del_gestor_no_se_corrige_a_mano(s, vehiculo, contrato):
    d = preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id,
                   origen=Origen.gestor, clave_origen="gestor:12")
    m = sv.registrar_mantenimiento(s, d).mantenimiento
    with pytest.raises(sv.ErrorValidacion, match="Gestor"):
        sv.corregir_mantenimiento(s, m.id, {"taller": "Otro"}, motivo="x")
    # pero sí se puede anular con motivo
    assert sv.anular_mantenimiento(s, m.id, "Registrado en el vehículo equivocado").anulado


def test_correctivo_dentro_de_garantia_marca_posible_reclamo(s, vehiculo, contrato):
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id))
    correctivo = sv.MantenimientoIn(
        vehiculo_id=vehiculo.id, contrato_id=contrato.id, tipo=TipoMantenimiento.correctivo,
        nombre="Correctivo fuga", km_ingreso=56500, fecha_ejecucion=D(2027, 5, 3),
        items=[sv.ItemIn(descripcion="Reemplazo filtro de aceite con fuga", categoria=Categoria.repuesto,
                         valor_c=1300)])
    r = sv.registrar_mantenimiento(s, correctivo)
    assert len(r.reclamos) == 1
    rec = r.reclamos[0]
    assert rec.categorias == ["repuesto"] and "filtro" in rec.coincidencias
    alerta = next(a for a in r.avisos if a.tipo == "posible_reclamo_garantia")
    assert alerta.nivel == "critico" and "ACTA-55000" in alerta.mensaje


def test_correctivo_fuera_de_garantia_no_marca_reclamo(s, vehiculo, contrato):
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id))
    correctivo = sv.MantenimientoIn(
        vehiculo_id=vehiculo.id, tipo=TipoMantenimiento.correctivo, km_ingreso=60000,
        fecha_ejecucion=D(2027, 9, 1),   # la mano de obra venció el 12/08/2027
        items=[sv.ItemIn(descripcion="Ajuste de frenos", categoria=Categoria.mano_obra)])
    assert sv.registrar_mantenimiento(s, correctivo).reclamos == []


def test_estado_del_vehiculo_reune_todo(s, vehiculo, contrato):
    sv.registrar_garantia_fabrica(s, vehiculo.id, D(2025, 1, 15), meses=36, km_hasta=100000)
    sv.registrar_documento(s, vehiculo.id, "soat", vencimiento=D(2027, 3, 20))
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 75000, D(2027, 1, 10), D(2027, 1, 12), contrato.id))
    sv.registrar_uso(s, vehiculo.id, D(2027, 3, 1), km_inicio=75120, km_fin=79100)
    sv.registrar_uso(s, vehiculo.id, D(2027, 3, 2), km_inicio=79150, km_fin=79300)

    e = sv.estado_vehiculo(s, vehiculo.id, D(2027, 3, 3))
    assert e.km_actual == 79300
    assert (e.plan.km_proximo, e.plan.estado) == (80000, "proximo")
    assert len(e.garantias_vigentes) == 2
    tipos = [a.tipo for a in e.alertas]
    assert {"mantenimiento_proximo", "km_sin_registrar", "documento_por_vencer"} <= set(tipos)
    assert "sin_contrato" not in tipos          # 80.000 entra en el contrato
    sv.registrar_uso(s, vehiculo.id, D(2027, 3, 4), km_inicio=79300, km_fin=80400)
    tipos = [a.tipo for a in sv.estado_vehiculo(s, vehiculo.id, D(2027, 3, 5)).alertas]
    assert "mantenimiento_vencido" in tipos
    assert tipos.index("mantenimiento_vencido") < tipos.index("documento_por_vencer")   # críticos primero


def test_tras_80000_avisa_que_falta_contrato(s, vehiculo, contrato):
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 80000, D(2027, 6, 1), D(2027, 6, 3), contrato.id))
    e = sv.estado_vehiculo(s, vehiculo.id, D(2027, 6, 10))
    assert e.plan.km_proximo == 85000
    assert any(a.tipo == "sin_contrato" and "80.000 km" in a.mensaje for a in e.alertas)


def test_anulado_no_cuenta_para_el_plan_ni_garantias(s, vehiculo, contrato):
    m = sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id)).mantenimiento
    sv.anular_mantenimiento(s, m.id, "Duplicado")
    e = sv.estado_vehiculo(s, vehiculo.id, D(2027, 3, 1))
    assert e.plan.ultimo is None and e.garantias == []
    with pytest.raises(sv.ErrorValidacion):
        sv.anular_mantenimiento(s, m.id, "  ")


def test_garantias_se_guardan_en_la_base(s, vehiculo, contrato):
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id))
    assert len(list(s.exec(select(Garantia)))) == 2


def test_consola_estado(destino_db, capsys):
    from bitacora.datos.db import crear_motor, sesion
    ruta = destino_db
    s = sesion(crear_motor(ruta), ADMIN)
    v = sv.crear_vehiculo(s, "TST-0002", km_inicial=10)
    sv.registrar_uso(s, v.id, D(2026, 12, 1), km_inicio=10, km_fin=4500)
    s.close()
    assert cli.main(["estado", "--db", str(ruta), "--fecha", "2026-12-02"]) == 0
    salida = capsys.readouterr().out
    assert "TST-0002" in salida and "Próximo preventivo: 5.000 km (proximo" in salida
    assert cli.main(["estado", "--db", str(ruta), "--placa", "NO-EXISTE"]) == 1



def test_lectura_del_odometro_calcula_los_km_usados_y_encadena(s, vehiculo):
    """Se anota solo el km al terminar el día; los km usados salen de la lectura anterior."""
    with pytest.raises(sv.ErrorValidacion, match="primera lectura"):
        sv.registrar_lectura(s, vehiculo.id, D(2027, 3, 1), 50700)          # km inicial 10: falta la partida
    u, _ = sv.registrar_lectura(s, vehiculo.id, D(2027, 3, 1), 50700, km_partida=50300)
    assert (u.km_inicio, u.km_fin) == (50300, 50700)                         # 400 km usados
    u, _ = sv.registrar_lectura(s, vehiculo.id, D(2027, 3, 3), 50850)        # el 2 no se registró
    assert (u.km_inicio, u.km_fin) == (50700, 50850)
    # se registra después el día intermedio: el día siguiente toma esa lectura como partida
    sv.registrar_lectura(s, vehiculo.id, D(2027, 3, 2), 50790)
    por_dia = {x.fecha.day: (x.km_inicio, x.km_fin) for x in sv.usos_de(s, vehiculo.id)}
    assert por_dia == {1: (50300, 50700), 2: (50700, 50790), 3: (50790, 50850)}
    with pytest.raises(sv.ErrorValidacion, match="no retrocede"):
        sv.registrar_lectura(s, vehiculo.id, D(2027, 3, 4), 50800)
    with pytest.raises(sv.ErrorValidacion, match="no retrocede"):
        sv.registrar_lectura(s, vehiculo.id, D(2027, 3, 2), 50900)           # pasaría la lectura del 3
    assert {x.fecha.day: x.km_inicio for x in sv.usos_de(s, vehiculo.id)}[3] == 50790   # nada cambió


def test_primera_lectura_propone_el_ultimo_mantenimiento(s, vehiculo, contrato):
    from tests.conftest import preventivo
    d = preventivo(vehiculo.id, 50000, D(2026, 12, 1), D(2026, 12, 1), contrato.id)
    d.km_ingreso = 50210
    sv.registrar_mantenimiento(s, d)
    assert sv.lectura_anterior(s, vehiculo.id, D(2026, 12, 16)) is None
    assert sv.km_partida_sugerido(s, vehiculo.id, D(2026, 12, 16)) == 50210
    u, _ = sv.registrar_lectura(s, vehiculo.id, D(2026, 12, 16), 50367, km_partida=50210)
    assert (u.km_inicio, u.km_fin) == (50210, 50367)


def test_corregir_total_y_numero_de_informe(s, vehiculo, contrato):
    """El acta dice $633,44 y las facturas suman $633,45 (IVA redondeado por factura): se corrige el total;
    un número de informe mal leído también se corrige, con constancia."""
    m = sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 50000, D(2026, 12, 1), D(2026, 12, 1), contrato.id)).mantenimiento
    sv.corregir_mantenimiento(s, m.id, {"total_c": 63345}, motivo="Total según las facturas")
    sv.corregir_numero_respaldo(s, m.id, "informe", "INF-PRUEBA-2026-0905", motivo="Número cortado")
    sv.corregir_numero_respaldo(s, m.id, "acta", "REG-PRUEBA-2026-0906", motivo="Número del acta")
    assert m.total_c == 63345
    assert {r.tipo: r.numero for r in m.respaldos if r.tipo in ("acta", "informe")} == {
        "acta": "REG-PRUEBA-2026-0906", "informe": "INF-PRUEBA-2026-0905"}
    assert m.clave_origen in (None, "acta:REG-PRUEBA-2026-0906")
    with pytest.raises(sv.ErrorValidacion, match="motivo"):
        sv.corregir_numero_respaldo(s, m.id, "informe", "X", motivo=" ")


def test_conductor_se_corrige_y_solo_se_elimina_si_no_se_uso(s, vehiculo):
    c = sv.crear_conductor(s, "Conductor Uno")
    sv.actualizar_conductor(s, c.id, "Conductor Uno Corregido", activo=False)
    assert (c.nombres, c.activo) == ("Conductor Uno Corregido", False)
    with pytest.raises(sv.ErrorValidacion):
        sv.actualizar_conductor(s, c.id, "  ")
    usado = sv.crear_conductor(s, "Conductor Dos")
    sv.registrar_lectura(s, vehiculo.id, date(2026, 3, 2), 1200, conductor_id=usado.id, km_partida=1000)
    with pytest.raises(sv.ErrorValidacion, match="no se puede eliminar"):
        sv.eliminar_conductor(s, usado.id)
    sv.eliminar_conductor(s, c.id)
    assert [x.nombres for x in sv.conductores(s, solo_activos=False)] == ["Conductor Dos"]


def test_numero_de_acta_repetido_avisa_y_no_guarda_nada_a_medias(s, vehiculo, contrato):
    """Número que ya tiene otro mantenimiento: aviso claro (no error técnico) y la corrección entera se deshace."""
    m1 = sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 45000, D(2026, 9, 1), D(2026, 9, 2), contrato.id,
                                                  origen=Origen.acta, clave_origen="acta:ACTA-45000")).mantenimiento
    m2 = sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 50000, D(2026, 12, 1), D(2026, 12, 2), contrato.id,
                                                  origen=Origen.acta, clave_origen="acta:ACTA-50000")).mantenimiento
    total = m2.total_c
    with pytest.raises(sv.ErrorValidacion, match="ACTA-45000 ya está en otro mantenimiento"):
        sv.corregir_mantenimiento(s, m2.id, {"total_c": 99999}, motivo="Prueba", guardar=False)
        sv.corregir_numero_respaldo(s, m2.id, "acta", "ACTA-45000", motivo="Prueba", guardar=False)
    s.rollback()                         # como hace la pantalla: todo o nada
    s.refresh(m2)
    assert m2.total_c == total and m2.clave_origen == "acta:ACTA-50000"
    assert next(r for r in m2.respaldos if r.tipo == "acta").numero == "ACTA-50000"
    sv.anular_mantenimiento(s, m1.id, "Duplicado")
    with pytest.raises(sv.ErrorValidacion, match="anulado"):   # la clave única cuenta aunque esté anulado
        sv.corregir_numero_respaldo(s, m2.id, "acta", "ACTA-45000", motivo="Prueba")
