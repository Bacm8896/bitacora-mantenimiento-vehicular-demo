"""Importación del archivo que exporta el Gestor de Pagos (formato `bitacora-mantenimiento/1`, F0 §3.1).

- La clave `gestor:<contrato>:<pago_id>` evita duplicados.
- Reimportar actualiza el mantenimiento (por ejemplo, cuando ya tiene CUR) y deja un Evento con los cambios.
- El contrato se crea o actualiza con el rango de km y las garantías que trae el archivo.
- Primero se previsualiza; nada se guarda hasta `importar`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ValidationError
from sqlmodel import Session, select

from bitacora import servicios as sv
from bitacora.dominio.modelos import (Categoria, Contrato, Garantia, ItemMantenimiento, Mantenimiento, Origen,
                                      Respaldo, TipoMantenimiento, Vehiculo)

FORMATO = "bitacora-mantenimiento/1"

NUEVO, ACTUALIZAR, SIN_CAMBIOS, ERROR = "nuevo", "actualizar", "sin_cambios", "error"


# --- Esquema del archivo ------------------------------------------------------------------------

class TerminoIn(BaseModel):
    cubre: list[Categoria]
    tipo: str = "Técnica"
    meses: int
    desde: Optional[date] = None


class ContratoArchivo(BaseModel):
    codigo: str
    proveedor: str = ""
    km_desde: Optional[int] = None
    km_hasta: Optional[int] = None
    fecha_fin: Optional[date] = None
    garantias: list[TerminoIn] = []


class OrigenIn(BaseModel):
    sistema: str
    pago_id: int
    contrato: str


class ItemArchivo(BaseModel):
    descripcion: str
    categoria: Categoria = Categoria.otro
    correctivo: bool = False
    partida: str = ""
    cantidad: str = "1"
    valor_c: int = 0


class MantArchivo(BaseModel):
    nombre: str = ""
    km_programado: Optional[int] = None
    km_ingreso: Optional[int] = None
    fecha_ejecucion: date
    taller: str = ""
    orden_trabajo: str = ""
    items: list[ItemArchivo] = []
    total_con_iva_c: int = 0
    observacion: str = ""


class FacturaIn(BaseModel):
    numero: str
    fecha: Optional[date] = None
    total_c: int = 0


class RespaldosIn(BaseModel):
    nro_informe: str = ""
    nro_acta: str = ""
    nro_acta_definitiva: str = ""
    fecha_acta: Optional[date] = None
    nro_memorando: str = ""
    fecha_memorando: Optional[date] = None
    cur: str = ""
    fecha_pago: Optional[date] = None
    facturas: list[FacturaIn] = []


class VehiculoIn(BaseModel):
    placa: str


class PaqueteIn(BaseModel):
    origen: OrigenIn
    vehiculo: VehiculoIn
    mantenimiento: MantArchivo
    garantias: list[TerminoIn] = []
    respaldos: RespaldosIn = RespaldosIn()
    estado_pago: str = ""

    @property
    def clave(self) -> str:
        return f"gestor:{self.origen.contrato}:{self.origen.pago_id}"


class ArchivoIn(BaseModel):
    formato: str
    contrato: Optional[ContratoArchivo] = None
    mantenimientos: list[PaqueteIn]


class ErrorArchivo(ValueError):
    pass


def leer(origen: bytes | str | Path) -> ArchivoIn:
    """Lee y valida el archivo. Acepta bytes (subida en la interfaz) o una ruta."""
    datos = origen if isinstance(origen, bytes) else Path(origen).read_bytes()
    try:
        crudo = json.loads(datos.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErrorArchivo(f"El archivo no es un JSON válido: {exc}") from exc
    if not isinstance(crudo, dict) or crudo.get("formato") != FORMATO:
        raise ErrorArchivo(f"No es un archivo del Gestor de Pagos para la bitácora (se esperaba «{FORMATO}»).")
    try:
        return ArchivoIn.model_validate(crudo)
    except ValidationError as exc:
        raise ErrorArchivo(f"El archivo tiene datos inválidos: {exc.errors()[0]['loc']} "
                           f"{exc.errors()[0]['msg']}") from exc


# --- Conversión ---------------------------------------------------------------------------------

def _respaldos(r: RespaldosIn) -> list[sv.RespaldoIn]:
    out = []
    if r.nro_informe:
        out.append(sv.RespaldoIn(tipo="informe", numero=r.nro_informe, fecha=r.fecha_acta))
    if r.nro_acta:
        out.append(sv.RespaldoIn(tipo="acta", numero=r.nro_acta, fecha=r.fecha_acta))
    if r.nro_acta_definitiva:
        out.append(sv.RespaldoIn(tipo="acta_definitiva", numero=r.nro_acta_definitiva, fecha=r.fecha_acta))
    if r.nro_memorando:
        out.append(sv.RespaldoIn(tipo="memorando", numero=r.nro_memorando, fecha=r.fecha_memorando))
    if r.cur:
        out.append(sv.RespaldoIn(tipo="cur", numero=r.cur, fecha=r.fecha_pago))
    out += [sv.RespaldoIn(tipo="factura", numero=f.numero, fecha=f.fecha, valor_c=f.total_c) for f in r.facturas]
    return out


def _garantias(p: PaqueteIn) -> list[sv.GarantiaIn]:
    """Los términos del archivo, solo para las categorías que tuvo el mantenimiento."""
    presentes = {i.categoria for i in p.mantenimiento.items}
    out = []
    for t in p.garantias:
        cubre = [c for c in t.cubre if c in presentes]
        if cubre:
            out.append(sv.GarantiaIn(cubre=cubre, meses=t.meses, tipo=t.tipo, desde=t.desde))
    return out


def a_mantenimiento(p: PaqueteIn, vehiculo_id: int, contrato_id: int | None) -> sv.MantenimientoIn:
    m = p.mantenimiento
    hay_preventivo = m.km_programado is not None
    tipo = TipoMantenimiento.preventivo if hay_preventivo or not all(i.correctivo for i in m.items) \
        else TipoMantenimiento.correctivo
    return sv.MantenimientoIn(
        vehiculo_id=vehiculo_id, contrato_id=contrato_id, tipo=tipo, nombre=m.nombre,
        km_programado=m.km_programado, km_ingreso=m.km_ingreso, fecha_ejecucion=m.fecha_ejecucion,
        fecha_acta=p.respaldos.fecha_acta, taller=m.taller, orden_trabajo=m.orden_trabajo,
        total_c=m.total_con_iva_c, estado_pago=p.estado_pago, origen=Origen.gestor, clave_origen=p.clave,
        observacion=m.observacion, items=[sv.ItemIn(**i.model_dump()) for i in m.items],
        respaldos=_respaldos(p.respaldos), garantias=_garantias(p))


# --- Vista previa e importación -----------------------------------------------------------------

@dataclass
class Fila:
    paquete: PaqueteIn
    accion: str
    mensaje: str
    cambios: list[str] = field(default_factory=list)


ESCALARES = ("tipo", "nombre", "km_programado", "km_ingreso", "fecha_ejecucion", "fecha_acta", "taller",
             "orden_trabajo", "total_c", "estado_pago", "observacion", "contrato_id")


def _firma_hijos(items, respaldos, garantias) -> tuple:
    """`garantias`: tuplas (cubre, meses, desde) ya resueltas."""
    return (sorted((i.descripcion, _v(i.categoria), i.correctivo, i.partida, i.cantidad, i.valor_c) for i in items),
            sorted((r.tipo, r.numero, r.fecha or date.min, r.valor_c or 0) for r in respaldos),
            sorted((tuple(_v(c) for c in g[0]), g[1], g[2] or date.min) for g in garantias))


def _v(x):
    return x.value if hasattr(x, "value") else x


def _diferencias(existente: Mantenimiento, nuevo: sv.MantenimientoIn) -> list[str]:
    cambios = [k for k in ESCALARES if _v(getattr(existente, k)) != _v(getattr(nuevo, k))]
    viejo = _firma_hijos(existente.items, existente.respaldos,
                         [(g.cubre, g.meses, g.desde) for g in existente.garantias])
    nuevo_f = _firma_hijos(nuevo.items, nuevo.respaldos,
                           [(g.cubre, g.meses, g.desde or nuevo.fecha_acta) for g in nuevo.garantias or []])
    for nombre, a, b in zip(("ítems", "respaldos", "garantías"), viejo, nuevo_f):
        if a != b:
            cambios.append(nombre)
    return cambios


def _contrato_id(s: Session, codigo: str) -> int | None:
    c = s.exec(select(Contrato).where(Contrato.codigo == codigo)).first()
    return c.id if c else None


def previsualizar(s: Session, archivo: ArchivoIn) -> list[Fila]:
    filas = []
    for p in archivo.mantenimientos:
        v = s.exec(select(Vehiculo).where(Vehiculo.placa == p.vehiculo.placa.strip().upper())).first()
        if v is None:
            filas.append(Fila(p, ERROR, f"No existe el vehículo {p.vehiculo.placa}: regístrelo primero."))
            continue
        existente = s.exec(select(Mantenimiento).where(Mantenimiento.clave_origen == p.clave)).first()
        nuevo = a_mantenimiento(p, v.id, _contrato_id(s, p.origen.contrato))
        if existente is None:
            filas.append(Fila(p, NUEVO, f"{p.mantenimiento.nombre}: nuevo."))
        elif existente.anulado:
            filas.append(Fila(p, ERROR, f"{p.mantenimiento.nombre}: está anulado en la bitácora "
                                        f"({existente.motivo_anulacion}); no se reimporta."))
        else:
            cambios = _diferencias(existente, nuevo)
            if existente.contrato_id is None and nuevo.contrato_id is None:
                cambios = [c for c in cambios if c != "contrato_id"]
            filas.append(Fila(p, ACTUALIZAR if cambios else SIN_CAMBIOS,
                              f"{p.mantenimiento.nombre}: " + (f"cambia {', '.join(cambios)}." if cambios
                                                               else "sin cambios."), cambios))
    return filas


@dataclass
class ResumenImportacion:
    nuevos: int = 0
    actualizados: int = 0
    sin_cambios: int = 0
    errores: list[str] = field(default_factory=list)
    avisos: list = field(default_factory=list)


def _guardar_contrato(s: Session, c: ContratoArchivo) -> Contrato:
    terminos = [{"cubre": [x.value for x in t.cubre], "meses": t.meses, "tipo": t.tipo} for t in c.garantias]
    existente = s.exec(select(Contrato).where(Contrato.codigo == c.codigo)).first()
    if existente is None:
        return sv.registrar_contrato(s, c.codigo, proveedor=c.proveedor, km_desde=c.km_desde, km_hasta=c.km_hasta,
                                     fecha_fin=c.fecha_fin, garantias=terminos)
    for k, v in (("proveedor", c.proveedor), ("km_desde", c.km_desde), ("km_hasta", c.km_hasta),
                 ("fecha_fin", c.fecha_fin), ("garantias", terminos)):
        if v not in (None, "", []):
            setattr(existente, k, v)
    s.add(existente)
    s.commit()
    return existente


def importar(s: Session, archivo: ArchivoIn) -> ResumenImportacion:
    """Guarda lo que la vista previa marca como nuevo o por actualizar."""
    r = ResumenImportacion()
    if archivo.contrato:
        _guardar_contrato(s, archivo.contrato)
    for fila in previsualizar(s, archivo):
        p = fila.paquete
        if fila.accion == ERROR:
            r.errores.append(fila.mensaje)
            continue
        if fila.accion == SIN_CAMBIOS:
            r.sin_cambios += 1
            continue
        v = s.exec(select(Vehiculo).where(Vehiculo.placa == p.vehiculo.placa.strip().upper())).one()
        datos = a_mantenimiento(p, v.id, _contrato_id(s, p.origen.contrato))
        if fila.accion == NUEVO:
            res = sv.registrar_mantenimiento(s, datos)
            r.nuevos += 1
            r.avisos += res.avisos
        else:
            _actualizar(s, datos, fila.cambios)
            r.actualizados += 1
    return r


def _actualizar(s: Session, d: sv.MantenimientoIn, cambios: list[str]) -> None:
    m = s.exec(select(Mantenimiento).where(Mantenimiento.clave_origen == d.clave_origen)).one()
    antes = {k: _v(getattr(m, k)) for k in ESCALARES if k in cambios}
    for k in ESCALARES:
        setattr(m, k, getattr(d, k))
    if "ítems" in cambios:
        for i in list(m.items):
            s.delete(i)
        s.add_all(ItemMantenimiento(mantenimiento_id=m.id, **i.model_dump()) for i in d.items)
    if "respaldos" in cambios:
        for x in list(m.respaldos):
            s.delete(x)
        s.add_all(Respaldo(mantenimiento_id=m.id, **x.model_dump()) for x in d.respaldos)
    if "garantías" in cambios:
        for g in list(m.garantias):
            s.delete(g)
        s.add_all(Garantia(mantenimiento_id=m.id, cubre=[c.value for c in g.cubre], meses=g.meses, tipo=g.tipo,
                           desde=g.desde or d.fecha_acta, hasta_fijo=g.hasta) for g in d.garantias or [])
    s.add(m)
    sv._evento(s, "mantenimiento", m.id, "reimportar", clave_origen=d.clave_origen, cambios=cambios,
               antes={k: (v.isoformat() if isinstance(v, date) else v) for k, v in antes.items()})
    s.commit()
    s.refresh(m)

