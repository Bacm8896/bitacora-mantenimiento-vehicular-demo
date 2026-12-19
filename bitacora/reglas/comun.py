"""Piezas compartidas por las reglas: alertas, fechas y formato."""
from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

CRITICO = "critico"
AVISO = "aviso"
INFO = "info"
_ORDEN_NIVEL = {CRITICO: 0, AVISO: 1, INFO: 2}


@dataclass(frozen=True)
class Alerta:
    nivel: str          # critico / aviso / info
    tipo: str           # clave estable, p. ej. "km_sin_registrar"
    mensaje: str
    ref: dict = field(default_factory=dict, compare=False, hash=False)


def ordenar(alertas: list[Alerta]) -> list[Alerta]:
    return sorted(alertas, key=lambda a: _ORDEN_NIVEL.get(a.nivel, 9))


def sumar_meses(desde: date, meses: int) -> date:
    """Misma fecha `meses` después; si ese mes no tiene el día, el último día del mes (31/01 + 1 → 28/02)."""
    total = desde.month - 1 + meses
    anio, mes = desde.year + total // 12, total % 12 + 1
    return date(anio, mes, min(desde.day, calendar.monthrange(anio, mes)[1]))


def fkm(km: int | None) -> str:
    return "—" if km is None else f"{km:,} km".replace(",", ".")


def ffecha(f: date | None) -> str:
    return "—" if f is None else f.strftime("%d/%m/%Y")


_VACIAS = {"para", "con", "sin", "del", "los", "las", "una", "uno", "por", "cambio", "revision",
           "chequeo", "mantenimiento", "servicio", "trabajo", "puntos", "inspeccion"}


def palabras(texto: str) -> set[str]:
    """Palabras significativas (sin tildes, minúsculas, 4+ letras) para comparar descripciones."""
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {p for p in re.findall(r"[a-z]{4,}", t) if p not in _VACIAS}
