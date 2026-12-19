"""Piezas de Word con el estilo de documentos institucionales: Times New Roman,
tablas con bordes y encabezados en gris D1D1D1, títulos en negrita, bloque de firmas."""
from __future__ import annotations

from pathlib import Path

import docx
from docx.document import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

BASE = Path(__file__).resolve().parents[2] / "plantillas" / "base.docx"
GRIS = "D1D1D1"


def nuevo(horizontal: bool = False) -> Document:
    """Documento vacío con el encabezado y pie institucionales de la plantilla base."""
    d = docx.Document(str(BASE)) if BASE.exists() else docx.Document()
    if horizontal:
        s = d.sections[0]
        s.orientation = WD_ORIENT.LANDSCAPE
        s.page_width, s.page_height = s.page_height, s.page_width
        s.left_margin = s.right_margin = Cm(1.8)
    return d


def _fuente(run, tam: float | None = None, negrita: bool | None = None):
    run.font.name = "Times New Roman"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Times New Roman")
    if tam:
        run.font.size = Pt(tam)
    if negrita is not None:
        run.bold = negrita
    return run


def parrafo(d, texto: str = "", tam: float = 11, negrita: bool = False, centrado: bool = False,
            justificado: bool = False, espacio_despues: float = 6):
    p = d.add_paragraph()
    if texto:
        _fuente(p.add_run(texto), tam, negrita)
    if centrado:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif justificado:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(espacio_despues)
    p.paragraph_format.space_before = Pt(0)
    return p


def titulo(d, texto: str):
    """Título de sección: «1. HISTORIAL DE MANTENIMIENTOS»."""
    p = parrafo(d, texto.upper(), 11, negrita=True, espacio_despues=4)
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.keep_with_next = True
    return p


def _sombrear(celda, color: str = GRIS):
    tcPr = celda._tc.get_or_add_tcPr()
    sombra = OxmlElement("w:shd")
    sombra.set(qn("w:val"), "clear")
    sombra.set(qn("w:color"), "auto")
    sombra.set(qn("w:fill"), color)
    tcPr.append(sombra)


def _bordes(tabla):
    tblPr = tabla._tbl.tblPr
    bordes = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{lado}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), "000000")
        bordes.append(b)
    tblPr.append(bordes)


def celda(c, texto: str, tam: float = 9, negrita: bool = False, centrado: bool = False, gris: bool = False,
          derecha: bool = False):
    c.text = ""
    p = c.paragraphs[0]
    for i, linea in enumerate(str(texto).split("\n")):
        if i:
            p = c.add_paragraph()
        _fuente(p.add_run(linea), tam, negrita)
        p.alignment = (WD_ALIGN_PARAGRAPH.CENTER if centrado else WD_ALIGN_PARAGRAPH.RIGHT if derecha
                       else WD_ALIGN_PARAGRAPH.LEFT)
        p.paragraph_format.space_after = Pt(0)
    if gris:
        _sombrear(c)
    return c


def _repetir_encabezado(fila):
    trPr = fila._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader")
    e.set(qn("w:val"), "true")
    trPr.append(e)


def tabla(d, encabezados: list[str], filas: list[list], anchos_cm: list[float] | None = None, tam: float = 9,
          derecha: set[int] = frozenset(), centrar: set[int] = frozenset(), total: list | None = None):
    """Tabla con encabezado gris (repetido en cada página) y, opcional, una fila de total en negrita."""
    t = d.add_table(rows=1, cols=len(encabezados))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _bordes(t)
    for i, h in enumerate(encabezados):
        celda(t.rows[0].cells[i], h, tam, negrita=True, centrado=True, gris=True)
    _repetir_encabezado(t.rows[0])
    for fila in filas:
        cs = t.add_row().cells
        for i, v in enumerate(fila):
            celda(cs[i], "" if v is None else v, tam, derecha=i in derecha, centrado=i in centrar)
    if total:
        cs = t.add_row().cells
        for i, v in enumerate(total):
            celda(cs[i], "" if v is None else v, tam, negrita=True, derecha=i in derecha, gris=True)
    if anchos_cm:
        t.autofit = False
        for fila in t.rows:
            for i, ancho in enumerate(anchos_cm):
                fila.cells[i].width = Cm(ancho)
    parrafo(d, "", espacio_despues=2)
    return t


def datos_generales(d, titulo_doc: str, unidad: str, pares: list[tuple[str, str]]):
    """Cuadro «DATOS GENERALES» como el de los informes: título gris y pares etiqueta / valor en 2 columnas."""
    t = d.add_table(rows=2, cols=4)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _bordes(t)
    a = t.rows[0].cells[0].merge(t.rows[0].cells[3])
    celda(a, "DATOS GENERALES", 11, negrita=True, centrado=True, gris=True)
    b = t.rows[1].cells[0].merge(t.rows[1].cells[3])
    celda(b, f"{unidad.upper()}\n{titulo_doc.upper()}" if unidad else titulo_doc.upper(), 11, negrita=True,
          centrado=True, gris=True)
    for i in range(0, len(pares), 2):
        cs = t.add_row().cells
        for j, (etq, val) in enumerate(pares[i:i + 2]):
            celda(cs[j * 2], etq, 10, negrita=True, gris=True)
            celda(cs[j * 2 + 1], val, 10)
    parrafo(d, "", espacio_despues=2)
    return t


def firmas(d, personas: list[tuple[str, str, str]]):
    """[(rol, nombre, cargo)] en una tabla sin bordes, hasta 3 por fila."""
    parrafo(d, "", espacio_despues=24)
    personas = [p for p in personas if p[1] or p[2]] or personas
    for i in range(0, len(personas), 3):
        grupo = personas[i:i + 3]
        t = d.add_table(rows=1, cols=len(grupo))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for c, (rol, nombre, cargo) in zip(t.rows[0].cells, grupo):
            celda(c, f"{rol}\n\n\n\n________________________________\n{nombre.upper() or '[NOMBRE]'}\n{cargo.upper()}",
                  10, centrado=True)
        parrafo(d, "", espacio_despues=12)


def nota(d, texto: str):
    p = parrafo(d, texto, 9, justificado=True)
    for r in p.runs:
        r.italic = True
    return p

