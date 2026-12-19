"""Lectura de facturas electrónicas del SRI (RIDE en PDF con texto, o XML autorizado) para la bitácora.

Adaptado del lector del Gestor de Pagos. Solo se toma lo que sirve para la bitácora (minimización, LOPDP):
número, fecha, emisor, detalle, subtotal, IVA, total y los datos del vehículo del detalle (placa, km, fecha
inicial, orden del taller). Los datos del cliente (correo, teléfono, dirección) se ignoran.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

MONTO = r"(-?\d{1,3}(?:,\d{3})*(?:\.\d{1,2})|-?\d+(?:\.\d{1,2})?)"


@dataclass
class ItemFacturado:
    descripcion: str
    valor_c: int                       # sin IVA (subtotal de la línea)
    cantidad: str = "1"
    precio_unitario_c: int | None = None


@dataclass
class FacturaLeida:
    archivo: str = ""
    numero: str = ""
    fecha_emision: date | None = None
    emisor: str = ""
    placa: str = ""
    km: int | None = None
    fecha_inicial: date | None = None   # fecha de ingreso al taller (ejecución)
    orden_taller: str = ""
    items: list[ItemFacturado] = field(default_factory=list)
    subtotal_c: int | None = None
    iva_c: int | None = None
    total_c: int | None = None
    avisos: list[str] = field(default_factory=list)


def _c(texto: str | Decimal) -> int:
    valor = texto if isinstance(texto, Decimal) else Decimal(str(texto).replace(",", ""))
    return int((valor * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _buscar(patron: str, texto: str, flags=re.IGNORECASE) -> str | None:
    m = re.search(patron, texto, flags)
    return m.group(1).strip() if m else None


def _fecha(texto: str | None) -> date | None:
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date() if texto else None
    except ValueError:
        return None


def _placa(p: str) -> str:
    p = p.upper()
    return p if "-" in p else f"{p[:3]}-{p[3:]}"


def es_factura(texto: str) -> bool:
    """¿El texto es un RIDE de factura del SRI?"""
    return bool(re.search(r"\bFACTURA\b", texto) and re.search(r"AUTORIZACI[OÓ]N|CLAVE\s+DE\s+ACCESO", texto, re.I)
                and re.search(r"\bNo\.?\s*\d{3}-\d{3}-\d{9}\b", texto))


def parsear_texto(texto: str, archivo: str = "") -> FacturaLeida:
    f = FacturaLeida(archivo=archivo)
    f.numero = _buscar(r"\bNo\.?\s*(\d{3}-\d{3}-\d{9})\b", texto) or ""
    f.fecha_emision = _fecha(_buscar(r"Fecha\s+Emisi[oó]n\s*:?\s*(\d{2}/\d{2}/\d{4})", texto))
    sub = _buscar(r"SUBTOTAL\s+SIN\s+IMPUESTOS\s+" + MONTO, texto)
    iva = re.search(r"\bIVA\s+\d{1,2}\s*%\s+" + MONTO, texto, re.IGNORECASE)
    total = _buscar(r"VALOR\s+TOTAL\s+" + MONTO, texto)
    f.subtotal_c = _c(sub) if sub else None
    f.iva_c = _c(iva.group(1)) if iva else None
    f.total_c = _c(total) if total else None
    f.orden_taller = _buscar(r"\bOrden\s*:\s*(\d+)", texto) or ""
    lineas = [ln.strip() for ln in texto.splitlines()]
    for ln in lineas[:15]:                   # razón social del emisor: línea en mayúsculas antes del cliente
        if re.search(r"\b(S\.?A\.?|C[IÍ]A\.?\s*LTDA\.?|LTDA\.?|S\.A\.S\.?|EP)\s*$", ln) and "Raz" not in ln:
            f.emisor = ln
            break
    placa = _buscar(r"Placa\s*:\s*([A-Z]{3}-?\d{3,4})", texto, 0)
    km = _buscar(r"\bKm\s*:\s*([\d.,]+)", texto)
    f.placa = _placa(placa) if placa else ""
    f.km = int(km.replace(".", "").replace(",", "")) if km else None
    f.fecha_inicial = _fecha(_buscar(r"Fecha\s+inicial\s*:\s*(\d{2}/\d{2}/\d{4})", texto))
    patron = re.compile(r"^(\S+)\s+(?:(\S+)\s+)?(\d+(?:[.,]\d+)?)\s+(.+?)\s+" + MONTO + r"\s+" + MONTO + r"\s+"
                        + MONTO + r"$")
    for ln in lineas:
        m = patron.match(ln)
        if not m or ln.upper().startswith(("SUBTOTAL", "IVA", "VALOR", "TOTAL")):
            continue
        descripcion = re.split(r"\s*(?:Serie chasis|Placa|Km|Motor|Marca)\s*:", m.group(4))[0].strip()
        cantidad = m.group(3).replace(",", ".")
        cantidad = cantidad.rstrip("0").rstrip(".") if "." in cantidad else cantidad
        f.items.append(ItemFacturado(descripcion, _c(m.group(7)), cantidad, _c(m.group(5))))
    _verificar(f)
    return f


def _sin_ns(el: ET.Element) -> ET.Element:
    for e in el.iter():
        if isinstance(e.tag, str) and "}" in e.tag:
            e.tag = e.tag.split("}", 1)[1]
    return el


def _xml_seguro(contenido: str | bytes) -> ET.Element:
    """Las facturas del SRI no traen DOCTYPE; con él se pueden armar «bombas» de entidades. Se rechaza."""
    texto = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", texto, re.IGNORECASE):
        raise ValueError("El XML trae definiciones (DOCTYPE) que no se aceptan.")
    return _sin_ns(ET.fromstring(contenido))


def parsear_xml(contenido: str | bytes, archivo: str = "") -> FacturaLeida:
    f = FacturaLeida(archivo=archivo)
    raiz = _xml_seguro(contenido)
    comprobante = raiz.find(".//comprobante")
    if comprobante is not None and comprobante.text and "<factura" in comprobante.text:
        raiz = _xml_seguro(comprobante.text.strip())     # XML dentro de CDATA
    if raiz.tag != "factura":
        raiz = raiz.find(".//factura") or raiz
    it, inf = raiz.find("infoTributaria"), raiz.find("infoFactura")
    if it is None or inf is None:
        raise ValueError("El XML no es una factura electrónica del SRI.")
    f.emisor = it.findtext("razonSocial", "")
    f.numero = f"{it.findtext('estab', '')}-{it.findtext('ptoEmi', '')}-{it.findtext('secuencial', '')}"
    f.fecha_emision = _fecha(inf.findtext("fechaEmision"))
    f.subtotal_c = _c(inf.findtext("totalSinImpuestos", "0"))
    f.total_c = _c(inf.findtext("importeTotal", "0"))
    f.iva_c = sum(_c(imp.findtext("valor", "0")) for imp in inf.findall("totalConImpuestos/totalImpuesto")
                  if imp.findtext("codigo") == "2")
    for det in raiz.findall("detalles/detalle"):
        cantidad = det.findtext("cantidad", "1").strip()
        cantidad = cantidad.rstrip("0").rstrip(".") if "." in cantidad else cantidad
        f.items.append(ItemFacturado(det.findtext("descripcion", "").strip(),
                                     _c(det.findtext("precioTotalSinImpuesto", "0")), cantidad or "1",
                                     _c(det.findtext("precioUnitario", "0"))))
        for adicional in det.findall("detallesAdicionales/detAdicional"):
            nombre, valor = (adicional.get("nombre") or "").lower(), (adicional.get("valor") or "").strip()
            if nombre == "placa" and valor:
                f.placa = _placa(valor)
            elif nombre == "km" and valor.replace(".", "").isdigit():
                f.km = int(valor.replace(".", ""))
            elif nombre.startswith("fecha inicial"):
                f.fecha_inicial = _fecha(valor)
    for campo in raiz.findall("infoAdicional/campoAdicional"):
        if (campo.get("nombre") or "").lower().startswith("orden"):
            f.orden_taller = (campo.text or "").strip()
    _verificar(f)
    return f


def _verificar(f: FacturaLeida) -> None:
    nombre = f.numero or f.archivo
    if not f.numero or f.total_c is None:
        f.avisos.append(f"Factura {nombre}: no se pudo leer el número o el total; revísela.")
    if None not in (f.subtotal_c, f.iva_c, f.total_c) and f.subtotal_c + f.iva_c != f.total_c:
        f.avisos.append(f"Factura {nombre}: subtotal + IVA no da el total.")
    if f.items and f.subtotal_c is not None and sum(i.valor_c for i in f.items) != f.subtotal_c:
        f.avisos.append(f"Factura {nombre}: la suma del detalle no coincide con el subtotal.")


def leer(ruta: str | Path, texto: str | None = None) -> FacturaLeida:
    ruta = Path(ruta)
    if ruta.suffix.lower() == ".xml":
        return parsear_xml(ruta.read_bytes(), ruta.name)
    if texto is None:
        from bitacora.ingreso.actas import texto_de
        texto = texto_de(ruta)
    return parsear_texto(texto, ruta.name)
