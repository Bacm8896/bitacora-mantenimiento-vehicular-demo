"""Gasolina pagada por caja chica: gasto y rendimiento aproximado (F0 §3.4). Solo informa, no bloquea."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from bitacora.dominio.modelos import CargaCombustible


def galones(c: CargaCombustible) -> Decimal:
    try:
        return Decimal(str(c.galones).replace(",", "."))
    except InvalidOperation:
        return Decimal(0)


@dataclass
class Rendimiento:
    carga: CargaCombustible
    km_recorridos: int
    km_por_galon: Decimal


def rendimientos(cargas: list[CargaCombustible]) -> list[Rendimiento]:
    """Km por galón entre cargas consecutivas con km registrado (supone tanque lleno en cada carga:
    es una referencia para detectar consumos raros, no una medición exacta)."""
    serie = sorted((c for c in cargas if not c.anulado and c.km is not None and galones(c) > 0),
                   key=lambda c: (c.fecha, c.km))
    out = []
    for a, b in zip(serie, serie[1:]):
        km = b.km - a.km
        if km > 0:
            out.append(Rendimiento(b, km, (Decimal(km) / galones(b)).quantize(Decimal("0.1"))))
    return out
