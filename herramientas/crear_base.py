"""Crea plantillas/base.docx a partir de cualquier plantilla de Word institucional: conserva el encabezado
(logo), el pie, el tamaño de página y los márgenes; vacía el cuerpo y limpia los metadatos.

Uso:  .venv\\Scripts\\python herramientas\\crear_base.py ruta\\a\\plantilla_institucional.docx
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import docx
from docx.oxml.ns import qn
from docx.shared import Pt

DESTINO = Path(__file__).resolve().parents[1] / "plantillas" / "base.docx"


def crear(origen: Path, destino: Path = DESTINO) -> Path:
    d = docx.Document(str(origen))
    cuerpo = d.element.body
    for hijo in list(cuerpo):
        if hijo.tag != qn("w:sectPr"):
            cuerpo.remove(hijo)
    normal = d.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    cp = d.core_properties
    cp.author = cp.last_modified_by = cp.title = cp.subject = cp.comments = cp.keywords = ""
    cp.created = cp.modified = datetime(2026, 1, 1)
    destino.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(destino))
    return destino


if __name__ == "__main__":
    print(crear(Path(sys.argv[1])))
