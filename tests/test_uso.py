"""Uso diario en bloque, resumen del mes y gasolina."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from bitacora import servicios as sv
from bitacora.dominio.modelos import CargaCombustible
from bitacora.ingreso import uso
from bitacora.reglas.combustible import rendimientos

D = date


def test_fines_de_semana():
    assert uso.fines_de_semana(D(2027, 3, 1), D(2027, 3, 14)) == [D(2027, 3, 6), D(2027, 3, 7),
                                                                   D(2027, 3, 13), D(2027, 3, 14)]


def test_marcar_sin_uso_no_pisa_lo_registrado(s, vehiculo):
    sv.registrar_uso(s, vehiculo.id, D(2027, 3, 6), km_inicio=100, km_fin=150)   # sábado con uso
    n = uso.marcar_sin_uso(s, vehiculo.id, uso.fines_de_semana(D(2027, 3, 1), D(2027, 3, 14)))
    assert n == 3
    sabado = next(u for u in sv.usos_de(s, vehiculo.id) if u.fecha == D(2027, 3, 6))
    assert sabado.usado and sabado.km_fin == 150
    assert uso.marcar_sin_uso(s, vehiculo.id, []) == 0


def test_resumen_del_mes(s, vehiculo):
    c = sv.crear_conductor(s, "Conductor Uno")
    sv.registrar_uso(s, vehiculo.id, D(2027, 2, 1), km_inicio=1000, km_fin=1080, conductor_id=c.id)
    sv.registrar_uso(s, vehiculo.id, D(2027, 2, 2), km_inicio=1080, km_fin=1200)
    uso.marcar_sin_uso(s, vehiculo.id, uso.fines_de_semana(D(2027, 2, 1), D(2027, 2, 28)))
    sv.registrar_carga_combustible(s, vehiculo.id, D(2027, 2, 2), 2500, galones="10", factura="001-001-1",
                                   reposicion_caja_chica="CC-01")
    sv.registrar_carga_combustible(s, vehiculo.id, D(2027, 3, 1), 3000, galones="12")   # otro mes

    r = uso.resumen_mes(s, vehiculo.id, 2027, 2)
    assert len(r.filas) == 28 and r.filas[0].conductor == "Conductor Uno"
    assert (r.km_recorridos, r.dias_usados) == (200, 2)
    assert len(r.dias_sin_registro) == 28 - 2 - 8
    assert (r.gasolina_c, r.galones, r.km_por_galon) == (2500, Decimal(10), Decimal("20.0"))


def test_rendimiento_entre_cargas():
    cargas = [CargaCombustible(vehiculo_id=1, fecha=D(2027, 2, 1), km=1000, galones="10", valor_c=1),
              CargaCombustible(vehiculo_id=1, fecha=D(2027, 2, 10), km=1350, galones="10", valor_c=1),
              CargaCombustible(vehiculo_id=1, fecha=D(2027, 2, 20), km=None, galones="5", valor_c=1),
              CargaCombustible(vehiculo_id=1, fecha=D(2027, 2, 25), km=1700, galones="14", valor_c=1)]
    assert [(r.km_recorridos, r.km_por_galon) for r in rendimientos(cargas)] == [(350, Decimal("35.0")),
                                                                                 (350, Decimal("25.0"))]


def test_carga_anulada_no_cuenta(s, vehiculo):
    c = sv.registrar_carga_combustible(s, vehiculo.id, D(2027, 2, 2), 2500, galones="10")
    sv.anular_carga_combustible(s, c.id, "Factura duplicada")
    assert uso.resumen_mes(s, vehiculo.id, 2027, 2).gasolina_c == 0
