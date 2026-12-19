"""Reglas del kilometraje: el odómetro no retrocede y los huecos quedan a la vista (F0 §5.3)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from bitacora.dominio.modelos import Mantenimiento, UsoDiario, Vehiculo
from bitacora.reglas.comun import AVISO, Alerta, ffecha, fkm

KM_DIA_MAXIMO = 1500   # más que esto en un día es casi seguro un error de digitación


@dataclass
class Resultado:
    errores: list[str] = field(default_factory=list)   # impiden guardar
    avisos: list[Alerta] = field(default_factory=list) # se guardan, pero quedan visibles

    @property
    def ok(self) -> bool:
        return not self.errores


def _usados(usos: list[UsoDiario], excepto: date | None = None) -> list[UsoDiario]:
    return sorted((u for u in usos if u.usado and u.fecha != excepto and u.km_fin is not None),
                  key=lambda u: u.fecha)


def validar_uso(nuevo: UsoDiario, usos: list[UsoDiario], tolerancia_km: int = 0) -> Resultado:
    """Valida un día contra los ya registrados del mismo vehículo (`usos` puede incluir el mismo día:
    se ignora, para permitir correcciones)."""
    r = Resultado()
    if not nuevo.usado:
        if nuevo.km_inicio is not None or nuevo.km_fin is not None:
            r.errores.append("Un día sin uso no lleva kilometraje.")
        return r
    if nuevo.km_inicio is None or nuevo.km_fin is None:
        r.errores.append("Si el vehículo se usó, indique el km de inicio y el de fin.")
        return r
    if nuevo.km_inicio < 0 or nuevo.km_fin < 0:
        r.errores.append("El kilometraje no puede ser negativo.")
        return r
    if nuevo.km_fin < nuevo.km_inicio:
        r.errores.append(f"El km de fin ({fkm(nuevo.km_fin)}) es menor que el de inicio ({fkm(nuevo.km_inicio)}).")
        return r

    otros = _usados(usos, excepto=nuevo.fecha)
    antes = [u for u in otros if u.fecha < nuevo.fecha]
    despues = [u for u in otros if u.fecha > nuevo.fecha]
    if antes:
        prev = antes[-1]
        if nuevo.km_inicio < prev.km_fin - tolerancia_km:
            r.errores.append(f"El km de inicio ({fkm(nuevo.km_inicio)}) es menor que el km de fin del "
                             f"{ffecha(prev.fecha)} ({fkm(prev.km_fin)}): el odómetro no retrocede.")
        elif nuevo.km_inicio > prev.km_fin + tolerancia_km:
            r.avisos.append(_hueco(prev, nuevo))
    if despues:
        sig = despues[0]
        if sig.km_inicio is not None and nuevo.km_fin > sig.km_inicio + tolerancia_km:
            r.errores.append(f"El km de fin ({fkm(nuevo.km_fin)}) supera el km de inicio del "
                             f"{ffecha(sig.fecha)} ({fkm(sig.km_inicio)}): el odómetro no retrocede.")
        elif sig.km_inicio is not None and sig.km_inicio > nuevo.km_fin + tolerancia_km:
            r.avisos.append(_hueco(nuevo, sig))
    if nuevo.km_fin - nuevo.km_inicio > KM_DIA_MAXIMO:
        r.avisos.append(Alerta(AVISO, "km_dia_alto",
                               f"{ffecha(nuevo.fecha)}: {fkm(nuevo.km_fin - nuevo.km_inicio)} en un día. "
                               "Revise que no sea un error de digitación.", {"fecha": nuevo.fecha}))
    return r


def _hueco(a: UsoDiario, b: UsoDiario) -> Alerta:
    return Alerta(AVISO, "km_sin_registrar",
                  f"{fkm(b.km_inicio - a.km_fin)} sin registrar entre el {ffecha(a.fecha)} "
                  f"(fin {fkm(a.km_fin)}) y el {ffecha(b.fecha)} (inicio {fkm(b.km_inicio)}).",
                  {"desde": a.fecha, "hasta": b.fecha, "km": b.km_inicio - a.km_fin})


def huecos(usos: list[UsoDiario], tolerancia_km: int = 0) -> list[Alerta]:
    """Todos los tramos de km sin registrar de la serie."""
    serie = _usados(usos)
    return [_hueco(a, b) for a, b in zip(serie, serie[1:])
            if b.km_inicio is not None and b.km_inicio > a.km_fin + tolerancia_km]


def km_actual(vehiculo: Vehiculo, usos: list[UsoDiario], mantenimientos: list[Mantenimiento]) -> int:
    """Mayor lectura conocida del odómetro."""
    lecturas = [vehiculo.km_inicial]
    lecturas += [u.km_fin for u in usos if u.usado and u.km_fin is not None]
    lecturas += [m.km_ingreso for m in mantenimientos if not m.anulado and m.km_ingreso is not None]
    return max(lecturas)


def validar_km_mantenimiento(m: Mantenimiento, usos: list[UsoDiario], tolerancia_km: int = 50) -> list[Alerta]:
    """El km de ingreso al taller debe cuadrar con el uso diario alrededor de la fecha de ejecución."""
    if m.km_ingreso is None:
        return []
    serie = _usados(usos)
    previos = [u for u in serie if u.fecha < m.fecha_ejecucion]
    mismos = [u for u in serie if u.fecha == m.fecha_ejecucion]
    siguientes = [u for u in serie if u.fecha > m.fecha_ejecucion]
    minimo = previos[-1].km_fin if previos else None
    maximo = siguientes[0].km_inicio if siguientes else None
    if mismos:
        minimo, maximo = mismos[0].km_inicio, mismos[0].km_fin
    fuera = ((minimo is not None and m.km_ingreso < minimo - tolerancia_km)
             or (maximo is not None and m.km_ingreso > maximo + tolerancia_km))
    if not fuera:
        return []
    return [Alerta(AVISO, "km_mantenimiento_no_cuadra",
                   f"{m.nombre or 'Mantenimiento'} del {ffecha(m.fecha_ejecucion)}: el km de ingreso "
                   f"({fkm(m.km_ingreso)}) no cuadra con el uso diario (entre {fkm(minimo)} y {fkm(maximo)}).",
                   {"mantenimiento_id": m.id})]
