"""Plan de mantenimiento preventivo (cada `intervalo_km`) y cobertura de contratos (F0 §5.1 y §5.5)."""
from __future__ import annotations

from dataclasses import dataclass

from bitacora.dominio.modelos import Contrato, Mantenimiento, TipoMantenimiento, Vehiculo
from bitacora.reglas.comun import AVISO, CRITICO, INFO, Alerta, fkm

AL_DIA, PROXIMO, VENCIDO = "al_dia", "proximo", "vencido"


@dataclass
class EstadoPlan:
    ultimo: Mantenimiento | None
    km_proximo: int
    km_actual: int
    estado: str

    @property
    def faltan_km(self) -> int:
        return self.km_proximo - self.km_actual


def _hito(m: Mantenimiento) -> int | None:
    return m.km_programado if m.km_programado is not None else m.km_ingreso


def ultimo_preventivo(mantenimientos: list[Mantenimiento]) -> Mantenimiento | None:
    prev = [m for m in mantenimientos
            if not m.anulado and m.tipo == TipoMantenimiento.preventivo and _hito(m) is not None]
    return max(prev, key=lambda m: (_hito(m), m.fecha_ejecucion), default=None)


def estado_plan(vehiculo: Vehiculo, mantenimientos: list[Mantenimiento], km_actual: int) -> EstadoPlan:
    ultimo = ultimo_preventivo(mantenimientos)
    intervalo = vehiculo.intervalo_km
    if ultimo is not None:
        proximo = _hito(ultimo) + intervalo
    else:
        proximo = (vehiculo.km_inicial // intervalo + 1) * intervalo
    if km_actual > proximo:
        estado = VENCIDO
    elif proximo - km_actual <= vehiculo.aviso_km:
        estado = PROXIMO
    else:
        estado = AL_DIA
    return EstadoPlan(ultimo, proximo, km_actual, estado)


def alertas_plan(ep: EstadoPlan, contratos: list[Contrato] | None = None) -> list[Alerta]:
    """Mantenimiento por llegar (faltan `aviso_km` o menos) o pasado. Indica con qué taller y OC tramitar el turno."""
    c = contrato_que_cubre(ep.km_proximo, contratos or [])
    con = f" con {c.proveedor} (OC {c.codigo})" if c and c.proveedor else f" (OC {c.codigo})" if c else ""
    if ep.estado == VENCIDO:
        return [Alerta(CRITICO, "mantenimiento_vencido",
                       f"Mantenimiento de {fkm(ep.km_proximo)} vencido: el vehículo ya tiene {fkm(ep.km_actual)} "
                       f"({fkm(-ep.faltan_km)} de atraso). Tramite el turno en el taller{con} cuanto antes.",
                       {"km_proximo": ep.km_proximo})]
    if ep.estado == PROXIMO:
        return [Alerta(AVISO, "mantenimiento_proximo",
                       f"Cerca del mantenimiento de {fkm(ep.km_proximo)}: faltan {fkm(ep.faltan_km)}. "
                       f"Tramite el turno en el taller{con}.",
                       {"km_proximo": ep.km_proximo})]
    return []


def contrato_que_cubre(km: int, contratos: list[Contrato]) -> Contrato | None:
    for c in contratos:
        if c.km_desde is not None and c.km_hasta is not None and c.km_desde <= km <= c.km_hasta:
            return c
    return None


def alertas_contrato(km_proximo: int, contratos: list[Contrato]) -> list[Alerta]:
    """Avisa si el próximo preventivo no está cubierto por ningún contrato (hay que contratar)."""
    if contrato_que_cubre(km_proximo, contratos):
        return []
    con_rango = [c for c in contratos if c.km_hasta is not None]
    detalle = ""
    if con_rango:
        ultimo = max(con_rango, key=lambda c: c.km_hasta)
        detalle = f" El contrato {ultimo.codigo} cubre hasta {fkm(ultimo.km_hasta)}."
    return [Alerta(AVISO, "sin_contrato",
                   f"Ningún contrato cubre el mantenimiento de {fkm(km_proximo)}.{detalle} "
                   "Hay que iniciar una nueva contratación.", {"km_proximo": km_proximo})]


def alertas_rango_contrato(m: Mantenimiento, contrato: Contrato | None) -> list[Alerta]:
    """Un preventivo registrado en un contrato cuyo rango de km no lo incluye."""
    hito = _hito(m)
    if (contrato is None or m.tipo != TipoMantenimiento.preventivo or hito is None
            or contrato.km_desde is None or contrato.km_hasta is None):
        return []
    if contrato.km_desde <= hito <= contrato.km_hasta:
        return []
    return [Alerta(INFO, "fuera_de_rango_contrato",
                   f"{m.nombre or 'Mantenimiento'} ({fkm(hito)}) está fuera del rango del contrato "
                   f"{contrato.codigo} ({fkm(contrato.km_desde)} a {fkm(contrato.km_hasta)}).",
                   {"mantenimiento_id": m.id})]
