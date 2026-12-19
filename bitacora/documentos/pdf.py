"""Conversión a PDF sin internet: con Microsoft Word en Windows (la computadora de siempre) y con LibreOffice en
Linux (el servidor). Si no se puede, se informa y el documento queda solo en Word."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject Word.Application
$w.Visible = $false
try {
  $d = $w.Documents.Open($args[0], $false, $true)
  $d.SaveAs([ref]$args[1], [ref]17)
  $d.Close($false)
} finally { $w.Quit() }
"""


class ErrorPdf(RuntimeError):
    pass


def a_pdf(docx: Path, timeout: int = 120) -> Path:
    docx = Path(docx).resolve()
    if os.environ.get("BITACORA_PDF") == "libreoffice" or sys.platform != "win32":
        return _con_libreoffice(docx, timeout)
    return _con_word(docx, timeout)


def _con_word(docx: Path, timeout: int) -> Path:
    destino = docx.with_suffix(".pdf")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            f"& {{{_SCRIPT}}} '{_q(docx)}' '{_q(destino)}'"],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ErrorPdf(f"No se pudo convertir a PDF: {exc}") from exc
    if r.returncode != 0 or not destino.exists():
        raise ErrorPdf("No se pudo convertir a PDF con Word (¿está instalado?). El documento Word sí se generó.")
    return destino


def _soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _con_libreoffice(docx: Path, timeout: int) -> Path:
    programa = _soffice()
    if not programa:
        raise ErrorPdf("No se pudo convertir a PDF: LibreOffice no está instalado. El documento Word sí se generó.")
    destino = docx.with_suffix(".pdf")
    # Perfil propio por conversión: dos personas pueden pedir un PDF a la vez sin que LibreOffice se bloquee.
    with tempfile.TemporaryDirectory(prefix="bitacora-lo-") as perfil:
        try:
            r = subprocess.run([programa, f"-env:UserInstallation={Path(perfil).as_uri()}", "--headless",
                                "--norestore", "--convert-to", "pdf", "--outdir", str(docx.parent), str(docx)],
                               capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ErrorPdf(f"No se pudo convertir a PDF: {exc}") from exc
    if r.returncode != 0 or not destino.exists():
        raise ErrorPdf("No se pudo convertir a PDF con LibreOffice. El documento Word sí se generó.")
    return destino


def _q(ruta: Path) -> str:
    """Comillas simples de PowerShell: una ' dentro de la ruta se escribe ''."""
    return str(ruta).replace("'", "''")
