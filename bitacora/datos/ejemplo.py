"""Datos de ejemplo (ficticios) para el modo demostración: un vehículo con mantenimientos históricos,
uno importado del gestor, un correctivo con posible reclamo, uso diario, gasolina y documentos."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from sqlmodel import Session

from bitacora import servicios as sv
from bitacora.dominio.modelos import Categoria, Origen, TipoMantenimiento
from bitacora.ingreso import gestor as ig
from bitacora.ingreso import uso

ARCHIVO_GESTOR = Path(__file__).resolve().parents[2] / "ejemplos" / "gestor_ejemplo.json"
TDR = [{"cubre": ["repuesto", "lubricante"], "meses": 12, "tipo": "Técnica"},
       {"cubre": ["mano_obra"], "meses": 6, "tipo": "Técnica"}]


def _historico(s: Session, vid: int, cid: int, km: int, ejecucion: date) -> None:
    acta = ejecucion + timedelta(days=7)
    sv.registrar_mantenimiento(s, sv.MantenimientoIn(
        vehiculo_id=vid, contrato_id=cid, nombre=f"Mantenimiento {km:,} km".replace(",", "."), km_programado=km,
        km_ingreso=km + 150, fecha_ejecucion=ejecucion, fecha_acta=acta, taller="Taller Demo", origen=Origen.acta,
        clave_origen=f"acta:ACTA-EJEMPLO-{km}",
        items=[sv.ItemIn(descripcion="Servicio para mantenimiento y reparación", categoria=Categoria.mano_obra,
                         partida="530405", valor_c=4500),
               sv.ItemIn(descripcion="Repuestos y accesorios", categoria=Categoria.repuesto, partida="530813",
                         valor_c=6000),
               sv.ItemIn(descripcion="Lubricantes", categoria=Categoria.lubricante, partida="530803", valor_c=4000)],
        total_c=16675,
        respaldos=[sv.RespaldoIn(tipo="acta", numero=f"ACTA-EJEMPLO-{km}", fecha=acta)],
        garantias=[sv.GarantiaIn(cubre=[Categoria.repuesto, Categoria.lubricante], meses=12, desde=ejecucion),
                   sv.GarantiaIn(cubre=[Categoria.mano_obra], meses=6, desde=ejecucion)]))


def cargar(s: Session, hoy: date | None = None) -> None:
    hoy = hoy or date.today()
    v = sv.crear_vehiculo(s, "XXX-0000", marca="Marca Demo", modelo="Camioneta 4x2", anio=2025,
                          fecha_adquisicion=date(2025, 1, 15), km_inicial=10)
    sv.guardar_firmas(s, {"elabora_nombre": "Administrador Demo", "revisa_nombre": "Revisor Demo",
                          "revisa_cargo": "Director Administrativo"})
    sv.registrar_garantia_fabrica(s, v.id, date(2025, 1, 15), meses=36, km_hasta=100000,
                                  condiciones="Mantenimientos cada 5.000 km en taller autorizado de la marca.")
    sv.registrar_documento(s, v.id, "matricula", numero="MAT-DEMO", vencimiento=hoy + timedelta(days=150))
    sv.registrar_documento(s, v.id, "soat", numero="SOAT-DEMO", vencimiento=hoy + timedelta(days=20))
    anterior = sv.registrar_contrato(s, "OC-EJEMPLO-2026", proveedor="Taller Demo", km_desde=30000, km_hasta=40000,
                                     garantias=TDR)
    for km, f in ((35000, date(2026, 6, 10)), (40000, date(2026, 9, 2))):
        _historico(s, v.id, anterior.id, km, f)
    ig.importar(s, ig.leer(ARCHIVO_GESTOR))                       # 45.000 km, contrato PRUEBA-001-2026
    sv.registrar_mantenimiento(s, sv.MantenimientoIn(
        vehiculo_id=v.id, tipo=TipoMantenimiento.correctivo, nombre="Correctivo: fuga de aceite",
        km_ingreso=47950, fecha_ejecucion=date(2026, 11, 25), fecha_acta=date(2026, 11, 27), taller="Taller Demo",
        total_c=2300, items=[sv.ItemIn(descripcion="Filtro de aceite (reemplazo por fuga)", categoria=Categoria.repuesto,
                                       correctivo=True, valor_c=2000)],
        respaldos=[sv.RespaldoIn(tipo="acta", numero="ACTA-EJEMPLO-C1", fecha=date(2026, 11, 27))],
        garantias=[]))
    conductor = sv.crear_conductor(s, "Conductor Demo")
    km = 48000
    inicio = max(hoy - timedelta(days=20), date(2026, 11, 30))   # después del último correctivo
    for i in range(20):
        d = inicio + timedelta(days=i)
        if d.weekday() < 5:
            recorrido = 40 + (i * 7) % 50
            sv.registrar_uso(s, v.id, d, km_inicio=km, km_fin=km + recorrido, conductor_id=conductor.id)
            km += recorrido
    uso.marcar_sin_uso(s, v.id, uso.fines_de_semana(inicio, hoy - timedelta(days=1)))
    sv.registrar_carga_combustible(s, v.id, inicio + timedelta(days=2), 2500, galones="10", km=48100,
                                   factura="001-001-000000101", reposicion_caja_chica="CC-DEMO-01")
    sv.registrar_carga_combustible(s, v.id, inicio + timedelta(days=12), 2650, galones="10.6", km=48450,
                                   factura="001-001-000000187", reposicion_caja_chica="CC-DEMO-01")
