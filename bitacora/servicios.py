"""Operaciones sobre la base: registrar, corregir y anular (dejando `Evento`), y el estado del vehículo.

Las reglas puras viven en `bitacora.reglas`; aquí solo se leen y guardan datos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field as PField
from sqlmodel import Session, select

from bitacora.dominio.modelos import (Ajuste, CargaCombustible, Categoria, Conductor, Contrato, DocumentoVehiculo,
                                      Evento, Garantia, GarantiaFabrica, ItemMantenimiento, Mantenimiento,
                                      Origen, Respaldo, TipoMantenimiento, UsoDiario, Vehiculo)
from bitacora.reglas import garantias as rg
from bitacora.reglas import km as rkm
from bitacora.reglas import plan as rplan
from bitacora.reglas.comun import Alerta, ffecha, fkm, ordenar
from bitacora.reglas.vencimientos import alertas_documentos

DIAS_RECLAMO_VISIBLE = 60   # el aviso de posible reclamo se muestra en el inicio durante estos días


class ErrorValidacion(ValueError):
    def __init__(self, errores: list[str]):
        super().__init__("; ".join(errores))
        self.errores = errores


def _a_json(v):
    """Fechas a texto, también dentro de dicts y listas (p. ej. «antes» de una corrección)."""
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _a_json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_a_json(x) for x in v]
    return v


def _evento(s: Session, entidad: str, entidad_id: int | None, accion: str, **detalle) -> None:
    s.add(Evento(entidad=entidad, entidad_id=entidad_id, accion=accion, detalle=_a_json(detalle)))


def _vehiculo(s: Session, vehiculo_id: int) -> Vehiculo:
    v = s.get(Vehiculo, vehiculo_id)
    if v is None:
        raise ErrorValidacion([f"No existe el vehículo {vehiculo_id}."])
    return v


# --- Ajustes -----------------------------------------------------------------------------------

FIRMAS_VACIAS = {"unidad": "Gestión Interna Administrativa",
                 "elabora_nombre": "", "elabora_cargo": "Administrador de la Orden de Compra",
                 "revisa_nombre": "", "revisa_cargo": ""}


def firmas(s: Session) -> dict:
    a = s.get(Ajuste, "firmas")
    return {**FIRMAS_VACIAS, **(a.valor if a else {})}


def guardar_firmas(s: Session, valores: dict) -> dict:
    nuevas = {k: str(valores.get(k, v)).strip() for k, v in FIRMAS_VACIAS.items()}
    a = s.get(Ajuste, "firmas") or Ajuste(clave="firmas")
    a.valor = nuevas
    s.add(a)
    s.commit()
    return nuevas


# --- Catálogos ----------------------------------------------------------------------------------

def crear_vehiculo(s: Session, placa: str, **datos) -> Vehiculo:
    placa = placa.strip().upper()
    if s.exec(select(Vehiculo).where(Vehiculo.placa == placa)).first():
        raise ErrorValidacion([f"Ya existe un vehículo con placa {placa}."])
    v = Vehiculo(placa=placa, **datos)
    s.add(v)
    s.flush()
    _evento(s, "vehiculo", v.id, "crear", placa=placa)
    s.commit()
    return v


CAMPOS_VEHICULO = {"marca", "modelo", "anio", "chasis", "motor", "fecha_adquisicion", "km_inicial",
                   "intervalo_km", "aviso_km", "tolerancia_atraso_km", "estado"}


def actualizar_vehiculo(s: Session, vehiculo_id: int, cambios: dict) -> Vehiculo:
    v = _vehiculo(s, vehiculo_id)
    desconocidos = set(cambios) - CAMPOS_VEHICULO
    if desconocidos:
        raise ErrorValidacion([f"Campos no editables: {', '.join(sorted(desconocidos))}"])
    errores = []
    for k in ("intervalo_km",):
        if k in cambios and (cambios[k] or 0) <= 0:
            errores.append("El intervalo de mantenimiento debe ser mayor que cero.")
    for k in ("km_inicial", "aviso_km", "tolerancia_atraso_km"):
        if k in cambios and (cambios[k] or 0) < 0:
            errores.append("Los kilómetros no pueden ser negativos.")
    if errores:
        raise ErrorValidacion(errores)
    antes = {k: getattr(v, k) for k in cambios if getattr(v, k) != cambios[k]}
    if not antes:
        return v
    for k, valor in cambios.items():
        setattr(v, k, valor)
    s.add(v)
    _evento(s, "vehiculo", v.id, "corregir", antes=antes)
    s.commit()
    return v


def crear_conductor(s: Session, nombres: str) -> Conductor:
    if not nombres.strip():
        raise ErrorValidacion(["Escriba el nombre del conductor."])
    c = Conductor(nombres=nombres.strip())
    s.add(c)
    s.commit()
    return c


def conductores(s: Session, solo_activos: bool = True) -> list[Conductor]:
    q = select(Conductor).order_by(Conductor.nombres)
    if solo_activos:
        q = q.where(Conductor.activo == True)  # noqa: E712
    return list(s.exec(q))


def actualizar_conductor(s: Session, conductor_id: int, nombres: str, activo: bool = True) -> Conductor:
    c = s.get(Conductor, conductor_id)
    if c is None:
        raise ErrorValidacion([f"No existe el conductor {conductor_id}."])
    if not nombres.strip():
        raise ErrorValidacion(["Escriba el nombre del conductor."])
    antes = {"nombres": c.nombres, "activo": c.activo}
    c.nombres, c.activo = nombres.strip(), activo
    s.add(c)
    _evento(s, "conductor", c.id, "corregir", antes=antes)
    s.commit()
    return c


def eliminar_conductor(s: Session, conductor_id: int) -> None:
    """Solo si no figura en el uso diario ni en la gasolina (creado por error); si figura, se desactiva."""
    c = s.get(Conductor, conductor_id)
    if c is None:
        raise ErrorValidacion([f"No existe el conductor {conductor_id}."])
    usos = len(s.exec(select(UsoDiario).where(UsoDiario.conductor_id == conductor_id)).all())
    cargas = len(s.exec(select(CargaCombustible).where(CargaCombustible.conductor_id == conductor_id)).all())
    if usos or cargas:
        raise ErrorValidacion([f"{c.nombres} figura en {usos} día(s) de uso y {cargas} carga(s) de gasolina: no se "
                               "puede eliminar. Desmarque «Activo» para que ya no aparezca en las listas."])
    _evento(s, "conductor", c.id, "eliminar", nombres=c.nombres)
    s.delete(c)
    s.commit()


def activar_conductor(s: Session, conductor_id: int, activo: bool) -> Conductor:
    c = s.get(Conductor, conductor_id)
    if c is None:
        raise ErrorValidacion([f"No existe el conductor {conductor_id}."])
    c.activo = activo
    s.add(c)
    s.commit()
    return c


def _validar_contrato(codigo: str, datos: dict) -> None:
    if not codigo.strip():
        raise ErrorValidacion(["Escriba el código de la orden de compra o contrato."])
    for t in datos.get("garantias", []) or []:
        if not t.get("cubre") or int(t.get("meses", 0)) <= 0:
            raise ErrorValidacion([f"Garantía mal definida en el contrato {codigo}: {t}"])
        malas = set(t["cubre"]) - {c.value for c in Categoria}
        if malas:
            raise ErrorValidacion([f"Categorías desconocidas en la garantía: {', '.join(sorted(malas))}"])
    desde, hasta = datos.get("km_desde"), datos.get("km_hasta")
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorValidacion(["El km inicial del contrato es mayor que el final."])


def registrar_contrato(s: Session, codigo: str, **datos) -> Contrato:
    _validar_contrato(codigo, datos)
    if s.exec(select(Contrato).where(Contrato.codigo == codigo.strip())).first():
        raise ErrorValidacion([f"Ya existe el contrato {codigo.strip()}."])
    c = Contrato(codigo=codigo.strip(), **datos)
    s.add(c)
    s.flush()
    _evento(s, "contrato", c.id, "crear", codigo=c.codigo)
    s.commit()
    return c



def actualizar_contrato(s: Session, contrato_id: int, codigo: str, **datos) -> Contrato:
    """Corrige los datos de un contrato. Los mantenimientos ya registrados conservan sus garantías."""
    c = s.get(Contrato, contrato_id)
    if c is None:
        raise ErrorValidacion([f"No existe el contrato {contrato_id}."])
    _validar_contrato(codigo, datos)
    otro = s.exec(select(Contrato).where(Contrato.codigo == codigo.strip(), Contrato.id != contrato_id)).first()
    if otro:
        raise ErrorValidacion([f"Ya existe el contrato {codigo.strip()}."])
    antes = {"codigo": c.codigo, **{k: getattr(c, k) for k in datos}}
    c.codigo = codigo.strip()
    for k, v in datos.items():
        setattr(c, k, v)
    s.add(c)
    s.flush()
    _evento(s, "contrato", c.id, "corregir", antes=antes)
    s.commit()
    return c


def eliminar_contrato(s: Session, contrato_id: int) -> None:
    """Solo si ningún mantenimiento lo usa (un contrato creado por error); si lo usan, se corrige."""
    c = s.get(Contrato, contrato_id)
    if c is None:
        raise ErrorValidacion([f"No existe el contrato {contrato_id}."])
    usados = s.exec(select(Mantenimiento).where(Mantenimiento.contrato_id == contrato_id)).all()
    if usados:
        raise ErrorValidacion([f"El contrato {c.codigo} tiene {len(usados)} mantenimiento(s) registrado(s): "
                               "no se puede eliminar; corrija sus datos."])
    _evento(s, "contrato", c.id, "eliminar", codigo=c.codigo)
    s.delete(c)
    s.commit()

def registrar_documento(s: Session, vehiculo_id: int, tipo: str, **datos) -> DocumentoVehiculo:
    _vehiculo(s, vehiculo_id)
    d = DocumentoVehiculo(vehiculo_id=vehiculo_id, tipo=tipo, **datos)
    s.add(d)
    s.flush()
    _evento(s, "documento", d.id, "crear", tipo=str(tipo))
    s.commit()
    return d


def registrar_garantia_fabrica(s: Session, vehiculo_id: int, desde: date, **datos) -> GarantiaFabrica:
    _vehiculo(s, vehiculo_id)
    gf = GarantiaFabrica(vehiculo_id=vehiculo_id, desde=desde, **datos)
    if gf.meses is None and gf.km_hasta is None:
        raise ErrorValidacion(["La garantía de fábrica necesita un plazo en meses, un límite de km o ambos."])
    s.add(gf)
    s.flush()
    _evento(s, "garantia_fabrica", gf.id, "crear")
    s.commit()
    return gf


# --- Uso diario y combustible -------------------------------------------------------------------

def usos_de(s: Session, vehiculo_id: int) -> list[UsoDiario]:
    return list(s.exec(select(UsoDiario).where(UsoDiario.vehiculo_id == vehiculo_id).order_by(UsoDiario.fecha)))


def registrar_uso(s: Session, vehiculo_id: int, fecha: date, usado: bool = True, km_inicio: int | None = None,
                  km_fin: int | None = None, conductor_id: int | None = None,
                  observacion: str = "") -> tuple[UsoDiario, list[Alerta]]:
    """Registra (o corrige, si ya existe el día) el uso diario. Devuelve el registro y sus avisos."""
    _vehiculo(s, vehiculo_id)
    usos = usos_de(s, vehiculo_id)
    nuevo = UsoDiario(vehiculo_id=vehiculo_id, fecha=fecha, usado=usado, km_inicio=km_inicio, km_fin=km_fin,
                      conductor_id=conductor_id, observacion=observacion)
    r = rkm.validar_uso(nuevo, usos)
    if not r.ok:
        raise ErrorValidacion(r.errores)
    existente = next((u for u in usos if u.fecha == fecha), None)
    if existente:
        antes = {"usado": existente.usado, "km_inicio": existente.km_inicio, "km_fin": existente.km_fin}
        for k in ("usado", "km_inicio", "km_fin", "conductor_id", "observacion"):
            setattr(existente, k, getattr(nuevo, k))
        nuevo = existente
        s.add(nuevo)
        s.flush()
        _evento(s, "uso_diario", nuevo.id, "corregir", fecha=fecha, antes=antes)
    else:
        s.add(nuevo)
        s.flush()
        _evento(s, "uso_diario", nuevo.id, "crear", fecha=fecha)
    s.commit()
    return nuevo, r.avisos



def lectura_anterior(s: Session, vehiculo_id: int, fecha: date) -> int | None:
    """Última lectura del odómetro antes de `fecha` (el km al terminar el último día usado), o None si es la
    primera: entonces el km de partida lo confirma el usuario (ver `km_partida_sugerido`)."""
    _vehiculo(s, vehiculo_id)
    previos = [u for u in usos_de(s, vehiculo_id) if u.usado and u.km_fin is not None and u.fecha < fecha]
    return previos[-1].km_fin if previos else None


def km_partida_sugerido(s: Session, vehiculo_id: int, fecha: date) -> int:
    """Para la primera lectura: el último km conocido hasta esa fecha (km inicial o de un mantenimiento)."""
    v = _vehiculo(s, vehiculo_id)
    mants = [m.km_ingreso for m in mantenimientos_de(s, vehiculo_id)
             if not m.anulado and m.km_ingreso is not None and m.fecha_ejecucion <= fecha]
    return max([v.km_inicial] + mants)


def registrar_lectura(s: Session, vehiculo_id: int, fecha: date, km: int, conductor_id: int | None = None,
                      observacion: str = "", km_partida: int | None = None) -> tuple[UsoDiario, list[Alerta]]:
    """Registra el km del odómetro al terminar el día (se lee en la tarde o a la mañana siguiente). Los km
    usados se calculan contra la lectura anterior; `km_partida` solo se usa en la primera lectura.
    Si después ya hay un día registrado, su km de partida pasa a ser esta lectura (la cadena no se rompe)."""
    partida = lectura_anterior(s, vehiculo_id, fecha)
    if partida is None:
        partida = km_partida
    if partida is None:
        raise ErrorValidacion(["Es la primera lectura: indique también el km con que empezó el vehículo."])
    usos = usos_de(s, vehiculo_id)
    sig = next((u for u in usos if u.usado and u.km_fin is not None and u.fecha > fecha), None)
    if sig is not None and km > sig.km_fin:
        raise ErrorValidacion([f"El km {fkm(km)} es mayor que la lectura del {ffecha(sig.fecha)} "
                               f"({fkm(sig.km_fin)}): el odómetro no retrocede."])
    if km < partida:
        raise ErrorValidacion([f"El km {fkm(km)} es menor que la lectura anterior ({fkm(partida)}): "
                               "el odómetro no retrocede."])
    if sig is not None and sig.km_inicio != km:
        antes = sig.km_inicio
        sig.km_inicio = km
        s.add(sig)
        s.flush()
        _evento(s, "uso_diario", sig.id, "encadenar", fecha=sig.fecha, antes={"km_inicio": antes})
    try:
        return registrar_uso(s, vehiculo_id, fecha, usado=True, km_inicio=partida, km_fin=km,
                             conductor_id=conductor_id, observacion=observacion)
    except ErrorValidacion:
        s.rollback()                      # deshace también el encadenamiento del día siguiente
        raise

def registrar_carga_combustible(s: Session, vehiculo_id: int, fecha: date, valor_c: int, **datos) -> CargaCombustible:
    _vehiculo(s, vehiculo_id)
    if valor_c <= 0:
        raise ErrorValidacion(["El valor de la carga debe ser mayor que cero."])
    c = CargaCombustible(vehiculo_id=vehiculo_id, fecha=fecha, valor_c=valor_c, **datos)
    s.add(c)
    s.flush()
    _evento(s, "combustible", c.id, "crear", fecha=fecha, valor_c=valor_c)
    s.commit()
    return c


def anular_carga_combustible(s: Session, carga_id: int, motivo: str) -> CargaCombustible:
    c = s.get(CargaCombustible, carga_id)
    if c is None:
        raise ErrorValidacion([f"No existe la carga {carga_id}."])
    if not motivo.strip():
        raise ErrorValidacion(["Indique el motivo de la anulación."])
    c.anulado = True
    s.add(c)
    _evento(s, "combustible", c.id, "anular", motivo=motivo)
    s.commit()
    return c


# --- Mantenimientos -----------------------------------------------------------------------------

class ItemIn(BaseModel):
    descripcion: str
    categoria: Categoria = Categoria.otro
    correctivo: bool = False
    partida: str = ""
    cantidad: str = "1"
    precio_unitario_c: Optional[int] = None
    valor_c: int = 0
    factura: str = ""


class RespaldoIn(BaseModel):
    tipo: str
    numero: str = ""
    fecha: Optional[date] = None
    valor_c: Optional[int] = None
    archivo: str = ""


class GarantiaIn(BaseModel):
    cubre: list[Categoria]
    meses: int = PField(gt=0)
    tipo: str = "Técnica"
    desde: Optional[date] = None      # sin valor: la fecha del acta
    hasta: Optional[date] = None      # el «HASTA» del acta, si se conoce


class MantenimientoIn(BaseModel):
    vehiculo_id: int
    contrato_id: Optional[int] = None
    tipo: TipoMantenimiento = TipoMantenimiento.preventivo
    nombre: str = ""
    km_programado: Optional[int] = None
    km_ingreso: Optional[int] = None
    fecha_ejecucion: date
    fecha_acta: Optional[date] = None
    taller: str = ""
    taller_autorizado: bool = True
    orden_trabajo: str = ""
    total_c: Optional[int] = None          # sin valor: suma de los ítems
    estado_pago: str = ""
    origen: Origen = Origen.manual
    clave_origen: Optional[str] = None
    observacion: str = ""
    items: list[ItemIn] = []
    respaldos: list[RespaldoIn] = []
    garantias: Optional[list[GarantiaIn]] = None   # None: según el contrato; [] : sin garantía


@dataclass
class ResultadoMantenimiento:
    mantenimiento: Mantenimiento
    avisos: list[Alerta] = field(default_factory=list)
    reclamos: list[rg.PosibleReclamo] = field(default_factory=list)


def mantenimientos_de(s: Session, vehiculo_id: int, incluir_anulados: bool = False) -> list[Mantenimiento]:
    q = select(Mantenimiento).where(Mantenimiento.vehiculo_id == vehiculo_id)
    if not incluir_anulados:
        q = q.where(Mantenimiento.anulado == False)  # noqa: E712
    return list(s.exec(q.order_by(Mantenimiento.fecha_ejecucion, Mantenimiento.id)))


def _validar_mantenimiento(d: MantenimientoIn) -> list[str]:
    errores = []
    if d.fecha_acta and d.fecha_acta < d.fecha_ejecucion:
        errores.append("La fecha del acta no puede ser anterior a la de ejecución.")
    for nombre in ("km_programado", "km_ingreso"):
        v = getattr(d, nombre)
        if v is not None and v < 0:
            errores.append("El kilometraje no puede ser negativo.")
    if d.tipo == TipoMantenimiento.preventivo and d.km_programado is None and d.km_ingreso is None:
        errores.append("Un preventivo necesita el km programado (hito del plan) o el km de ingreso.")
    if any(i.valor_c < 0 for i in d.items):
        errores.append("Los valores de los ítems no pueden ser negativos.")
    for g in d.garantias or []:
        if g.desde and g.hasta and g.hasta < g.desde:
            errores.append("En una garantía, la fecha «hasta» es anterior a «desde».")
    return errores


def registrar_mantenimiento(s: Session, d: MantenimientoIn) -> ResultadoMantenimiento:
    vehiculo = _vehiculo(s, d.vehiculo_id)
    errores = _validar_mantenimiento(d)
    contrato = s.get(Contrato, d.contrato_id) if d.contrato_id else None
    if d.contrato_id and contrato is None:
        errores.append(f"No existe el contrato {d.contrato_id}.")
    if d.clave_origen and s.exec(select(Mantenimiento).where(Mantenimiento.clave_origen == d.clave_origen)).first():
        errores.append(f"Ya está registrado ({d.clave_origen}). Para actualizarlo, reimpórtelo.")
    if errores:
        raise ErrorValidacion(errores)

    datos = d.model_dump(exclude={"items", "respaldos", "garantias", "total_c"})
    total = d.total_c if d.total_c is not None else sum(i.valor_c for i in d.items)
    m = Mantenimiento(**datos, total_c=total)
    s.add(m)
    s.flush()
    items = [ItemMantenimiento(mantenimiento_id=m.id, **i.model_dump()) for i in d.items]
    s.add_all(items)
    s.add_all(Respaldo(mantenimiento_id=m.id, **r.model_dump()) for r in d.respaldos)
    if d.garantias is not None:
        nuevas = [Garantia(cubre=[c.value for c in g.cubre], meses=g.meses, tipo=g.tipo,
                           desde=g.desde or d.fecha_ejecucion, hasta_fijo=g.hasta)
                  for g in d.garantias]
    elif contrato is not None:
        nuevas = rg.garantias_desde_contrato(contrato, items, d.fecha_ejecucion)
    else:
        nuevas = []
    for g in nuevas:
        g.mantenimiento_id = m.id
    s.add_all(nuevas)
    s.flush()
    _evento(s, "mantenimiento", m.id, "importar" if d.origen == Origen.gestor else "crear",
            nombre=m.nombre, origen=d.origen.value, clave_origen=d.clave_origen)
    s.commit()
    s.refresh(m)

    avisos = rkm.validar_km_mantenimiento(m, usos_de(s, vehiculo.id))
    avisos += rplan.alertas_rango_contrato(m, contrato)
    avisos += rg.alertas_mantenimiento_fabrica(m, vehiculo, list(vehiculo.garantias_fabrica))
    anteriores = [x for x in mantenimientos_de(s, vehiculo.id) if x.id != m.id]
    reclamos = rg.posibles_reclamos(m, list(m.items), anteriores)
    avisos += [r.alerta(m) for r in reclamos]
    return ResultadoMantenimiento(m, ordenar(avisos), reclamos)


CORREGIBLES = {"tipo", "nombre", "km_programado", "km_ingreso", "fecha_ejecucion", "fecha_acta", "taller",
               "taller_autorizado", "orden_trabajo", "total_c", "estado_pago", "observacion", "contrato_id"}


def corregir_numero_respaldo(s: Session, mantenimiento_id: int, tipo: str, numero: str, motivo: str,
                              guardar: bool = True) -> None:
    """Corrige (o agrega) el número del acta o del informe de un mantenimiento, con constancia.
    Con `guardar=False` no confirma: quien llama guarda todo junto (o deshace todo)."""
    m = s.get(Mantenimiento, mantenimiento_id)
    if m is None or m.anulado or m.origen == Origen.gestor:
        raise ErrorValidacion(["Este mantenimiento no se puede corregir aquí."])
    if not motivo.strip():
        raise ErrorValidacion(["Indique el motivo de la corrección."])
    numero = numero.strip()
    if numero:                           # el número no puede estar en otro mantenimiento
        otro = s.exec(select(Respaldo).join(Mantenimiento).where(
            Respaldo.tipo == tipo, Respaldo.numero == numero, Respaldo.mantenimiento_id != m.id,
            Mantenimiento.anulado == False)).first()  # noqa: E712
        dueño = s.get(Mantenimiento, otro.mantenimiento_id) if otro else None
        if dueño is None and tipo == "acta" and m.origen == Origen.acta:   # clave única, incluso anulados
            dueño = s.exec(select(Mantenimiento).where(Mantenimiento.clave_origen == f"acta:{numero}",
                                                       Mantenimiento.id != m.id)).first()
        if dueño is not None:
            raise ErrorValidacion([f"El número {numero} ya está en otro mantenimiento ({dueño.nombre or 'sin nombre'}, "
                                   f"{ffecha(dueño.fecha_ejecucion)}{', anulado' if dueño.anulado else ''}): "
                                   "revise el número."])
    r = next((x for x in m.respaldos if x.tipo == tipo), None)
    antes = r.numero if r else ""
    if r is None:
        r = Respaldo(mantenimiento_id=m.id, tipo=tipo, fecha=m.fecha_acta)
        m.respaldos.append(r)
    r.numero = numero
    s.add(r)
    s.flush()
    if tipo == "acta" and m.origen == Origen.acta:
        m.clave_origen = f"acta:{r.numero}" if r.numero else None
        s.add(m)
    _evento(s, "mantenimiento", m.id, "corregir", motivo=motivo.strip(), antes={f"numero_{tipo}": antes})
    if guardar:
        s.commit()


def corregir_mantenimiento(s: Session, mantenimiento_id: int, cambios: dict, motivo: str,
                           guardar: bool = True) -> Mantenimiento:
    """Corrige un mantenimiento digitado o cargado de un acta. Los importados del gestor se corrigen
    en el gestor y se reimportan (F0 §5.6). Con `guardar=False` no confirma (ver corregir_numero_respaldo)."""
    m = s.get(Mantenimiento, mantenimiento_id)
    if m is None:
        raise ErrorValidacion([f"No existe el mantenimiento {mantenimiento_id}."])
    if m.origen == Origen.gestor:
        raise ErrorValidacion(["Este mantenimiento viene del Gestor de Pagos: corríjalo allá y reimpórtelo."])
    if m.anulado:
        raise ErrorValidacion(["El mantenimiento está anulado."])
    if not motivo.strip():
        raise ErrorValidacion(["Indique el motivo de la corrección."])
    desconocidos = set(cambios) - CORREGIBLES
    if desconocidos:
        raise ErrorValidacion([f"Campos no corregibles: {', '.join(sorted(desconocidos))}"])
    antes = {k: getattr(m, k) for k in cambios}
    propuesta = MantenimientoIn(**{**m.model_dump(exclude={"id", "anulado", "motivo_anulacion"}), **cambios})
    errores = _validar_mantenimiento(propuesta)
    if errores:
        raise ErrorValidacion(errores)
    for k, v in cambios.items():
        setattr(m, k, getattr(propuesta, k))
    if "fecha_ejecucion" in cambios:
        for g in m.garantias:     # solo las que corrían desde la ejecución (no las de fecha propia del acta)
            if g.desde is None or g.desde == antes["fecha_ejecucion"]:
                g.desde = m.fecha_ejecucion
                s.add(g)
    s.add(m)
    _evento(s, "mantenimiento", m.id, "corregir", motivo=motivo,
            antes={k: (v.value if hasattr(v, "value") else v) for k, v in antes.items()})
    if guardar:
        s.commit()
    return m


def anular_mantenimiento(s: Session, mantenimiento_id: int, motivo: str) -> Mantenimiento:
    m = s.get(Mantenimiento, mantenimiento_id)
    if m is None:
        raise ErrorValidacion([f"No existe el mantenimiento {mantenimiento_id}."])
    if not motivo.strip():
        raise ErrorValidacion(["Indique el motivo de la anulación."])
    m.anulado, m.motivo_anulacion = True, motivo.strip()
    s.add(m)
    _evento(s, "mantenimiento", m.id, "anular", motivo=motivo)
    s.commit()
    return m


# --- Estado del vehículo ------------------------------------------------------------------------

@dataclass
class FilaGarantia:
    garantia: Garantia
    mantenimiento: Mantenimiento
    hasta: date | None
    estado: str


@dataclass
class EstadoVehiculo:
    vehiculo: Vehiculo
    hoy: date
    km_actual: int
    plan: rplan.EstadoPlan
    garantias: list[FilaGarantia]
    fabrica: list[rg.EstadoFabrica]
    alertas: list[Alerta]

    @property
    def garantias_vigentes(self) -> list[FilaGarantia]:
        return [f for f in self.garantias if f.estado in (rg.VIGENTE, rg.POR_VENCER)]


def estado_vehiculo(s: Session, vehiculo_id: int, hoy: date) -> EstadoVehiculo:
    v = _vehiculo(s, vehiculo_id)
    usos = usos_de(s, v.id)
    mants = mantenimientos_de(s, v.id)
    km = rkm.km_actual(v, usos, mants)
    ep = rplan.estado_plan(v, mants, km)
    contratos = list(s.exec(select(Contrato)))

    filas = [FilaGarantia(g, m, rg.hasta(g), rg.estado(g, hoy)) for m in mants for g in m.garantias]
    fabricas = [rg.estado_fabrica(gf, hoy, km, v.aviso_km) for gf in v.garantias_fabrica]

    alertas = rplan.alertas_plan(ep, contratos) + rplan.alertas_contrato(ep.km_proximo, contratos)
    alertas += rkm.huecos(usos)
    alertas += rg.alertas_garantias([f.garantia for f in filas], hoy)
    for ef in fabricas:
        alertas += rg.alertas_fabrica(ef)
    for i, m in enumerate(mants):
        alertas += rkm.validar_km_mantenimiento(m, usos)
        alertas += rg.alertas_mantenimiento_fabrica(m, v, list(v.garantias_fabrica))
        if (hoy - m.fecha_ejecucion).days <= DIAS_RECLAMO_VISIBLE:
            alertas += [r.alerta(m) for r in rg.posibles_reclamos(m, list(m.items), mants[:i] + mants[i + 1:])]
    alertas += alertas_documentos(list(v.documentos), hoy)
    return EstadoVehiculo(v, hoy, km, ep, filas, fabricas, ordenar(alertas))


def resumen_texto(e: EstadoVehiculo) -> str:
    """Resumen legible del estado (para la consola y las pruebas)."""
    from bitacora.reglas.comun import fkm
    lineas = [f"Vehículo {e.vehiculo.placa} — {ffecha(e.hoy)}",
              f"Km actual: {fkm(e.km_actual)}",
              f"Próximo preventivo: {fkm(e.plan.km_proximo)} ({e.plan.estado}, faltan {fkm(e.plan.faltan_km)})",
              f"Garantías vigentes: {len(e.garantias_vigentes)}"]
    for f in e.garantias_vigentes:
        lineas.append(f"  - {f.mantenimiento.nombre}: {', '.join(f.garantia.cubre)} hasta {ffecha(f.hasta)} ({f.estado})")
    for ef in e.fabrica:
        lineas.append(f"{ef.garantia.descripcion}: {ef.estado}")
    lineas.append(f"Alertas: {len(e.alertas)}")
    lineas += [f"  [{a.nivel}] {a.mensaje}" for a in e.alertas]
    return "\n".join(lineas)
