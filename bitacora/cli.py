"""Consola de la bitácora.

  python -m bitacora estado [--placa XXX-0000] [--fecha AAAA-MM-DD] [--db BASE]
  python -m bitacora traspasar --origen datos/bitacora.db --destino "mariadb+pymysql://usuario@servidor/bitacora"
  python -m bitacora preparar                              (crea o actualiza las tablas; primer administrador)
  python -m bitacora respaldar --carpeta /respaldos        (copias cifradas del servidor; ver respaldo_servidor.py)
  python -m bitacora descifrar ARCHIVO.sql.cifrado --salida base.sql

BASE es un archivo SQLite o la dirección de la base; sin --db se usa BITACORA_DB_URL, BITACORA_DB o
datos/bitacora.db. La contraseña de MariaDB puede ir en BITACORA_DB_CLAVE en vez de dentro de la dirección.
"""
from __future__ import annotations

import argparse
from datetime import date

from sqlmodel import select

from bitacora.datos.db import crear_motor, describir, sesion
from bitacora.seguridad import SISTEMA
from bitacora.dominio.modelos import Vehiculo
from bitacora.servicios import estado_vehiculo, resumen_texto


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bitacora", description="Bitácora de mantenimiento vehicular")
    sub = p.add_subparsers(dest="orden", required=True)
    e = sub.add_parser("estado", help="Km actual, próximo mantenimiento, garantías y alertas")
    e.add_argument("--placa")
    e.add_argument("--fecha", type=date.fromisoformat, default=date.today())
    e.add_argument("--db", help="Archivo SQLite o dirección de la base (por defecto BITACORA_DB_URL, "
                                "BITACORA_DB o datos/bitacora.db)")
    t = sub.add_parser("traspasar", help="Copia todos los datos a otra base vacía (p. ej. de SQLite a MariaDB)")
    t.add_argument("--origen", required=True, help="Base con los datos (archivo SQLite o dirección)")
    t.add_argument("--destino", required=True, help="Base vacía que los recibe (dirección de MariaDB o archivo)")
    r = sub.add_parser("respaldar", help="Copias cifradas de la base (servidor). Clave en BITACORA_RESPALDO_CLAVE")
    r.add_argument("--carpeta", required=True)
    r.add_argument("--db", help="Dirección de la base (por defecto BITACORA_DB_URL)")
    d = sub.add_parser("descifrar", help="Descifra una copia .sql.cifrado (clave en BITACORA_RESPALDO_CLAVE)")
    d.add_argument("archivo")
    d.add_argument("--salida", required=True, help="Archivo donde escribir el SQL descifrado")
    pr = sub.add_parser("preparar", help="Crea o actualiza las tablas y el primer administrador (servidor)")
    pr.add_argument("--db", help="Dirección de la base (por defecto BITACORA_DB_URL)")
    a = p.parse_args(argv)
    return {"preparar": _preparar, "traspasar": _traspasar, "respaldar": _respaldar, "descifrar": _descifrar}.get(a.orden, _estado)(a)


def _preparar(a) -> int:
    from bitacora import usuarios
    motor = crear_motor(a.db)              # aplica las migraciones pendientes
    try:
        with sesion(motor, SISTEMA) as s:
            usuarios.asegurar_admin_inicial(s)
        print(f"Base lista: {describir(motor)}")
        return 0
    finally:
        motor.dispose()


def _respaldar(a) -> int:
    from bitacora.datos.respaldo_servidor import ErrorRespaldo, respaldar
    try:
        for archivo in respaldar(a.carpeta, a.db):
            print(f"Copia creada: {archivo}")
    except (ErrorRespaldo, ValueError) as exc:
        print(f"No se pudo hacer la copia: {exc}")
        return 1
    return 0


def _descifrar(a) -> int:
    import os
    from bitacora.datos.respaldo import ContrasenaIncorrecta
    from bitacora.datos.respaldo_servidor import ErrorRespaldo, descifrar_archivo
    try:
        texto = descifrar_archivo(a.archivo)
    except (ErrorRespaldo, ContrasenaIncorrecta, ValueError, OSError) as exc:
        print(f"No se pudo descifrar: {exc}")
        return 1
    fd = os.open(a.salida, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    print(f"Descifrado en {a.salida}")
    return 0


def _estado(a) -> int:
    motor = crear_motor(a.db)
    try:
        with sesion(motor) as s:      # se cierra al terminar: en MariaDB no deja una transacción abierta
            q = select(Vehiculo)
            if a.placa:
                q = q.where(Vehiculo.placa == a.placa.strip().upper())
            vehiculos = list(s.exec(q))
            if not vehiculos:
                print("No hay vehículos registrados." if not a.placa else f"No existe el vehículo {a.placa}.")
                return 1
            for v in vehiculos:
                print(resumen_texto(estado_vehiculo(s, v.id, a.fecha)))
                print()
        return 0
    finally:
        motor.dispose()


def _traspasar(a) -> int:
    from bitacora.datos.traspaso import traspasar
    origen, destino = crear_motor(a.origen), crear_motor(a.destino)
    try:
        with sesion(origen) as so, sesion(destino, SISTEMA) as sd:
            try:
                cuentas = traspasar(so, sd)
            except (ValueError, RuntimeError) as exc:
                print(f"No se hizo el traspaso: {exc}")
                return 1
        print(f"Traspaso completo y verificado: {describir(origen)} -> {describir(destino)}")
        for tabla, n in cuentas.items():
            print(f"  {tabla}: {n}")
        return 0
    finally:
        origen.dispose()
        destino.dispose()
