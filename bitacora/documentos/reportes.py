"""Reportes en Word (F0 §7): bitácora de mantenimientos, estado de garantías y hoja mensual de uso.

Cada función devuelve un `docx.Document`; `guardar` lo escribe en `salidas/` (fuera del repositorio).
"""
from __future__ import annotations

import os
from collections import defaultdict
from datetime import date
from pathlib import Path

from docx.document import Document
from sqlmodel import Session, select

from bitacora import servicios as sv
from bitacora.documentos import word as w
from bitacora.dominio.modelos import Contrato, Mantenimiento, Vehiculo
from bitacora.ingreso import uso
from bitacora.reglas import garantias as rg
from bitacora.reglas.comun import ffecha, fkm

RAIZ = Path(__file__).resolve().parents[2]
CATEGORIAS = {"mano_obra": "Mano de obra", "repuesto": "Repuestos", "lubricante": "Lubricantes", "otro": "Otros"}
TIPOS = {"preventivo": "Preventivo", "correctivo": "Correctivo", "siniestro": "Siniestro", "otro": "Otro"}
ESTADOS = {"vigente": "Vigente", "por_vencer": "Por vencer", "vencida": "Vencida", "pendiente_acta": "Sin fecha"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def usd(c: int | None) -> str:
    if c is None:
        return ""
    e, ct = divmod(abs(c), 100)
    return f"{'-' if c < 0 else ''}$ {e:,}".replace(",", ".") + f",{ct:02d}"


def decimal(x) -> str:
    """10.5 → «10,5»."""
    return str(x).replace(".", ",")


def miles(n: int | None) -> str:
    return "" if n is None else f"{n:,}".replace(",", ".")


def carpeta_salidas() -> Path:
    return Path(os.environ.get("BITACORA_SALIDAS", RAIZ / "salidas"))


def guardar(doc: Document, nombre: str) -> Path:
    destino = carpeta_salidas() / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(destino))
    return destino


def _ficha(v: Vehiculo) -> list[tuple[str, str]]:
    return [("Placa:", v.placa), ("Marca / modelo:", f"{v.marca} {v.modelo}".strip() or "—"),
            ("Año:", str(v.anio or "—")), ("Adquisición:", ffecha(v.fecha_adquisicion)),
            ("Chasis:", v.chasis or "—"), ("Motor:", v.motor or "—")]


def _firmas(s: Session) -> list[tuple[str, str, str]]:
    f = sv.firmas(s)
    return [("Elaborado por:", f["elabora_nombre"], f["elabora_cargo"]),
            ("Revisado por:", f["revisa_nombre"], f["revisa_cargo"])]


def _numero(m: Mantenimiento, tipo: str) -> str:
    return ", ".join(r.numero for r in m.respaldos if r.tipo == tipo and r.numero)


def _trabajos(m: Mantenimiento) -> str:
    """«Mano de obra: CHEQUEO · Repuestos: FILTRO A, FILTRO B» (correctivos marcados)."""
    por_cat: dict[str, list[str]] = defaultdict(list)
    for i in m.items:
        por_cat[i.categoria.value].append(i.descripcion + (" (correctivo)" if i.correctivo else ""))
    return "\n".join(f"{CATEGORIAS[c]}: {', '.join(d)}" for c, d in por_cat.items()) or m.observacion or "—"


def _garantia_texto(m: Mantenimiento) -> str:
    return "\n".join(f"{', '.join(CATEGORIAS[c] for c in g.cubre)}: hasta {ffecha(rg.hasta(g))}"
                     for g in m.garantias) or "—"


