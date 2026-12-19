"""Importación del archivo del Gestor de Pagos. `datos/gestor_ficticio.json` lo generó el exportador real
del gestor con su contrato ficticio: si el formato cambia en un lado, esta prueba lo detecta."""
from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest
from sqlmodel import select

from bitacora import servicios as sv
from bitacora.dominio.modelos import Contrato, Evento, Mantenimiento
from bitacora.ingreso import gestor as ig
from bitacora.reglas import garantias as rg

D = date
ARCHIVO = Path(__file__).parent / "datos" / "gestor_ficticio.json"


@pytest.fixture
def crudo() -> dict:
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


def _bytes(d: dict) -> bytes:
    return json.dumps(d).encode("utf-8")


@pytest.fixture
def auto(s):
    return sv.crear_vehiculo(s, "XXX-0000", km_inicial=10)


def test_leer_valida_el_formato(crudo):
    assert len(ig.leer(ARCHIVO).mantenimientos) == 1
    with pytest.raises(ig.ErrorArchivo, match="JSON"):
        ig.leer(b"no es json")
    with pytest.raises(ig.ErrorArchivo, match="bitacora-mantenimiento/1"):
        ig.leer(_bytes({**crudo, "formato": "otro"}))
    malo = copy.deepcopy(crudo)
    del malo["mantenimientos"][0]["mantenimiento"]["fecha_ejecucion"]
    with pytest.raises(ig.ErrorArchivo, match="inválidos"):
        ig.leer(_bytes(malo))


def test_sin_vehiculo_registrado_es_error_y_no_guarda(s):
    archivo = ig.leer(ARCHIVO)
    assert [f.accion for f in ig.previsualizar(s, archivo)] == [ig.ERROR]
    r = ig.importar(s, archivo)
    assert r.nuevos == 0 and "XXX-0000" in r.errores[0]
    assert s.exec(select(Mantenimiento)).first() is None


def test_importa_contrato_mantenimiento_y_garantias(s, auto):
    archivo = ig.leer(ARCHIVO)
    assert [f.accion for f in ig.previsualizar(s, archivo)] == [ig.NUEVO]
    r = ig.importar(s, archivo)
    assert (r.nuevos, r.errores) == (1, [])

    c = s.exec(select(Contrato)).one()
    assert (c.codigo, c.km_desde, c.km_hasta) == ("PRUEBA-001-2026", 45000, 55000)
    assert c.garantias == [{"cubre": ["repuesto"], "meses": 12, "tipo": "Técnica"}]

    m = s.exec(select(Mantenimiento)).one()
    assert (m.nombre, m.km_programado, m.km_ingreso, m.total_c) == ("Mantenimiento 45.000 km", 45000, 47900, 13570)
    assert m.contrato_id == c.id and m.clave_origen == "gestor:PRUEBA-001-2026:1" and m.origen.value == "gestor"
    assert m.fecha_acta == D(2026, 12, 1) and m.estado_pago == "facturado"
    assert {i.categoria.value for i in m.items} == {"mano_obra", "repuesto", "lubricante"}
    assert sorted(x.tipo for x in m.respaldos) == ["acta", "factura", "factura", "factura", "informe"]
    # la garantía corre desde la fecha que escribe el acta (en el contrato ficticio, la de ejecución)
    [g] = m.garantias
    assert (g.cubre, g.desde, rg.hasta(g)) == (["repuesto"], D(2026, 11, 20), D(2027, 11, 20))


def test_reimportar_sin_cambios_y_con_cambios(s, auto, crudo):
    ig.importar(s, ig.leer(ARCHIVO))
    assert [f.accion for f in ig.previsualizar(s, ig.leer(ARCHIVO))] == [ig.SIN_CAMBIOS]
    assert ig.importar(s, ig.leer(ARCHIVO)).sin_cambios == 1

    pagado = copy.deepcopy(crudo)
    p = pagado["mantenimientos"][0]
    p["estado_pago"] = "pagado"
    p["respaldos"].update(cur="1234", fecha_pago="2026-12-20")
    [fila] = ig.previsualizar(s, ig.leer(_bytes(pagado)))
    assert fila.accion == ig.ACTUALIZAR and fila.cambios == ["estado_pago", "respaldos"]
    assert ig.importar(s, ig.leer(_bytes(pagado))).actualizados == 1

    m = s.exec(select(Mantenimiento)).one()
    assert m.estado_pago == "pagado" and any(x.tipo == "cur" and x.numero == "1234" for x in m.respaldos)
    assert len(list(s.exec(select(Mantenimiento)))) == 1
    ev = s.exec(select(Evento).where(Evento.accion == "reimportar")).one()
    assert ev.detalle["antes"] == {"estado_pago": "facturado"}


def test_anulado_no_se_reimporta(s, auto):
    ig.importar(s, ig.leer(ARCHIVO))
    m = s.exec(select(Mantenimiento)).one()
    sv.anular_mantenimiento(s, m.id, "Prueba")
    r = ig.importar(s, ig.leer(ARCHIVO))
    assert r.actualizados == 0 and "anulado" in r.errores[0]


def test_item_correctivo_dentro_de_un_preventivo_busca_garantia(s, auto, crudo):
    ig.importar(s, ig.leer(ARCHIVO))
    siguiente = copy.deepcopy(crudo)
    p = siguiente["mantenimientos"][0]
    p["origen"]["pago_id"] = 2
    p["mantenimiento"].update(nombre="Mantenimiento 50.000 km", km_programado=50000, km_ingreso=50100,
                              fecha_ejecucion="2027-03-01")
    p["mantenimiento"]["items"].append({"descripcion": "FILTRO A CAMBIO POR FUGA", "categoria": "repuesto",
                                        "correctivo": True, "partida": "530813", "valor_c": 1500})
    p["respaldos"]["fecha_acta"] = "2027-03-05"
    r = ig.importar(s, ig.leer(_bytes(siguiente)))
    alerta = next(a for a in r.avisos if a.tipo == "posible_reclamo_garantia")
    assert "Mantenimiento 45.000 km" in alerta.mensaje and "filtro" in alerta.mensaje
