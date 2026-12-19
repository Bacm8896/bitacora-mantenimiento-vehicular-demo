"""Uso diario en bloque y resumen del mes (F0 §3.3): marcar de una vez los días sin uso (fines de semana,
feriados) y ver qué días faltan por registrar."""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlmodel import Session, select

from bitacora import servicios as sv
from bitacora.dominio.modelos import CargaCombustible, Conductor, UsoDiario
from bitacora.reglas.combustible import galones

USADO, SIN_USO, SIN_REGISTRO = "usado", "sin_uso", "sin_registro"


def dias(desde: date, hasta: date) -> list[date]:
    return [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]


def fines_de_semana(desde: date, hasta: date) -> list[date]:
    return [d for d in dias(desde, hasta) if d.weekday() >= 5]


def dias_sin_registro(s: Session, vehiculo_id: int, desde: date, hasta: date) -> list[date]:
    registrados = {u.fecha for u in sv.usos_de(s, vehiculo_id)}
    return [d for d in dias(desde, hasta) if d not in registrados]


def marcar_sin_uso(s: Session, vehiculo_id: int, fechas: list[date]) -> int:
    """Marca «no se usó» los días indicados que aún no tienen registro (los ya registrados no se tocan).
    Devuelve cuántos días se marcaron."""
    pendientes = set(dias_sin_registro(s, vehiculo_id, min(fechas), max(fechas))) if fechas else set()
    n = 0
    for f in sorted(set(fechas) & pendientes):
        sv.registrar_uso(s, vehiculo_id, f, usado=False)
        n += 1
    return n


@dataclass
class FilaDia:
    fecha: date
    estado: str
    km_inicio: int | None = None
    km_fin: int | None = None
    conductor: str = ""
    observacion: str = ""

    @property
    def recorrido(self) -> int:
        return (self.km_fin - self.km_inicio) if self.estado == USADO else 0


@dataclass
class ResumenMes:
    anio: int
    mes: int
    filas: list[FilaDia]
    cargas: list[CargaCombustible] = field(default_factory=list)

    @property
    def km_recorridos(self) -> int:
        return sum(f.recorrido for f in self.filas)

    @property
    def dias_usados(self) -> int:
        return sum(f.estado == USADO for f in self.filas)

    @property
    def dias_sin_registro(self) -> list[date]:
        return [f.fecha for f in self.filas if f.estado == SIN_REGISTRO]

    @property
    def gasolina_c(self) -> int:
        return sum(c.valor_c for c in self.cargas)

    @property
    def galones(self) -> Decimal:
        return sum((galones(c) for c in self.cargas), Decimal(0))

    @property
    def km_por_galon(self) -> Decimal | None:
        """Referencia del mes: km recorridos / galones cargados."""
        return (Decimal(self.km_recorridos) / self.galones).quantize(Decimal("0.1")) if self.galones else None


def resumen_mes(s: Session, vehiculo_id: int, anio: int, mes: int) -> ResumenMes:
    desde = date(anio, mes, 1)
    hasta = date(anio, mes, calendar.monthrange(anio, mes)[1])
    usos = {u.fecha: u for u in s.exec(select(UsoDiario).where(UsoDiario.vehiculo_id == vehiculo_id,
                                                                 UsoDiario.fecha >= desde, UsoDiario.fecha <= hasta))}
    nombres = {c.id: c.nombres for c in s.exec(select(Conductor))}
    filas = []
    for d in dias(desde, hasta):
        u = usos.get(d)
        if u is None:
            filas.append(FilaDia(d, SIN_REGISTRO))
        elif not u.usado:
            filas.append(FilaDia(d, SIN_USO, observacion=u.observacion))
        else:
            filas.append(FilaDia(d, USADO, u.km_inicio, u.km_fin, nombres.get(u.conductor_id, ""), u.observacion))
    cargas = list(s.exec(select(CargaCombustible).where(
        CargaCombustible.vehiculo_id == vehiculo_id, CargaCombustible.anulado == False,  # noqa: E712
        CargaCombustible.fecha >= desde, CargaCombustible.fecha <= hasta).order_by(CargaCombustible.fecha)))
    return ResumenMes(anio, mes, filas, cargas)
