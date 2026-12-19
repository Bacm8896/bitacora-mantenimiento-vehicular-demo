"""Carga histórica con varios documentos: informe de satisfacción, memorando de pago y facturas del SRI.
Textos ficticios con la estructura de los documentos reales (placa, RUC y números inventados)."""
from __future__ import annotations

from datetime import date

from bitacora.dominio.modelos import Categoria
from bitacora.ingreso import actas, facturas

D = date

INFORME = """DATOS GENERALES
GESTIÓN INTERNA ADMINISTRATIVAINFORME DE SATISFACCIÓNPROCESO:  ÍNFIMA CUANTÍA
Nro. De orden de compra/contrato: | IC-PRUEBA-001-2026
Fecha de Informe: | 08/03/2026 | No. De Informe | INF-PRUEBA-2026-0010
ANTECEDENTES
Mediante Informe de Satisfacción Nro. INF-PRUEBA-2026-0004 y Acta de Entrega Recepción Parcial Nro. REG-PRUEBA-2026-0003 (mantenimiento anterior)...
Se ha recibido el servicio del mantenimiento vehicular de la camioneta de placa XXX-0000, Mant. 30.000 Km.
LIQUIDACIÓN DE PLAZOS
DESCRIPCIÓN | PLAZO | FECHA INICIO | FECHA FIN | FECHA REAL MANTENIMIENTO 30000K
SERVICIO | Hasta el 31/12/2026 | 02/01/2026 | 31/12/2026 | 20/02/2026
LIQUIDACIÓN ECONÓMICA
Descripción | Valor total
Lubricantes (530803) (POR PAGAR) | $ 40,00
Repuestos y Accesorios (530813) (POR PAGAR) | $ 60,00
Servicio para mantenimiento y reparación (530405) (POR PAGAR) | $ 20,00
= Subtotal a pagar Mant. 30.000Km | $ 120,00
IVA 15% | $ 18,00
Total a Pagar | $ 138,00
Asimismo, se detallan los saldos de la Orden de Compra:
 |  | Preventivo
LUBRICANTES (530803) | Lubricantes subtotal O/C | $ 565,13
 | Total Lubricantes O/C | $ 649,90
MANO DE OBRA (530405) | Mano de Obra subtotal O/C | $ 855,03
GARANTÍAS
CONTRATISTA | TIPO DE GARANTÍA | ITEM | DESDE | HASTA
TALLER DEMO | Técnica | Repuestos lubricantes | 20/02/2026 | 20/02/2027
 |  | Mano de obra | 20/02/2026 | 20/08/2026
CONCLUSIÓN
"""

MEMO = """Memorando Nº IEJ-PRUEBA-2026-0099-M
Ciudad, marzo 10 del 2026
Asunto: Solicitud de autorización de pago, Orden de Compra Nro. IC-PRUEBA-001-2026 - MANTENIMIENTO PREVENTIVO Y CORRECTIVO
Por medio de la presente, informo que la empresa TALLER DEMO ha cumplido con el servicio del mantenimiento vehicular correspondiente a los 30.000 Km, realizado el 20 de febrero de 2026, ...
No. ORDEN | DESCRIPCIÓN | RAZÓN SOCIAL | RUC | ITEMS | VALOR TOTAL
IC-PRUEBA-001-2026 | MANTENIMIENTO PREVENTIVO Y CORRECTIVO | TALLER DEMO | 1799999999001 | Lubricantes (530803) | $40,00
 |  |  |  | Repuestos y Accesorios (530813) | $60,00
 |  |  |  | Servicio para mantenimiento y reparación (530405) | $20,00
SUBTOTAL | $120,00
IVA 15% | $18,00
TOTAL | $138,00
Atentamente,
Anexos:
Factura Nro. 001-002-000000101 (mano de obra)
Factura Nro. 001-002-000000102 (repuestos y lubricantes)
Acta entrega recepción parcial Nro. REG-PRUEBA-2026-0007
Informe de Satisfacción Nro. INF-PRUEBA-2026-0010
"""


def _ride(numero: str, lineas: str, sub: str, iva: str, total: str, orden: str) -> str:
    return f"""R.U.C.: 1799999999001
FACTURA
No. {numero}
NÚMERO DE AUTORIZACIÓN
0000000000000000000000000000000000000000000000000
TALLER DEMO CIA. LTDA.
Fecha Emisión: 05/03/2026
Código Código Cantidad Descripción Detalle Adicional Precio Descuento Precio
{lineas}
PUNTOS DE INSPECCION Placa: XXX0000
Fecha inicial: 26/02/2026
Km: 30412
SUBTOTAL 15% {sub}
SUBTOTAL SIN IMPUESTOS {sub}
Orden: {orden}
IVA 15% {iva}
VALOR TOTAL {total}
"""


