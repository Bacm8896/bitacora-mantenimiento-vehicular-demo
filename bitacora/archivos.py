"""Revisión de los archivos que se suben a la app (F10), antes de guardarlos o leerlos.

Streamlit solo mira la extensión del nombre. Aquí se comprueba también el contenido: que un .pdf sea un PDF, que un
.docx sea un documento de Word (y no un archivo comprimido que al abrirse ocupe gigas), que un .xml no traiga
definiciones de entidades (DOCTYPE), y el tamaño. Además, `ruta_dentro` impide que un nombre de archivo guardado en
la base apunte fuera de la carpeta de archivos (p. ej. «../../etc/passwd»).
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

MAXIMO_MB = 50                              # igual que server.maxUploadSize de Streamlit y nginx
MAXIMO_DESCOMPRIMIDO_MB = 200               # un .docx real ocupa mucho menos
RELACION_MAXIMA = 100                       # descomprimido / comprimido


class ArchivoNoValido(ValueError):
    pass


def extension(nombre: str) -> str:
    return Path(nombre).suffix.lower().lstrip(".")


def validar(nombre: str, datos: bytes, permitidas: tuple[str, ...] | list[str]) -> str:
    """Devuelve la extensión si el archivo es lo que dice ser; si no, ArchivoNoValido con un mensaje para la persona."""
    ext = extension(nombre)
    if ext not in permitidas:
        raise ArchivoNoValido(f"{nombre}: solo se aceptan archivos {', '.join('.' + p for p in permitidas)}.")
    if not datos:
        raise ArchivoNoValido(f"{nombre}: el archivo está vacío.")
    if len(datos) > MAXIMO_MB * 1024 * 1024:
        raise ArchivoNoValido(f"{nombre}: pasa de {MAXIMO_MB} MB.")
    revisar = {"pdf": _pdf, "docx": _docx, "xml": _xml, "json": _json, "respaldo": _respaldo}.get(ext)
    if revisar:
        revisar(nombre, datos)
    return ext


def _pdf(nombre: str, datos: bytes) -> None:
    if b"%PDF-" not in datos[:1024]:
        raise ArchivoNoValido(f"{nombre}: no es un PDF.")


def _docx(nombre: str, datos: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            entradas = z.infolist()
            nombres = {e.filename for e in entradas}
            total = sum(e.file_size for e in entradas)
    except zipfile.BadZipFile as exc:
        raise ArchivoNoValido(f"{nombre}: no es un documento de Word (.docx).") from exc
    if "word/document.xml" not in nombres or "[Content_Types].xml" not in nombres:
        raise ArchivoNoValido(f"{nombre}: no es un documento de Word (.docx).")
    if total > MAXIMO_DESCOMPRIMIDO_MB * 1024 * 1024 or total > RELACION_MAXIMA * max(len(datos), 1024 * 1024):
        raise ArchivoNoValido(f"{nombre}: el documento es demasiado grande al abrirlo.")


_DTD = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)


def _xml(nombre: str, datos: bytes) -> None:
    inicio = datos.lstrip(b"\xef\xbb\xbf \t\r\n")
    if not inicio.startswith(b"<"):
        raise ArchivoNoValido(f"{nombre}: no es un XML.")
    if _DTD.search(datos):           # las facturas del SRI no usan DTD; con DTD se pueden armar «bombas» de entidades
        raise ArchivoNoValido(f"{nombre}: el XML trae definiciones (DOCTYPE) que no se aceptan.")


def _json(nombre: str, datos: bytes) -> None:
    try:
        json.loads(datos.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ArchivoNoValido(f"{nombre}: no es un JSON válido.") from exc


def _respaldo(nombre: str, datos: bytes) -> None:
    from bitacora.datos.respaldo import es_cifrado
    if not es_cifrado(datos):
        _json(nombre, datos)              # respaldos sin cifrar de versiones anteriores


def ruta_dentro(carpeta: Path, relativo: str | None) -> Path | None:
    """`carpeta/relativo` solo si queda dentro de `carpeta`; None si apunta afuera o no hay nombre."""
    if not relativo:
        return None
    base = Path(carpeta).resolve()
    ruta = (base / relativo).resolve()
    return ruta if ruta.is_relative_to(base) and ruta != base else None
