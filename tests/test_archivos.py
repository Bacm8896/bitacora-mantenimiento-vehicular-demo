"""F10: revisión de archivos subidos y rutas de descarga."""
import io
import zipfile

import docx
import pytest

from bitacora import archivos as a
from bitacora.datos import respaldo
from bitacora.ingreso import facturas


def _docx() -> bytes:
    buf = io.BytesIO()
    d = docx.Document()
    d.add_paragraph("Acta de prueba")
    d.save(buf)
    return buf.getvalue()


def test_acepta_archivos_reales():
    assert a.validar("acta.PDF", b"%PDF-1.7\n...", ("pdf",)) == "pdf"
    assert a.validar("acta.docx", _docx(), ("docx",)) == "docx"
    assert a.validar("f.xml", b'\xef\xbb\xbf<?xml version="1.0"?><autorizacion/>', ("xml",)) == "xml"
    assert a.validar("g.json", b'{"a": 1}', ("json",)) == "json"
    assert a.validar("b.respaldo", respaldo.cifrar("{}", "una-clave-larga"), ("respaldo",)) == "respaldo"


@pytest.mark.parametrize("nombre, datos, tipos", [
    ("acta.exe", b"MZ...", ("pdf", "docx")),                       # extensión no permitida
    ("acta.pdf", b"", ("pdf",)),                                   # vacío
    ("acta.pdf", b"MZ\x90\x00 programa", ("pdf",)),                # no es PDF
    ("acta.docx", b"%PDF-1.4", ("docx",)),                         # no es zip
    ("acta.docx", b"PK\x03\x04 basura", ("docx",)),                # zip roto
    ("factura.xml", b"no es xml", ("xml",)),
    ("factura.xml", b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><r>&a;</r>', ("xml",)),
    ("g.json", b"{no json", ("json",)),
    ("g.json", b"\xff\xfe\x00", ("json",)),
    ("b.respaldo", b"texto cualquiera", ("respaldo",)),
])
def test_rechaza(nombre, datos, tipos):
    with pytest.raises(a.ArchivoNoValido):
        a.validar(nombre, datos, tipos)


def test_rechaza_zip_que_no_es_word():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("otro.txt", "hola")
    with pytest.raises(a.ArchivoNoValido, match="Word"):
        a.validar("x.docx", buf.getvalue(), ("docx",))


def test_rechaza_bomba_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", b"0" * (210 * 1024 * 1024))   # 210 MB que comprimen a ~200 KB
    assert len(buf.getvalue()) < 1024 * 1024
    with pytest.raises(a.ArchivoNoValido, match="grande"):
        a.validar("x.docx", buf.getvalue(), ("docx",))


def test_rechaza_lo_que_pasa_del_maximo(monkeypatch):
    monkeypatch.setattr(a, "MAXIMO_MB", 1)
    with pytest.raises(a.ArchivoNoValido, match="1 MB"):
        a.validar("a.pdf", b"%PDF-" + b"0" * (1024 * 1024), ("pdf",))


def test_ruta_dentro(tmp_path):
    (tmp_path / "actas").mkdir()
    assert a.ruta_dentro(tmp_path, "actas/x.pdf") == (tmp_path / "actas" / "x.pdf").resolve()
    for malo in ("../fuera.txt", "actas/../../fuera.txt", "/etc/passwd", "", None, "."):
        assert a.ruta_dentro(tmp_path, malo) is None


def test_factura_con_doctype_no_se_lee():
    malo = b'<?xml version="1.0"?><!DOCTYPE f [<!ENTITY x SYSTEM "file:///etc/passwd">]><factura>&x;</factura>'
    with pytest.raises(ValueError, match="DOCTYPE"):
        facturas.parsear_xml(malo)
    envuelto = ('<autorizacion><comprobante><![CDATA[<!DOCTYPE f [<!ENTITY a "b">]><factura>&a;</factura>]]>'
                '</comprobante></autorizacion>')
    with pytest.raises(ValueError, match="DOCTYPE"):
        facturas.parsear_xml(envuelto)