def _detalle_respaldos(d, m: Mantenimiento) -> None:
    """Como el detalle de respaldos que se lleva a mano: por factura, cada concepto con cantidad, precio
    unitario y subtotal; el total de cada factura (con IVA) y el total general."""
    km = f" | Km: {miles(m.km_ingreso)}" if m.km_ingreso is not None else ""
    taller = f" | Proveedor: {m.taller}" if m.taller else ""
    w.parrafo(d, f"{m.nombre or TIPOS[m.tipo.value]}", 10, negrita=True, espacio_despues=0)
    w.parrafo(d, f"Atención registrada: {ffecha(m.fecha_ejecucion)}{km}{taller}", 9, espacio_despues=2)
    facturas = {r.numero: r for r in m.respaldos if r.tipo == "factura" and r.numero}
    orden = list(dict.fromkeys([i.factura for i in m.items if i.factura] + list(facturas)))
    filas = []
    for i in sorted(m.items, key=lambda i: orden.index(i.factura) if i.factura in orden else len(orden)):
        r = facturas.get(i.factura)
        filas.append([i.factura or "—", ffecha(r.fecha) if r and r.fecha else "",
                      i.descripcion + (" (correctivo)" if i.correctivo else ""), i.cantidad or "1",
                      usd(i.precio_unitario_c) if i.precio_unitario_c is not None else "", usd(i.valor_c), ""])
    for numero in orden:
        r = facturas.get(numero)
        if r is None or r.valor_c is None:
            continue
        sub = sum(i.valor_c for i in m.items if i.factura == numero)
        obs = f"Subtotal: {usd(sub)} | IVA: {usd(r.valor_c - sub)}" if sub else ""
        filas.append([numero, "", "TOTAL FACTURA (incluye IVA)", "", "", usd(r.valor_c), obs])
    w.tabla(d, ["Factura", "Fecha emisión", "Concepto", "Cant.", "P. unitario", "Subtotal", "Observación"],
            filas, [3.2, 2.2, 8.0, 1.2, 2.2, 2.2, 5.0], tam=8, derecha={3, 4, 5},
            total=["", "", "TOTAL GENERAL", "", "", usd(m.total_c), ""])


# --- Bitácora de mantenimientos -------------------------------------------------------------------

def bitacora_mantenimientos(s: Session, vehiculo_id: int, corte: date, desde: date | None = None) -> Document:
    v = s.get(Vehiculo, vehiculo_id)
    e = sv.estado_vehiculo(s, vehiculo_id, corte)
    ms = [m for m in sv.mantenimientos_de(s, vehiculo_id)
          if m.fecha_ejecucion <= corte and (desde is None or m.fecha_ejecucion >= desde)]
    contratos = {c.id: c.codigo for c in s.exec(select(Contrato))}
    f = sv.firmas(s)

    d = w.nuevo(horizontal=True)
    periodo = f"Del {ffecha(desde)} al {ffecha(corte)}" if desde else f"Hasta el {ffecha(corte)}"
    w.datos_generales(d, "Bitácora de mantenimiento vehicular", f["unidad"], _ficha(v) + [
        ("Período:", periodo), ("Km al corte:", fkm(e.km_actual)),
        ("Último preventivo:", fkm(e.plan.ultimo.km_programado) if e.plan.ultimo else "—"),
        ("Próximo preventivo:", f"{fkm(e.plan.km_proximo)} (faltan {fkm(max(e.plan.faltan_km, 0))})"
         if e.plan.faltan_km >= 0 else f"{fkm(e.plan.km_proximo)} (vencido)")])

    w.titulo(d, "1. Historial de mantenimientos")
    filas = [[str(n), ffecha(m.fecha_ejecucion), miles(m.km_ingreso), TIPOS[m.tipo.value] + (
        f"\n{m.nombre}" if m.nombre else ""), _trabajos(m), usd(m.total_c), contratos.get(m.contrato_id, "—"),
              _numero(m, "acta") or "—", _numero(m, "informe") or "—", _numero(m, "factura") or "—",
              _garantia_texto(m)] for n, m in enumerate(ms, 1)]
    if filas:
        w.tabla(d, ["N.º", "Fecha", "Km", "Tipo", "Trabajos realizados", "Valor (IVA incl.)", "Contrato / OC",
                    "Acta", "Informe", "Factura(s)", "Garantía"],
                filas, [0.8, 1.8, 1.4, 2.4, 5.6, 1.9, 2.3, 2.4, 2.2, 2.2, 3.0], tam=8, derecha={2, 5}, centrar={0},
                total=["", "", "", "", "TOTAL", usd(sum(m.total_c for m in ms)), "", "", "", "", ""])
    else:
        w.parrafo(d, "No hay mantenimientos registrados en el período.")

    w.titulo(d, "2. Detalle de respaldos")
    con_detalle = [m for m in ms if m.items]
    if con_detalle:
        w.parrafo(d, "Los valores por ítem son antes de IVA; los totales de factura incluyen IVA.", 9)
    for m in con_detalle:
        _detalle_respaldos(d, m)
    if not con_detalle:
        w.parrafo(d, "No hay detalle de trabajos registrado en el período.")

    w.titulo(d, "3. Resumen del gasto")
    por_anio: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for m in ms:
        por_anio[m.fecha_ejecucion.year][m.tipo.value] += m.total_c
    w.tabla(d, ["Año", "Preventivo", "Correctivo", "Siniestro / otro", "Total"],
            [[str(a), usd(t["preventivo"]), usd(t["correctivo"]), usd(t["siniestro"] + t["otro"]),
              usd(sum(t.values()))] for a, t in sorted(por_anio.items())] or [["—", "", "", "", ""]],
            [2.5, 4, 4, 4, 4], derecha={1, 2, 3, 4})

    w.titulo(d, "4. Garantías vigentes al corte")
    vigentes = [x for x in e.garantias if x.estado in (rg.VIGENTE, rg.POR_VENCER) and x.mantenimiento in ms]
    if vigentes:
        w.tabla(d, ["Mantenimiento", "Acta", "Cubre", "Desde", "Hasta", "Estado"],
                [[x.mantenimiento.nombre, _numero(x.mantenimiento, "acta") or "—",
                  ", ".join(CATEGORIAS[c] for c in x.garantia.cubre), ffecha(x.garantia.desde), ffecha(x.hasta),
                  ESTADOS[x.estado]] for x in sorted(vigentes, key=lambda x: x.hasta)],
                [6, 4.5, 4.5, 2.5, 2.5, 2.5], centrar={3, 4, 5})
    else:
        w.parrafo(d, "No hay garantías técnicas vigentes al corte.")
    for ef in e.fabrica:
        limites = " y ".join(x for x in (f"hasta el {ffecha(ef.hasta_fecha)}" if ef.hasta_fecha else "",
                                         f"hasta {fkm(ef.garantia.km_hasta)}" if ef.garantia.km_hasta else "") if x)
        w.parrafo(d, f"{ef.garantia.descripcion}: {ESTADOS.get(ef.estado, ef.estado).lower()} ({limites}).", 10)

    if e.alertas:
        w.titulo(d, "5. Observaciones")
        for a in e.alertas:
            w.parrafo(d, f"• {a.mensaje}", 10, espacio_despues=2)
    w.nota(d, "Fuente: actas de entrega recepción, informes y facturas de cada mantenimiento; los registrados desde "
              "el Gestor de Pagos coinciden con su expediente de pago. Valores incluido IVA.")
    w.firmas(d, _firmas(s))
    return d


