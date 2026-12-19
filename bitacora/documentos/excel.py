"""Excel de la bitácora para filtrar y revisar: mantenimientos, ítems, garantías, uso diario y gasolina."""
from __future__ import annotations

import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlmodel import Session, select

from bitacora import servicios as sv
from bitacora.dominio.modelos import CargaCombustible, Conductor, Contrato
from bitacora.reglas import garantias as rg

GRIS = PatternFill("solid", fgColor="D1D1D1")


def _hoja(wb, nombre: str, encabezados: list[str], filas: list[list], formatos: dict[int, str] | None = None):
    ws = wb.create_sheet(nombre)
    ws.append(encabezados)
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True), GRIS, Alignment(horizontal="center", wrap_text=True)
    for f in filas:
        ws.append(f)
    for i, h in enumerate(encabezados, 1):
        largo = max([len(str(h))] + [len(str(f[i - 1])) for f in filas if f[i - 1] is not None] or [10])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, largo + 2), 60)
        for celda in ws.iter_rows(min_row=2, min_col=i, max_col=i):
            if isinstance(celda[0].value, date):
                celda[0].number_format = "DD/MM/YYYY"
            elif formatos and i in formatos:
                celda[0].number_format = formatos[i]
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def _usd(c: int | None):
    return None if c is None else round(c / 100, 2)


def libro(s: Session, vehiculo_id: int, corte: date) -> bytes:
    ms = sv.mantenimientos_de(s, vehiculo_id, incluir_anulados=True)
    contratos = {c.id: c.codigo for c in s.exec(select(Contrato))}
    conductores = {c.id: c.nombres for c in s.exec(select(Conductor))}
    wb = Workbook()
    wb.remove(wb.active)
    dinero, km = "#,##0.00", "#,##0"

    def num(m, t):
        return ", ".join(r.numero for r in m.respaldos if r.tipo == t and r.numero)

    _hoja(wb, "Mantenimientos",
          ["Fecha", "Nombre", "Tipo", "Km programado", "Km ingreso", "Total (IVA incl.)", "Contrato", "Acta",
           "Fecha acta", "Informe", "Facturas", "CUR", "Taller", "Origen", "Estado pago", "Anulado"],
          [[m.fecha_ejecucion, m.nombre, m.tipo.value, m.km_programado, m.km_ingreso, _usd(m.total_c),
            contratos.get(m.contrato_id, ""), num(m, "acta"), m.fecha_acta, num(m, "informe"), num(m, "factura"),
            num(m, "cur"), m.taller, m.origen.value, m.estado_pago,
            f"Sí: {m.motivo_anulacion}" if m.anulado else ""] for m in ms],
          {4: km, 5: km, 6: dinero})
    _hoja(wb, "Ítems", ["Fecha", "Mantenimiento", "Factura", "Descripción", "Categoría", "Correctivo", "Partida",
                        "Cantidad", "P. unitario", "Valor sin IVA"],
          [[m.fecha_ejecucion, m.nombre, i.factura, i.descripcion, i.categoria.value, "Sí" if i.correctivo else "",
            i.partida, i.cantidad, _usd(i.precio_unitario_c), _usd(i.valor_c)]
           for m in ms if not m.anulado for i in m.items], {9: dinero, 10: dinero})
    _hoja(wb, "Garantías", ["Mantenimiento", "Acta", "Cubre", "Meses", "Desde", "Hasta", f"Estado al {corte:%d/%m/%Y}"],
          [[m.nombre, num(m, "acta"), ", ".join(g.cubre), g.meses, g.desde, rg.hasta(g), rg.estado(g, corte)]
           for m in ms if not m.anulado for g in m.garantias])
    _hoja(wb, "Uso diario", ["Fecha", "Se usó", "Km anterior", "Km al terminar", "Km usados", "Conductor", "Observación"],
          [[u.fecha, "Sí" if u.usado else "No", u.km_inicio, u.km_fin,
            (u.km_fin - u.km_inicio) if u.usado and u.km_fin is not None else None,
            conductores.get(u.conductor_id, ""), u.observacion] for u in sv.usos_de(s, vehiculo_id)],
          {3: km, 4: km, 5: km})
    cargas = s.exec(select(CargaCombustible).where(CargaCombustible.vehiculo_id == vehiculo_id)
                    .order_by(CargaCombustible.fecha))
    _hoja(wb, "Gasolina", ["Fecha", "Km", "Galones", "Valor", "Factura", "Reposición caja chica", "Gasolinera",
                           "Anulada"],
          [[c.fecha, c.km, float(c.galones or 0), _usd(c.valor_c), c.factura, c.reposicion_caja_chica, c.gasolinera,
            "Sí" if c.anulado else ""] for c in cargas], {2: km, 4: dinero})
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()
