"""Lee una orden de compra o contrato (PDF con texto o Word) y propone los datos que usa la bitácora: código,
proveedor, rango de km, fin del plazo y meses de garantía técnica. El TDR, si se sube, completa lo que la orden
de compra no dice (rango de km, garantía de lubricantes); lo de la orden de compra manda. El usuario revisa
antes de guardar. Nombres de personas, cédulas y correos no se extraen."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from bitacora.ingreso.actas import MESES, _sin_tildes

_KM = r"(\d{1,3}(?:[.,]\d{3})+|\d{4,6})"


@dataclass
class ContratoLeido:
    codigo: str = ""
    proveedor: str = ""
    fecha_fin: date | None = None
    km_desde: int | None = None
    km_hasta: int | None = None
    meses: dict[str, int] = field(default_factory=dict)      # repuesto / lubricante / mano_obra
    faltantes: list[str] = field(default_factory=list)
    es_tdr: bool = False


def _km(x: str) -> int:
    return int(re.sub(r"[.,]", "", x))


def _meses_de(plano: str, palabra: str) -> int | None:
    """«doce (12) meses para repuestos», «12 meses para repuestos y lubricantes» o «un (1) año en repuestos»."""
    m = re.search(r"(?:\((\d{1,2})\)|\b(\d{1,2}))\s*(mes(?:es)?|anos?)\s+(?:para|en|de)\s+"
                  r"(?:los\s+|las\s+|la\s+|el\s+)?[a-z\s,]{0,40}?" + palabra, plano, re.IGNORECASE)
    if m:
        n = int(m.group(1) or m.group(2))
        return n * 12 if m.group(3).lower().startswith("ano") else n
    # «garantía de repuestos y lubricantes 1 año de garantía» (el TDR: la categoría antes del plazo)
    m = re.search(r"garantias?\s+(?:de|en|para)\s+[a-z\s,]{0,40}?" + palabra + r"[a-z\s,]{0,30}?\s"
                  r"(?:\((\d{1,2})\)|(\d{1,2}))\s*(mes(?:es)?|anos?)\b", plano, re.IGNORECASE)
    if not m:
        return None
    n = int(m.group(1) or m.group(2))
    return n * 12 if m.group(3).lower().startswith("ano") else n


def leer_contrato(texto: str) -> ContratoLeido:
    plano = _sin_tildes(texto)
    unido = re.sub(r"\s+", " ", plano)
    c = ContratoLeido(es_tdr=bool(re.search(r"TERMINOS\s+DE\s+REFERENCIA", plano[:1500], re.I)))
    m = None if c.es_tdr else re.search(r"ORDEN\s+DE\s+COMPRA\s*(?:N(?:RO|O|°|º)?\.?\s*)?:?\s*\(?\s*([A-Z]{2,}(?:-[A-Z0-9]+)+)", plano, re.I) \
        or re.search(r"CONTRATO\s+N(?:RO|O|°|º)?\.?\s*:?\s*([A-Z]{2,}(?:-[A-Z0-9]+)+)", plano, re.I)
    if m:
        c.codigo = m.group(1).upper()
    m = None if c.es_tdr else re.search(r"PROVEEDOR\s*:?\s*(.{3,80}?)\s*(?:PROFORMA|RUC\b|TEL[EÉ]FONO|$)", plano, re.I | re.DOTALL)
    if m:
        c.proveedor = re.sub(r"\s+", " ", m.group(1)).strip(" .,:")
    m = re.search(r"DE\s+LOS\s+" + _KM + r"\s+(?:HASTA|A)\s+LOS\s+" + _KM, unido, re.I) \
        or re.search(r"\bde\s+" + _KM + r"\s+a\s+" + _KM + r"\s*km", unido, re.I)
    if m:
        c.km_desde, c.km_hasta = _km(m.group(1)), _km(m.group(2))
    m = None if c.es_tdr else re.search(r"hasta\s+el\s+(\d{1,2})\s+de\s+([a-z]+)\s+de(?:l)?\s+(\d{4})", unido, re.I)
    if m and m.group(2).lower() in MESES:
        c.fecha_fin = date(int(m.group(3)), MESES[m.group(2).lower()], int(m.group(1)))
    for clave, palabra in (("repuesto", "repuesto"), ("lubricante", "lubricante"), ("mano_obra", "mano de obra")):
        meses = _meses_de(unido, palabra)
        if meses:
            c.meses[clave] = meses
    c.faltantes = _faltantes(c)
    return c


def _faltantes(c: ContratoLeido) -> list[str]:
    return [nombre for nombre, valor in (("código", c.codigo), ("proveedor", c.proveedor), ("rango de km", c.km_desde),
                          ("fecha de fin", c.fecha_fin), ("garantía de repuestos", c.meses.get("repuesto")),
                          ("garantía de lubricantes", c.meses.get("lubricante")),
                          ("garantía de mano de obra", c.meses.get("mano_obra"))) if not valor]


def combinar(leidos: list[ContratoLeido]) -> ContratoLeido:
    """Orden de compra primero; el TDR (u otro documento) solo completa lo que falta."""
    leidos = sorted(leidos, key=lambda c: c.es_tdr)
    r = ContratoLeido()
    for c in leidos:
        for campo in ("codigo", "proveedor", "fecha_fin"):
            if not getattr(r, campo) and not c.es_tdr:
                setattr(r, campo, getattr(c, campo))
        if r.km_desde is None and c.km_desde is not None:
            r.km_desde, r.km_hasta = c.km_desde, c.km_hasta
        for k, v in c.meses.items():
            r.meses.setdefault(k, v)
    r.faltantes = _faltantes(r)
    return r
