"""Garantías técnicas de los mantenimientos y garantía de fábrica (F0 §5.2 y §5.4).

Las garantías técnicas son datos del contrato y corren desde la fecha del acta (por ejemplo:
repuestos y lubricantes 12 meses, mano de obra 6 meses). Una garantía está vigente hasta el día
`hasta` inclusive.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from bitacora.dominio.modelos import (Contrato, Garantia, GarantiaFabrica, ItemMantenimiento,
                                      Mantenimiento, TipoMantenimiento, Vehiculo)
from bitacora.reglas.comun import AVISO, CRITICO, INFO, Alerta, ffecha, fkm, palabras, sumar_meses

PENDIENTE, VIGENTE, POR_VENCER, VENCIDA = "pendiente_acta", "vigente", "por_vencer", "vencida"
NOMBRES = {"mano_obra": "mano de obra", "repuesto": "repuestos", "lubricante": "lubricantes", "otro": "otros"}


def nombres(categorias) -> str:
    return ", ".join(NOMBRES.get(_cat(c), _cat(c)) for c in categorias)
DIAS_AVISO = 30


def hasta(g: Garantia) -> date | None:
    if g.hasta_fijo:
        return g.hasta_fijo
    return sumar_meses(g.desde, g.meses) if g.desde else None


def estado(g: Garantia, hoy: date, dias_aviso: int = DIAS_AVISO) -> str:
    h = hasta(g)
    if h is None:
        return PENDIENTE
    if hoy > h:
        return VENCIDA
    if hoy < g.desde:
        return VIGENTE  # el acta es posterior a `hoy`: aún no corre, pero no está vencida
    return POR_VENCER if (h - hoy).days <= dias_aviso else VIGENTE


def vigente_en(g: Garantia, dia: date) -> bool:
    h = hasta(g)
    return h is not None and g.desde <= dia <= h


def garantias_desde_contrato(contrato: Contrato, items: list[ItemMantenimiento],
                             desde: date) -> list[Garantia]:
    """Crea las garantías del mantenimiento según los términos del contrato, solo para las categorías
    que el mantenimiento tiene (un chequeo solo de mano de obra no genera garantía de repuestos). `desde`
    es la fecha de ejecución (como el acta firmada)."""
    presentes = {_cat(i.categoria) for i in items}
    nuevas = []
    for t in contrato.garantias or []:
        cubre = [c for c in t.get("cubre", []) if c in presentes]
        if cubre:
            nuevas.append(Garantia(cubre=cubre, meses=int(t["meses"]), tipo=t.get("tipo", "Técnica"),
                                   desde=desde))
    return nuevas


def _cat(c) -> str:
    return c.value if hasattr(c, "value") else str(c)


@dataclass
class PosibleReclamo:
    garantia: Garantia
    mantenimiento: Mantenimiento          # el que dio la garantía
    categorias: list[str]
    coincidencias: list[str] = field(default_factory=list)  # palabras comunes en las descripciones

    def alerta(self, correctivo: Mantenimiento) -> Alerta:
        m, g = self.mantenimiento, self.garantia
        acta = next((r.numero for r in m.respaldos if r.tipo == "acta" and r.numero), "")
        extra = f" Coinciden: {', '.join(self.coincidencias)}." if self.coincidencias else ""
        return Alerta(CRITICO if self.coincidencias else AVISO, "posible_reclamo_garantia",
                      f"Posible reclamo de garantía: {correctivo.nombre or 'el correctivo'} del "
                      f"{ffecha(correctivo.fecha_ejecucion)} cae dentro de la garantía de "
                      f"{nombres(self.categorias)} ({g.meses} meses, hasta {ffecha(hasta(g))}) de "
                      f"{m.nombre or 'un mantenimiento'}" + (f", acta {acta}" if acta else "") + f".{extra}",
                      {"garantia_id": g.id, "mantenimiento_id": m.id, "correctivo_id": correctivo.id})


def posibles_reclamos(correctivo: Mantenimiento, items_correctivo: list[ItemMantenimiento],
                      anteriores: list[Mantenimiento]) -> list[PosibleReclamo]:
    """Garantías vigentes en la fecha del correctivo que cubren alguna de sus categorías.
    Cuenta como correctivo un mantenimiento correctivo o de siniestro, o los ítems marcados `correctivo`
    dentro de cualquier mantenimiento. Primero las que comparten palabras en la descripción."""
    if correctivo.tipo not in (TipoMantenimiento.correctivo, TipoMantenimiento.siniestro):
        items_correctivo = [i for i in items_correctivo if i.correctivo]
    if not items_correctivo:
        return []
    cats = {_cat(i.categoria) for i in items_correctivo}
    pal_correctivo = set().union(*(palabras(i.descripcion) for i in items_correctivo)) if items_correctivo else set()
    dia = correctivo.fecha_ejecucion
    salida = []
    for m in anteriores:
        if m.anulado or m is correctivo or (m.id is not None and m.id == correctivo.id):
            continue
        for g in m.garantias:
            comunes_cat = sorted(cats & set(g.cubre))
            if not comunes_cat or not vigente_en(g, dia):
                continue
            pal_m = set().union(*(palabras(i.descripcion) for i in m.items
                                  if _cat(i.categoria) in g.cubre)) if m.items else set()
            salida.append(PosibleReclamo(g, m, comunes_cat, sorted(pal_correctivo & pal_m)))
    salida.sort(key=lambda r: (not r.coincidencias, r.mantenimiento.fecha_ejecucion))
    return salida


def alertas_garantias(garantias: list[Garantia], hoy: date) -> list[Alerta]:
    out = []
    for g in garantias:
        est = estado(g, hoy)
        nombre = g.mantenimiento.nombre if g.mantenimiento else "mantenimiento"
        if est == POR_VENCER:
            out.append(Alerta(AVISO, "garantia_por_vencer",
                              f"La garantía de {nombres(g.cubre)} de {nombre} vence el {ffecha(hasta(g))}.",
                              {"garantia_id": g.id}))
        elif est == PENDIENTE:
            out.append(Alerta(INFO, "garantia_sin_acta",
                              f"{nombre}: falta la fecha del acta para calcular la garantía de {nombres(g.cubre)}.",
                              {"garantia_id": g.id}))
    return out


# --- Garantía de fábrica -------------------------------------------------------------------------

@dataclass
class EstadoFabrica:
    garantia: GarantiaFabrica
    hasta_fecha: date | None
    estado: str


def estado_fabrica(gf: GarantiaFabrica, hoy: date, km_actual: int, aviso_km: int = 1000,
                   dias_aviso: int = DIAS_AVISO) -> EstadoFabrica:
    """Vigente mientras no se cumpla ni el plazo ni el kilometraje (lo que ocurra primero)."""
    h = sumar_meses(gf.desde, gf.meses) if gf.meses else None
    if (h and hoy > h) or (gf.km_hasta is not None and km_actual > gf.km_hasta):
        est = VENCIDA
    elif ((h and (h - hoy).days <= dias_aviso)
          or (gf.km_hasta is not None and gf.km_hasta - km_actual <= aviso_km)):
        est = POR_VENCER
    else:
        est = VIGENTE
    return EstadoFabrica(gf, h, est)


def fabrica_vigente_en(gf: GarantiaFabrica, dia: date, km: int | None) -> bool:
    h = sumar_meses(gf.desde, gf.meses) if gf.meses else None
    if dia < gf.desde or (h and dia > h):
        return False
    return not (gf.km_hasta is not None and km is not None and km > gf.km_hasta)


def alertas_fabrica(ef: EstadoFabrica) -> list[Alerta]:
    gf = ef.garantia
    if ef.estado != POR_VENCER:
        return []
    limites = []
    if ef.hasta_fecha:
        limites.append(ffecha(ef.hasta_fecha))
    if gf.km_hasta is not None:
        limites.append(fkm(gf.km_hasta))
    return [Alerta(AVISO, "fabrica_por_vencer",
                   f"{gf.descripcion} por vencer (límite: {' o '.join(limites)}).", {"garantia_fabrica_id": gf.id})]


def alertas_mantenimiento_fabrica(m: Mantenimiento, vehiculo: Vehiculo,
                                  fabricas: list[GarantiaFabrica]) -> list[Alerta]:
    """Riesgos para la garantía de fábrica: taller no autorizado o preventivo muy atrasado."""
    if m.anulado:
        return []
    vigentes = [gf for gf in fabricas if fabrica_vigente_en(gf, m.fecha_ejecucion, m.km_ingreso)]
    if not vigentes:
        return []
    out = []
    nombre = m.nombre or "Mantenimiento"
    if not m.taller_autorizado and any(gf.requiere_taller_autorizado for gf in vigentes):
        out.append(Alerta(CRITICO, "fabrica_taller_no_autorizado",
                          f"{nombre} del {ffecha(m.fecha_ejecucion)} se hizo en un taller no autorizado "
                          "con la garantía de fábrica vigente: podría perderse.", {"mantenimiento_id": m.id}))
    if (m.tipo == TipoMantenimiento.preventivo and m.km_programado is not None and m.km_ingreso is not None
            and m.km_ingreso - m.km_programado > vehiculo.tolerancia_atraso_km):
        out.append(Alerta(AVISO, "fabrica_atraso",
                          f"{nombre} se hizo con {fkm(m.km_ingreso - m.km_programado)} de atraso "
                          f"(tolerancia {fkm(vehiculo.tolerancia_atraso_km)}) con la garantía de fábrica vigente.",
                          {"mantenimiento_id": m.id}))
    return out