# --- Estado de garantías --------------------------------------------------------------------------

def estado_garantias(s: Session, vehiculo_id: int, corte: date) -> Document:
    v = s.get(Vehiculo, vehiculo_id)
    e = sv.estado_vehiculo(s, vehiculo_id, corte)
    f = sv.firmas(s)
    d = w.nuevo()
    w.datos_generales(d, "Estado de garantías del vehículo", f["unidad"],
                      _ficha(v)[:4] + [("Fecha de corte:", ffecha(corte)), ("Km al corte:", fkm(e.km_actual))])
    w.titulo(d, "1. Garantías técnicas de los mantenimientos")
    filas = [x for x in e.garantias if x.estado != rg.VENCIDA]
    if filas:
        w.tabla(d, ["Mantenimiento", "Acta", "Cubre", "Desde", "Hasta", "Días", "Estado"],
                [[x.mantenimiento.nombre, _numero(x.mantenimiento, "acta") or "—",
                  ", ".join(CATEGORIAS[c] for c in x.garantia.cubre), ffecha(x.garantia.desde), ffecha(x.hasta),
                  str((x.hasta - corte).days) if x.hasta else "—", ESTADOS[x.estado]]
                 for x in sorted(filas, key=lambda x: x.hasta or date.max)],
                [3.2, 3.1, 2.4, 1.8, 1.8, 1.0, 1.7], tam=8, centrar={3, 4, 5, 6})
    else:
        w.parrafo(d, "No hay garantías técnicas vigentes al corte.")
    w.nota(d, "Si se presenta una falla en un componente o trabajo cubierto, se debe solicitar su atención al "
              "proveedor sin costo para la institución, citando el acta del mantenimiento que dio la garantía.")
    w.titulo(d, "2. Garantía de fábrica")
    if e.fabrica:
        w.tabla(d, ["Descripción", "Desde", "Hasta (fecha)", "Hasta (km)", "Estado"],
                [[ef.garantia.descripcion, ffecha(ef.garantia.desde), ffecha(ef.hasta_fecha),
                  fkm(ef.garantia.km_hasta) if ef.garantia.km_hasta else "—", ESTADOS.get(ef.estado, ef.estado)]
                 for ef in e.fabrica], [5.2, 2.3, 2.5, 2.6, 2.4], centrar={1, 2, 3, 4})
        condiciones = [ef.garantia.condiciones for ef in e.fabrica if ef.garantia.condiciones]
        for c in condiciones:
            w.parrafo(d, c, 10, justificado=True)
    else:
        w.parrafo(d, "No registrada.")
    w.firmas(d, _firmas(s))
    return d