RIDE_MO = _ride("001-002-000000101", "CHQ30K 1 1 CHEQUEO DE 30000KM + 25 Serie chasis: XYZ 20.00 0.00 20.00",
                "20.00", "3.00", "23.00", "9001")
RIDE_REP = _ride("001-002-000000102", "FIL01 1 1 FILTRO ACEITE DEMO 35.00 0.00 35.00\n"
                 "PER01 1 1 ARANDELA PERNO CARTER 25.00 0.00 25.00\n"
                 "ACE01 1 1 ACEITE MOTOR DEMO 40.00 0.00 40.00", "100.00", "15.00", "115.00", "9002")

XML = """<?xml version="1.0" encoding="UTF-8"?>
<autorizacion><numeroAutorizacion>0000</numeroAutorizacion><comprobante><![CDATA[<factura id="comprobante">
<infoTributaria><razonSocial>TALLER DEMO CIA. LTDA.</razonSocial><ruc>1799999999001</ruc>
<estab>001</estab><ptoEmi>002</ptoEmi><secuencial>000000101</secuencial></infoTributaria>
<infoFactura><fechaEmision>05/03/2026</fechaEmision><totalSinImpuestos>20.00</totalSinImpuestos>
<totalConImpuestos><totalImpuesto><codigo>2</codigo><tarifa>15</tarifa><valor>3.00</valor></totalImpuesto></totalConImpuestos>
<importeTotal>23.00</importeTotal></infoFactura>
<detalles><detalle><descripcion>CHEQUEO DE 30000KM</descripcion><precioTotalSinImpuesto>20.00</precioTotalSinImpuesto>
<detallesAdicionales><detAdicional nombre="Placa" valor="XXX0000"/><detAdicional nombre="Km" valor="30412"/>
</detallesAdicionales></detalle></detalles></factura>]]></comprobante></autorizacion>"""


def test_informe_toma_su_numero_y_no_mezcla_los_saldos_de_la_oc():
    a = actas.leer_acta(INFORME)
    assert a.documento == "informe" and a.numero_informe == "INF-PRUEBA-2026-0010"
    assert a.numero == ""                                   # el de antecedentes es de otro mantenimiento
    assert [(i.categoria, i.valor_c) for i in a.items] == [
        (Categoria.lubricante, 4000), (Categoria.repuesto, 6000), (Categoria.mano_obra, 2000)]
    assert (a.subtotal_c, a.iva_c, a.total_c) == (12000, 1800, 13800)
    assert a.km == 30000 and a.fecha_ejecucion == D(2026, 2, 20) and len(a.garantias) == 2
    assert all(i.descripcion.startswith(("Lubricantes", "Repuestos", "Servicio")) for i in a.items)


def test_memorando_toma_anexos_fecha_y_valores_sin_marcar_correctivo():
    a = actas.leer_acta(MEMO)
    assert a.documento == "memorando" and a.numero_memo == "IEJ-PRUEBA-2026-0099-M"
    assert a.numero == "REG-PRUEBA-2026-0007" and a.numero_informe == "INF-PRUEBA-2026-0010"
    assert a.numeros_factura == ["001-002-000000101", "001-002-000000102"]
    assert a.fecha_ejecucion == D(2026, 2, 20) and a.km == 30000
    assert [i.valor_c for i in a.items] == [4000, 6000, 2000] and a.total_c == 13800
    assert not any(i.correctivo for i in a.items)          # «PREVENTIVO Y CORRECTIVO» del objeto no cuenta


def test_factura_ride_solo_datos_necesarios():
    assert facturas.es_factura(RIDE_MO) and not facturas.es_factura(INFORME)
    f = facturas.parsear_texto(RIDE_REP, "rep.pdf")
    assert f.numero == "001-002-000000102" and f.fecha_emision == D(2026, 3, 5)
    assert (f.km, f.fecha_inicial, f.placa, f.orden_taller) == (30412, D(2026, 2, 26), "XXX-0000", "9002")
    assert (f.subtotal_c, f.iva_c, f.total_c) == (10000, 1500, 11500) and not f.avisos
    assert [i.valor_c for i in f.items] == [3500, 2500, 4000]


def test_factura_xml_del_sri(tmp_path):
    ruta = tmp_path / "factura.xml"
    ruta.write_text(XML, encoding="utf-8")
    f = facturas.leer(ruta)
    assert f.numero == "001-002-000000101" and (f.subtotal_c, f.iva_c, f.total_c) == (2000, 300, 2300)
    assert f.km == 30412 and f.placa == "XXX-0000" and f.items[0].descripcion == "CHEQUEO DE 30000KM"


