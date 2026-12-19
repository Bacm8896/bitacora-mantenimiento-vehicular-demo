"""Fixtures comunes. Solo datos ficticios: placa, contrato y nombres inventados.

Las pruebas usan SQLite. Para correrlas contra MariaDB, se indican dos bases vacías de pruebas (se borran en
cada prueba; nunca la base real):
    BITACORA_PRUEBAS_DB_URL=mariadb+pymysql://usuario:clave@localhost/bitacora_pruebas
    BITACORA_PRUEBAS_DB_URL2=mariadb+pymysql://usuario:clave@localhost/bitacora_pruebas2
"""
from __future__ import annotations

import os
from datetime import date

import pytest
from sqlalchemy import text
from sqlmodel import SQLModel

from bitacora.datos.db import crear_motor, sesion
from bitacora.dominio.modelos import Rol
from bitacora.seguridad import Identidad

URL_PRUEBAS = os.environ.get("BITACORA_PRUEBAS_DB_URL")
URL_PRUEBAS_2 = os.environ.get("BITACORA_PRUEBAS_DB_URL2")
CON_MARIADB = bool(URL_PRUEBAS)
_motores: dict = {}

# Identidades ficticias para las pruebas (correos de un dominio reservado para ejemplos)
ADMIN = Identidad(correo="admin@ejemplo.test", nombre="Administración de prueba", rol=Rol.admin, ip="10.0.0.1")
CHOFER = Identidad(correo="chofer@ejemplo.test", nombre="Chofer de prueba", rol=Rol.editor, ip="10.0.0.2")
SUPERVISOR = Identidad(correo="supervisor@ejemplo.test", nombre="Supervisión de prueba", rol=Rol.lector, ip="10.0.0.3")


def pytest_report_header(config):
    return f"base de las pruebas: {'MariaDB' if CON_MARIADB else 'SQLite'}"


def pytest_collection_modifyitems(config, items):
    if CON_MARIADB:
        saltar = pytest.mark.skip(reason="prueba propia de SQLite (archivo en disco)")
        for item in items:
            if "solo_sqlite" in item.keywords:
                item.add_marker(saltar)


def _vaciar(motor):
    with motor.begin() as cx:
        cx.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for tabla in SQLModel.metadata.sorted_tables:
            cx.execute(text(f"TRUNCATE TABLE `{tabla.name}`"))
        cx.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def motor_vacio(segunda: bool = False):
    """Base vacía y lista: SQLite en memoria, o la base de pruebas de MariaDB recién vaciada."""
    if not CON_MARIADB:
        return crear_motor(":memory:")
    url = URL_PRUEBAS_2 if segunda else URL_PRUEBAS
    if not url:
        pytest.skip("falta BITACORA_PRUEBAS_DB_URL2 (segunda base de pruebas)")
    if url not in _motores:
        _motores[url] = crear_motor(url)
    _vaciar(_motores[url])
    return _motores[url]


@pytest.fixture
def destino_db(tmp_path):
    """Archivo SQLite nuevo, o la dirección de la base de pruebas de MariaDB vacía (para `crear_motor`)."""
    if CON_MARIADB:
        motor_vacio()
        return URL_PRUEBAS
    return str(tmp_path / "bitacora.db")
from bitacora import servicios as sv
from bitacora.dominio.modelos import Categoria

# Términos de garantía con la misma forma que la OC de referencia (TDR: 12 meses repuestos y
# lubricantes, 6 meses mano de obra, desde la ejecución, como el acta firmada).
GARANTIAS_TDR = [
    {"cubre": ["repuesto", "lubricante"], "meses": 12, "tipo": "Técnica"},
    {"cubre": ["mano_obra"], "meses": 6, "tipo": "Técnica"},
]


@pytest.fixture
def s():
    ses = sesion(motor_vacio(), ADMIN)
    yield ses
    ses.close()


@pytest.fixture
def vehiculo(s):
    return sv.crear_vehiculo(s, "tst-0001", marca="Marca", modelo="Modelo", anio=2025,
                             fecha_adquisicion=date(2025, 1, 15), km_inicial=10)


@pytest.fixture
def contrato(s):
    return sv.registrar_contrato(s, "OC-PRUEBA-001", proveedor="Taller Ficticio", km_desde=40000,
                                 km_hasta=80000, garantias=GARANTIAS_TDR)


def preventivo(vehiculo_id: int, km: int, ejecucion: date, acta: date | None, contrato_id=None, **extra):
    """Preventivo típico: chequeo (mano de obra), filtros (repuesto) y aceite (lubricante)."""
    datos = dict(
        vehiculo_id=vehiculo_id, contrato_id=contrato_id, nombre=f"Mantenimiento {km:,} km".replace(",", "."),
        km_programado=km, km_ingreso=km + 120, fecha_ejecucion=ejecucion, fecha_acta=acta,
        taller="Taller Ficticio",
        items=[sv.ItemIn(descripcion=f"Chequeo de {km} km y 25 puntos", categoria=Categoria.mano_obra, valor_c=1518),
               sv.ItemIn(descripcion="Filtro de aceite del motor", categoria=Categoria.repuesto, valor_c=1200),
               sv.ItemIn(descripcion="Aceite sintético 5W30", categoria=Categoria.lubricante, valor_c=4500)],
        respaldos=[sv.RespaldoIn(tipo="acta", numero=f"ACTA-{km}", fecha=acta)],
    )
    datos.update(extra)
    return sv.MantenimientoIn(**datos)
