"""Reportes Word y Excel: contenido principal (sin depender de Word para el PDF)."""
from __future__ import annotations

import io
from datetime import date

import docx
import pytest
from openpyxl import load_workbook

from bitacora import servicios as sv
from bitacora.documentos import excel, pdf
from bitacora.documentos import reportes as rep
from bitacora.dominio.modelos import Categoria, TipoMantenimiento
from tests.conftest import preventivo

D = date


def _texto(doc) -> str:
    partes = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for fila in t.rows:
            partes += [c.text for c in fila.cells]
    return "\n".join(partes)


@pytest.fixture
def con_historia(s, vehiculo, contrato):
    sv.guardar_firmas(s, {"elabora_nombre": "Nombre Admin", "revisa_nombre": "Nombre Revisor",
                          "revisa_cargo": "Director"})
    sv.registrar_mantenimiento(s, preventivo(vehiculo.id, 55000, D(2027, 2, 10), D(2027, 2, 12), contrato.id))
    sv.registrar_mantenimiento(s, sv.MantenimientoIn(
        vehiculo_id=vehiculo.id, tipo=TipoMantenimiento.correctivo, nombre="Correctivo filtro", km_ingreso=56500,
        fecha_ejecucion=D(2027, 4, 2), total_c=1495,
        items=[sv.ItemIn(descripcion="Filtro de aceite con fuga", categoria=Categoria.repuesto, correctivo=True,
                         valor_c=1300)]))
    sv.registrar_uso(s, vehiculo.id, D(2027, 4, 1), km_inicio=56400, km_fin=56480)
    sv.registrar_uso(s, vehiculo.id, D(2027, 4, 3), usado=False)
    sv.registrar_carga_combustible(s, vehiculo.id, D(2027, 4, 1), 2550, galones="10.5", factura="001-001-9")
    return vehiculo


def test_bitacora_de_mantenimientos(s, con_historia):
    doc = rep.bitacora_mantenimientos(s, con_historia.id, D(2027, 4, 30))
    t = _texto(doc)
    for esperado in ("BITÁCORA DE MANTENIMIENTO VEHICULAR", "TST-0001", "Mantenimiento 55.000 km", "ACTA-55000",
                     "Correctivo filtro", "Filtro de aceite con fuga (correctivo)", "$ 72,18", "$ 14,95", "$ 87,13",
                     "Posible reclamo de garantía", "NOMBRE ADMIN", "NOMBRE REVISOR", "60.000 km"):
        assert esperado in t, esperado
    assert doc.sections[0].page_width > doc.sections[0].page_height        # horizontal


def test_bitacora_por_periodo(s, con_historia):
    t = _texto(rep.bitacora_mantenimientos(s, con_historia.id, D(2027, 4, 30), desde=D(2027, 3, 1)))
    assert "Correctivo filtro" in t and "ACTA-55000\n" not in t and "Del 01/03/2027 al 30/04/2027" in t


def test_estado_de_garantias(s, con_historia):
    t = _texto(rep.estado_garantias(s, con_historia.id, D(2027, 4, 30)))
    assert "ESTADO DE GARANTÍAS DEL VEHÍCULO" in t and "10/02/2028" in t and "10/08/2027" in t   # desde la ejecución (10/02/2027)


def test_hoja_mensual_llena_y_en_blanco(s, con_historia):
    llena = rep.hoja_mensual(s, con_historia.id, 2027, 4)
    t = _texto(llena)
    assert "ABRIL 2027" in t and "56.480" in t and "No se usó" in t and "10,5" in t and "$ 25,50" in t
    filas_dias = len(llena.tables[1].rows) - 2                              # sin encabezado ni total
    assert filas_dias == 30
    blanco = _texto(rep.hoja_mensual(s, con_historia.id, 2027, 4, en_blanco=True))
    assert "56.480" not in blanco and "Jue 01" in blanco and "odómetro al terminar" in blanco


def test_guardar_en_salidas(s, con_historia, tmp_path, monkeypatch):
    monkeypatch.setenv("BITACORA_SALIDAS", str(tmp_path))
    ruta = rep.guardar(rep.estado_garantias(s, con_historia.id, D(2027, 4, 30)), "g.docx")
    assert ruta == tmp_path / "g.docx" and docx.Document(str(ruta))


def test_excel(s, con_historia):
    wb = load_workbook(io.BytesIO(excel.libro(s, con_historia.id, D(2027, 4, 30))))
    assert wb.sheetnames == ["Mantenimientos", "Ítems", "Garantías", "Uso diario", "Gasolina"]
    ws = wb["Mantenimientos"]
    assert ws.max_row == 3 and ws["F2"].value == 72.18
    assert wb["Gasolina"]["C2"].value == 10.5


@pytest.mark.parametrize("plataforma", ["win32", "linux"])
def test_pdf_sin_programa_informa(tmp_path, monkeypatch, plataforma):
    def falla(*a, **k):
        raise OSError("sin programa")
    monkeypatch.setattr(pdf.sys, "platform", plataforma)
    monkeypatch.delenv("BITACORA_PDF", raising=False)
    monkeypatch.setattr(pdf.subprocess, "run", falla)
    with pytest.raises(pdf.ErrorPdf):
        pdf.a_pdf(tmp_path / "x.docx")


def test_pdf_sin_libreoffice_informa(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "_soffice", lambda: None)
    monkeypatch.setenv("BITACORA_PDF", "libreoffice")     # en Windows, por defecto se usa Word
    with pytest.raises(pdf.ErrorPdf, match="LibreOffice no está instalado"):
        pdf.a_pdf(tmp_path / "x.docx")


@pytest.mark.skipif(not pdf._soffice(), reason="LibreOffice no está instalado")
def test_pdf_con_libreoffice(s, con_historia, tmp_path, monkeypatch):
    monkeypatch.setattr(pdf.sys, "platform", "linux")
    ruta = tmp_path / "bitácora con espacios.docx"
    rep.bitacora_mantenimientos(s, con_historia.id, D(2027, 4, 30)).save(ruta)
    destino = pdf.a_pdf(ruta)
    assert destino == ruta.with_suffix(".pdf") and destino.read_bytes().startswith(b"%PDF")