def test_solo_facturas_dan_km_real_fecha_items_y_totales():
    fs = [facturas.parsear_texto(RIDE_MO), facturas.parsear_texto(RIDE_REP)]
    r = actas.combinar([], fs)
    assert r.km_ingreso == 30412 and r.km == 30000 and r.fecha_ejecucion == D(2026, 2, 26)
    assert {(i.descripcion[:7], i.categoria) for i in r.items} == {
        ("CHEQUEO", Categoria.mano_obra), ("FILTRO ", Categoria.repuesto), ("ARANDEL", Categoria.repuesto),
        ("ACEITE ", Categoria.lubricante)}
    assert (r.subtotal_c, r.iva_c, r.total_c) == (12000, 1800, 13800)
    assert r.proveedor == "TALLER DEMO CIA. LTDA." and r.numeros_factura == ["001-002-000000101", "001-002-000000102"]
    assert "garantías" in r.faltantes and "número de acta" in r.faltantes


def test_combinar_prioriza_el_acta_y_avisa_lo_que_no_cuadra():
    fs = [facturas.parsear_texto(RIDE_MO)]
    r = actas.combinar([actas.leer_acta(MEMO), actas.leer_acta(INFORME)], fs)
    assert r.numero == "REG-PRUEBA-2026-0007" and r.numero_informe == "INF-PRUEBA-2026-0010"
    assert r.fecha_ejecucion == D(2026, 2, 20)             # la del documento, no la de ingreso de la factura
    assert r.km_ingreso == 30412 and len(r.garantias) == 2 and r.total_c == 13800
    assert any("001-002-000000102" in a for a in r.avisos)   # el memorando la anexa y no se subió
    assert not any("suman" in a for a in r.avisos)            # con facturas incompletas no compara totales


def test_numero_de_informe_partido_en_el_pdf_firmado():
    texto = INFORME.replace("Fecha de Informe: | 08/03/2026 | No. De Informe | INF-PRUEBA-2026-0010",
                            "INF-\nFecha de Informe: 08/03/2026 No. De Informe\nPRUEBA-2026-0010")
    assert actas.leer_acta(texto).numero_informe == "INF-PRUEBA-2026-0010"


# --- Mantenimiento correctivo y cierre de la OC ----------------------------------------------------

ACTA_CORRECTIVO = """ACTA DE ENTREGA RECEPCIÓN PARCIAL
ACTA NRO. REG-PRUEBA-2026-0901
ORDEN DE COMPRA Nro. IC-PRUEBA-001-2026
OBJETO DEL PROCESO DE CONTRATACIÓN: “CONTRATACIÓN DE MANTENIMIENTO PREVENTIVO Y CORRECTIVO PARA LOS VEHICULOS”
1. COMPARECIENTES
En la ciudad de Ejemplo, a los 10 días de agosto del año 2026, comparecen las partes y la empresa
TALLER DE PRUEBA CIA LTDA. con RUC: 0000000000001 con el objeto de dejar constancia
3. CONDICIONES GENERALES DE EJECUCIÓN
Determinar el cumplimiento por parte del contratista en el servicio de mantenimiento vehicular correspondiente a los
mantenimientos correctivos, según la Orden de Compra Nro. IC-PRUEBA-001-2026.
5. LIQUIDACIÓN DE PLAZOS
DESCRIPCIÓN PLAZO FECHA INICIO FECHA FIN FECHA REAL MANTENIMIENTO CORRECTIVO
SERVICIO Hasta el 31 de diciembre 15/1/2026 31/12/2026 03/08/2026
6. LIQUIDACION ECONÓMICA
Descripción Valor total
Lubricantes (530803) (POR PAGAR) $ 0,00
Repuestos y Accesorios (530813) (POR PAGAR) $ 100,00
Servicio para mantenimiento y reparación (530405) (POR PAGAR) $ 20,00
= Subtotal a pagar Mant. correctivo $ 120,00
IVA 15% $ 18,00
Total a Pagar $ 138,00
7. GARANTÍAS
CONTRATISTA TIPO DE GARANTÍA ITEM DESDE HASTA
TALLER DE PRUEBA Técnica
Repuestos 03/08/2026 03/08/2027
Mano de obra 03/08/2026 03/02/2027
8. CONSTANCIA DE LA RECEPCIÓN
"""

