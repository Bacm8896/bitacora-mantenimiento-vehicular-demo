"""Orden de compra: lectura del PDF/Word, corrección y eliminación. Textos ficticios con la forma de las OC reales
(2025: código entre paréntesis, garantía en años, sin rango de km; 2026: rango de km en el objeto)."""
from __future__ import annotations

from datetime import date

import pytest
from sqlmodel import select

from bitacora import servicios as sv
from bitacora.dominio.modelos import Contrato
from bitacora.ingreso.contratos import combinar, leer_contrato
from tests.conftest import preventivo

D = date

OC_2025 = """ÍNFIMA CUANTÍA
No. DE ORDEN DE COMPRA (IC-PRUEBA-901-2025)
FECHA: 17 de marzo del 2025
PROVEEDOR: TALLER DEMO CIA
LTDA.
PROFORMA Nro.: DEMO-2-2025
RUC: 1799999999001 FECHA: 14 de marzo del 2025
PLAZO DE
EJECUCIÓN:
El plazo regirá a partir del día siguiente de la suscripción de la orden de compra hasta
el 31 de diciembre del 2025, o hasta el que se agote el presupuesto asignado.
GARANTÍAS Garantía Técnica ... por un
período de un (1) año en repuestos contra defectos de fabricación y de seis (6)
meses en mano de obra."""

OC_2026 = """No. DE ORDEN DE COMPRA IC-PRUEBA-902-2026
OBJETO DE «CONTRATACIÓN DEL SERVICIO DE MANTENIMIENTO PREVENTIVO Y
CONTRATACIÓN: CORRECTIVO PARA EL VEHÍCULO INSTITUCIONAL,
CORRESPONDIENTE AL PERIODO DE LOS 40.000 HASTA LOS 70.000
KILÓMETROS»
PROVEEDOR: TALLER DEMO CÍA. LTDA. PROFORMA Nro.: DEMO-2026
El plazo regirá desde el día siguiente a la suscripción de la orden de compra hasta el
31 de diciembre de 2027 como máximo.
Garantía técnica mínima: doce (12) meses para repuestos y seis (6) meses para mano de obra, contados desde
la recepción documentada de cada intervención."""


def test_oc_2025_codigo_entre_parentesis_y_garantia_en_anios():
    c = leer_contrato(OC_2025)
    assert (c.codigo, c.proveedor, c.fecha_fin) == ("IC-PRUEBA-901-2025", "TALLER DEMO CIA LTDA", D(2025, 12, 31))
    assert c.meses == {"repuesto": 12, "mano_obra": 6} and c.km_desde is None
    assert "rango de km" in c.faltantes and "garantía de lubricantes" in c.faltantes


def test_oc_2026_rango_de_km_del_objeto():
    c = leer_contrato(OC_2026)
    assert (c.codigo, c.km_desde, c.km_hasta, c.fecha_fin) == ("IC-PRUEBA-902-2026", 40000, 70000, D(2027, 12, 31))
    assert c.proveedor == "TALLER DEMO CIA. LTDA" and c.meses == {"repuesto": 12, "mano_obra": 6}


def test_corregir_y_eliminar_contrato(s, vehiculo):
    c = sv.registrar_contrato(s, "IC-PRUEBA-901-2025")              # creado solo con el código, por error
    with pytest.raises(sv.ErrorValidacion, match="código"):
        sv.registrar_contrato(s, "  ")
    sv.actualizar_contrato(s, c.id, "IC-PRUEBA-901-2025", proveedor="TALLER DEMO", fecha_fin=D(2025, 12, 31),
                           km_desde=0, km_hasta=40000,
                           garantias=[{"cubre": ["repuesto", "lubricante"], "meses": 12, "tipo": "Técnica"}])
    assert (c.proveedor, c.km_hasta, c.fecha_fin) == ("TALLER DEMO", 40000, D(2025, 12, 31))
    otro = sv.registrar_contrato(s, "IC-PRUEBA-902-2026")
    with pytest.raises(sv.ErrorValidacion, match="Ya existe"):
        sv.actualizar_contrato(s, otro.id, "IC-PRUEBA-901-2025")
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 10000, D(2025, 5, 28), D(2025, 6, 10), c.id))
    with pytest.raises(sv.ErrorValidacion, match="no se puede eliminar"):
        sv.eliminar_contrato(s, c.id)
    sv.eliminar_contrato(s, otro.id)
    assert [x.codigo for x in s.exec(select(Contrato))] == ["IC-PRUEBA-901-2025"]


TDR = """TDR | ÍNFIMA CUANTÍA | 2026
TÉRMINOS DE REFERENCIA
«CONTRATACIÓN DEL SERVICIO DE MANTENIMIENTO PREVENTIVO Y CORRECTIVO PARA EL VEHÍCULO INSTITUCIONAL,
CORRESPONDIENTE AL PERIODO DE LOS 40.000 HASTA LOS 70.000 KILÓMETROS»
Código / versión / fecha TDR-PRUEBA-2026-0005 / 11 de agosto de 2026
g. Los trabajos de mantenimiento preventivo y correctivo cuentan con garantía de repuestos y lubricantes 1 año
de garantía y 6 meses en mano de obra por trabajo realizado."""


def test_tdr_completa_lo_que_falta_en_la_orden_de_compra():
    tdr = leer_contrato(TDR)
    assert tdr.es_tdr and tdr.codigo == "" and tdr.proveedor == ""          # el código del TDR no es el de la OC
    assert (tdr.km_desde, tdr.km_hasta) == (40000, 70000)
    assert tdr.meses == {"repuesto": 12, "lubricante": 12, "mano_obra": 6}
    r = combinar([tdr, leer_contrato(OC_2025)])
    assert (r.codigo, r.proveedor, r.fecha_fin) == ("IC-PRUEBA-901-2025", "TALLER DEMO CIA LTDA", D(2025, 12, 31))
    assert (r.km_desde, r.km_hasta) == (40000, 70000) and r.meses["lubricante"] == 12 and r.faltantes == []