# --- Hoja mensual de uso --------------------------------------------------------------------------

def hoja_mensual(s: Session, vehiculo_id: int, anio: int, mes: int, en_blanco: bool = False) -> Document:
    """La hoja del conductor: en blanco para llenar a mano, o llena con lo registrado para archivo."""
    v = s.get(Vehiculo, vehiculo_id)
    r = uso.resumen_mes(s, vehiculo_id, anio, mes)
    f = sv.firmas(s)
    d = w.nuevo()
    w.datos_generales(d, f"Hoja de uso del vehículo — {MESES[mes - 1]} {anio}", f["unidad"],
                      [("Placa:", v.placa), ("Marca / modelo:", f"{v.marca} {v.modelo}".strip() or "—")])
    filas = []
    for x in r.filas:
        dia = f"{DIAS[x.fecha.weekday()]} {x.fecha.day:02d}"
        if en_blanco:
            filas.append([dia, "", "", "", "", ""])
        elif x.estado == uso.USADO:
            filas.append([dia, miles(x.km_fin), miles(x.recorrido), x.conductor, x.observacion, ""])
        elif x.estado == uso.SIN_USO:
            filas.append([dia, "", "", "", "No se usó" + (f". {x.observacion}" if x.observacion else ""), ""])
        else:
            filas.append([dia, "", "", "", "", ""])
    if en_blanco:
        w.nota(d, "Anote el km que marca el odómetro al terminar el día (o a la mañana siguiente, antes de salir). "
                  "Si el vehículo no se usó, escriba «No se usó» en la observación.")
    # «Km usados» se calcula en la app contra la lectura anterior; en blanco queda para el registro
    w.tabla(d, ["Día", "Km del odómetro al terminar", "Km usados", "Conductor", "Observación", "Firma"], filas,
            [1.5, 2.6, 1.8, 3.0, 3.9, 2.2], tam=8, derecha={1, 2},
            total=None if en_blanco else ["TOTAL", "", miles(r.km_recorridos), "", "", ""])
    w.titulo(d, "Gasolina (caja chica)")
    if en_blanco:
        w.tabla(d, ["Fecha", "Km", "Galones", "Valor", "Factura", "Reposición"], [[""] * 6 for _ in range(5)],
                [2.2, 2, 1.8, 2, 3.9, 3.1], tam=9)
    elif r.cargas:
        w.tabla(d, ["Fecha", "Km", "Galones", "Valor", "Factura", "Reposición"],
                [[ffecha(c.fecha), miles(c.km), decimal(c.galones), usd(c.valor_c), c.factura, c.reposicion_caja_chica]
                 for c in r.cargas], [2.2, 2, 1.8, 2, 3.9, 3.1], tam=9, derecha={1, 2, 3},
                total=["TOTAL", "", decimal(r.galones), usd(r.gasolina_c), "", ""])
    else:
        w.parrafo(d, "Sin cargas en el mes.", 10)
    if not en_blanco and r.dias_sin_registro:
        pendientes = [x for x in r.dias_sin_registro if x <= date.today()]
        if pendientes:
            w.nota(d, f"Días sin registro: {', '.join(str(x.day) for x in pendientes)}.")
    w.firmas(d, [("Conductor:", "", "Conductor"), ("Revisado por:", f["elabora_nombre"], f["elabora_cargo"])])
    return d


def nombre_archivo(tipo: str, placa: str, corte: date) -> str:
    return f"{tipo}_{placa}_{corte.isoformat()}.docx"

