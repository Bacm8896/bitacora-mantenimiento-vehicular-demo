"""Lectura de actas para la carga histórica. Textos ficticios con la estructura de un acta de entrega recepción,
en las dos formas en que llega el texto: Word (filas de tabla en una línea) y PDF (filas partidas)."""
from __future__ import annotations

from datetime import date

import pytest

from bitacora import servicios as sv
from bitacora.dominio.modelos import Categoria
from bitacora.ingreso import actas
from bitacora.reglas import garantias as rg

D = date

ACTA_WORD = """ACTA DE ENTREGA RECEPCIÓN PARCIAL
ACTA NRO. REG-PRUEBA-2026- 0007
ORDEN DE COMPRA Nro. IC-PRUEBA-001-2026
COMPARECIENTES
En la ciudad, a los 5 días de marzo del año 2026, comparecen las partes y la empresa TALLER DEMO CIA. LTDA. con RUC: 1799999999001 ...
ANTECEDENTES
Mantenimiento preventivo de la camioneta de placa XXX-0000.
LIQUIDACIÓN DE PLAZOS
DESCRIPCIÓN | PLAZO | FECHA INICIO | FECHA FIN | FECHA REAL MANTENIMIENTO 30000K
SERVICIO | Hasta el 31/12/2026 | 02/01/2026 | 31/12/2026 | 20/02/2026
LIQUIDACION ECONÓMICA
Descripción | Valor total
Monto Total de la Orden de Compra | $ 1.500,00
Lubricantes (530803) (POR PAGAR) de los 30.000 km | $ 40,00
Repuestos y Accesorios (530813) (POR PAGAR) de los 30.000 km | $ 60,00
Servicio para mantenimiento y reparación (530405) (POR PAGAR) de los 30.000 km | $ 20,00
= Subtotal a pagar Mant. 30.000Km | $ 120,00
IVA 15% | $ 18,00
Total a Pagar | $ 138,00
Saldo | $ 1.362,00
GARANTÍAS
CONTRATISTA | TIPO DE GARANTÍA | ITEM | DESDE | HASTA
TALLER DEMO | Técnica | Repuestos  lubricantes | 20/02/2026 | 20/02/2027
 |  | Mano de obra | 20/02/2026 | 20/08/2026
CONSTANCIA DE LA RECEPCIÓN
El servicio del mantenimiento vehicular correspondiente a los 30.000 Km se recibió a entera satisfacción.
"""

ACTA_PDF = """ACTA DE ENTREGA RECEPCIÓN PARCIAL
ACTA NRO. REG-PRUEBA-2026- 0007
ORDEN DE COMPRA Nro. IC-PRUEBA-001-2026
1. COMPARECIENTES
En la ciudad, a los 5 días de marzo del año 2026, comparecen las partes y la empresa TALLER DEMO CIA. LTDA. con
RUC: 1799999999001 ...
2. ANTECEDENTES
Mantenimiento preventivo de la camioneta de
placa XXX-0000.
5. LIQUIDACIÓN DE PLAZOS
FECHA
REAL
DESCRIPCIÓN PLAZO FECHA FECHA MANTENI
INICIO FIN MIENTO
SERVICIO hasta el 02/01/2026 31/12/2026 20/02/2026
6. LIQUIDACION ECONÓMICA
Descripción Valor total
Monto Total de la Orden de Compra $ 1.500,00
Lubricantes (530803) (POR PAGAR) de los 30.000 km $ 40,00
Repuestos y Accesorios (530813) (POR PAGAR) de los 30.000 km $ 60,00
Servicio para mantenimiento y reparación (530405) (POR PAGAR) de los 30.000
$ 20,00
km
= Subtotal a pagar Mant. 30.000Km $ 120,00
IVA 15% $ 18,00
Total a Pagar $ 138,00
Saldo $ 1.362,00
7. GARANTÍAS
TIPO DE
CONTRATISTA ITEM DESDE HASTA
GARANTÍA
Repuestos
20/02/2026 20/02/2027
lubricantes
TALLER DEMO Técnica
Mano de obra 20/02/2026 20/08/2026
8. CONSTANCIA DE LA RECEPCIÓN
El servicio del mantenimiento vehicular correspondiente a los 30.000 Km se recibió a entera satisfacción.
"""