ACTA_DEFINITIVA = """ACTA DE ENTREGA RECEPCIÓN DEFINITIVA
ACTA NRO. REG-PRUEBA-2026-0902
ORDEN DE COMPRA Nro. IC-PRUEBA-001-2026
En la ciudad de Ejemplo, a los 10 días de agosto del año 2026, comparecen las partes y la empresa
TALLER DE PRUEBA CIA LTDA. con RUC: 0000000000001
3. CONDICIONES GENERALES DE EJECUCIÓN
mantenimientos preventivos y correctivos según la Orden de Compra.
5. LIQUIDACIÓN DE PLAZOS
SERVICIO 15/1/2026 31/12/2026 03/08/2026
6. LIQUIDACION ECONÓMICA
Descripción Valor total
Monto Total de la Orden de Compra $ 1.000,00
Mantenimiento 25.000 Km $ 100,00
Mantenimiento correctivo $ 138,00
Saldo $ 762,00
7. GARANTÍAS
Las garantías fueron registradas en cada entrega recepción parcial.
8. CONSTANCIA DE LA RECEPCIÓN
"""

# tabla del memorando con las columnas mezcladas, como sale del PDF
MEMO_CORRECTIVO = """Memorando IEJ-PRUEBA-2026-900-M
Ciudad Ejemplo, 11 de agosto de 2026
ASUNTO: Solicitud de autorización de pago por mantenimiento correctivo y notificación de cierre de la Orden de
Compra Nro. IC-PRUEBA-001-2026 Objeto Contractual: “MANTENIMIENTO PREVENTIVO Y CORRECTIVO”.
No. DESCRIPCIÓN RAZÓN RUC ITEMS VALOR
ORDEN SOCIAL TOTAL
IC- CONTRATACIÓN DE MANTENIMIENTOTALLER 0000000000001Lubricantes $00,00
PRUEBA- PREVENTIVO Y CORRECTIVO PARA LOSCIA LTDA (530803)
001- VEHICULOS DE LA INSTITUCION
Repuestos y$100,00
2026 PROTECCIÓN
Accesorios
(530813)
Servicio para$20,00
mantenimiento
y reparación
(530405)
SUBTOTAL $120,00
IVA 15% $18,00
TOTAL $138,00
se procedió a la suscripción del Acta de Entrega Recepción Definitiva Nro. REG-PRUEBA-2026-0902.
Anexo: - REGIEJADMVEH20260901
- REGIEJADMVEH20260902
- INFIEJADMVEH20260903
- INF-IEJ-ADM-VEH-2026-0904
"""


def test_acta_de_correctivo_no_pide_km_y_marca_correctivo():
    a = actas.leer_acta(ACTA_CORRECTIVO)
    assert a.correctivo and a.km is None and "km del mantenimiento" not in a.faltantes
    assert [(i.descripcion, i.valor_c) for i in a.items] == [
        ("Repuestos y Accesorios (530813)", 10000), ("Servicio para mantenimiento y reparación (530405)", 2000)]
    assert a.fecha_ejecucion == D(2026, 8, 3) and a.total_c == 13800
    m = a.a_mantenimiento(vehiculo_id=1)
    assert (m.tipo.value, m.nombre) == ("correctivo", "Mantenimiento correctivo")


def test_memorando_sin_nro_con_tabla_mezclada_y_anexos_sin_guiones():
    a = actas.leer_acta(MEMO_CORRECTIVO)
    assert a.documento == "memorando" and a.numero_memo == "IEJ-PRUEBA-2026-900-M"
    assert a.tipo_acta == ""                 # menciona el acta definitiva, pero no es un acta
    assert (a.numero, a.numero_informe) == ("REG-IEJ-ADM-VEH-2026-0901", "INF-IEJ-ADM-VEH-2026-0903")
    assert [(i.partida, i.valor_c, i.categoria) for i in a.items] == [
        ("530813", 10000, Categoria.repuesto), ("530405", 2000, Categoria.mano_obra)]
    assert (a.subtotal_c, a.iva_c, a.total_c) == (12000, 1800, 13800) and a.correctivo


def test_acta_definitiva_va_como_respaldo_y_no_se_mezcla():
    r = actas.combinar([actas.leer_acta(ACTA_DEFINITIVA), actas.leer_acta(ACTA_CORRECTIVO),
                        actas.leer_acta(MEMO_CORRECTIVO)])
    assert (r.numero, r.tipo_acta, r.acta_definitiva) == ("REG-PRUEBA-2026-0901", "parcial", "REG-PRUEBA-2026-0902")
    assert r.fecha_acta_definitiva == D(2026, 8, 10)
    assert r.correctivo and r.total_c == 13800 and not r.faltantes and not r.avisos
    sola = actas.combinar([actas.leer_acta(ACTA_DEFINITIVA)])
    assert any("definitiva" in x for x in sola.avisos)