@pytest.mark.parametrize("texto", [ACTA_WORD, ACTA_PDF], ids=["word", "pdf"])
def test_lee_el_acta_en_ambas_formas(texto):
    a = actas.leer_acta(texto)
    assert (a.numero, a.tipo_acta, a.orden_compra, a.placa) == ("REG-PRUEBA-2026-0007", "parcial",
                                                                "IC-PRUEBA-001-2026", "XXX-0000")
    assert a.proveedor == "TALLER DEMO CIA. LTDA"
    assert (a.fecha_acta, a.km, a.fecha_ejecucion) == (D(2026, 3, 5), 30000, D(2026, 2, 20))
    assert [(i.partida, i.categoria, i.valor_c) for i in a.items] == [
        ("530803", Categoria.lubricante, 4000), ("530813", Categoria.repuesto, 6000),
        ("530405", Categoria.mano_obra, 2000)]
    assert (a.subtotal_c, a.iva_c, a.total_c) == (12000, 1800, 13800)
    assert [(g.cubre, g.desde, g.hasta, g.meses) for g in a.garantias] == [
        ([Categoria.repuesto, Categoria.lubricante], D(2026, 2, 20), D(2027, 2, 20), 12),
        ([Categoria.mano_obra], D(2026, 2, 20), D(2026, 8, 20), 6)]
    assert a.faltantes == [] and a.avisos == []


def test_informa_lo_que_falta_y_no_inventa():
    a = actas.leer_acta("ACTA DE ENTREGA RECEPCIÓN DEFINITIVA\nTexto sin datos.")
    assert a.tipo_acta == "definitiva" and a.numero == "" and a.km is None
    assert a.faltantes == ["número de acta", "fecha del acta", "km del mantenimiento", "fecha de ejecución",
                           "valores por partida", "total", "garantías"]


def test_avisa_si_las_partidas_no_suman_el_subtotal():
    a = actas.leer_acta(ACTA_WORD.replace("| $ 120,00", "| $ 125,00"))
    assert any("subtotal" in x for x in a.avisos)


def test_del_acta_al_mantenimiento_con_las_fechas_del_acta(s, vehiculo):
    a = actas.leer_acta(ACTA_PDF)
    d = a.a_mantenimiento(vehiculo.id, archivo="actas/30000.pdf", km_ingreso=30150)
    assert (d.nombre, d.origen.value, d.clave_origen) == ("Mantenimiento 30.000 km", "acta", "acta:REG-PRUEBA-2026-0007")
    m = sv.registrar_mantenimiento(s, d).mantenimiento
    assert m.total_c == 13800 and m.respaldos[0].archivo == "actas/30000.pdf"
    hastas = sorted(rg.hasta(g) for g in m.garantias)
    assert hastas == [D(2026, 8, 20), D(2027, 2, 20)]          # tal como dice el acta
    with pytest.raises(sv.ErrorValidacion, match="Ya está registrado"):
        sv.registrar_mantenimiento(s, a.a_mantenimiento(vehiculo.id))


def test_lee_word_real_de_python_docx(tmp_path):
    import docx
    doc = docx.Document()
    for ln in ACTA_WORD.split("GARANTÍAS")[0].splitlines():
        doc.add_paragraph(ln)
    doc.add_paragraph("GARANTÍAS")
    t = doc.add_table(rows=3, cols=5)
    filas = [["CONTRATISTA", "TIPO DE GARANTÍA", "ITEM", "DESDE", "HASTA"],
             ["TALLER DEMO", "Técnica", "Repuestos lubricantes", "20/02/2026", "20/02/2027"],
             ["", "", "Mano de obra", "20/02/2026", "20/08/2026"]]
    for r, fila in enumerate(filas):
        for c, valor in enumerate(fila):
            t.cell(r, c).text = valor
    doc.add_paragraph("CONSTANCIA DE LA RECEPCIÓN")
    ruta = tmp_path / "acta.docx"
    doc.save(ruta)
    a = actas.leer_archivo(ruta)
    assert a.numero == "REG-PRUEBA-2026-0007" and len(a.garantias) == 2 and a.total_c == 13800


def test_formatos_no_admitidos(tmp_path):
    with pytest.raises(ValueError, match="Formato"):
        actas.texto_de(tmp_path / "acta.txt")
