"""Copias cifradas del servidor (F9): se crean, se pueden leer con la contraseña y las viejas se borran."""
from __future__ import annotations

import os
import shutil
import stat
from datetime import datetime

import pytest

from bitacora import cli
from bitacora.datos import respaldo
from bitacora.datos import respaldo_servidor as rs
from bitacora.datos.db import crear_motor, sesion
from tests.conftest import ADMIN, CON_MARIADB, URL_PRUEBAS

CLAVE = "clave-de-prueba-larga"


@pytest.fixture
def base_con_datos(destino_db):
    motor = crear_motor(destino_db)
    from bitacora.datos import ejemplo
    with sesion(motor, ADMIN) as s:
        ejemplo.cargar(s)
    motor.dispose()
    return destino_db


def test_sin_clave_no_respalda(tmp_path, monkeypatch, base_con_datos):
    monkeypatch.delenv("BITACORA_RESPALDO_CLAVE", raising=False)
    with pytest.raises(rs.ErrorRespaldo, match="BITACORA_RESPALDO_CLAVE"):
        rs.respaldar(tmp_path / "r", base_con_datos)
    monkeypatch.setenv("BITACORA_RESPALDO_CLAVE", "corta")
    with pytest.raises(rs.ErrorRespaldo):
        rs.respaldar(tmp_path / "r", base_con_datos)
    assert not list((tmp_path / "r").glob("*")) if (tmp_path / "r").exists() else True


def test_respaldo_cifrado_se_puede_restaurar(tmp_path, monkeypatch, base_con_datos):
    monkeypatch.setenv("BITACORA_RESPALDO_CLAVE", CLAVE)
    if CON_MARIADB and not shutil.which("mariadb-dump"):
        pytest.skip("falta mariadb-dump")
    creados = rs.respaldar(tmp_path / "r", base_con_datos, ahora=datetime(2027, 1, 5, 2, 0))
    principal = tmp_path / "r" / "bitacora-20270105-0200.respaldo"
    assert principal in creados
    contenido = principal.read_bytes()
    assert respaldo.es_cifrado(contenido) and b"XXX-0000" not in contenido
    if os.name != "nt":                  # permisos de Linux (el servidor); Windows no los tiene
        assert stat.S_IMODE(os.stat(principal).st_mode) == 0o600
    datos = respaldo.leer_archivo(contenido, CLAVE)
    assert datos["tablas"]["vehiculo"]
    with pytest.raises(respaldo.ContrasenaIncorrecta):
        respaldo.leer_archivo(contenido, "otra-clave-larga")
    assert not list((tmp_path / "r").glob("*.tmp"))


@pytest.mark.skipif(not CON_MARIADB, reason="volcado completo: solo con MariaDB")
def test_volcado_mariadb_cifrado(tmp_path, monkeypatch, base_con_datos):
    if not shutil.which("mariadb-dump"):
        pytest.skip("falta mariadb-dump")
    monkeypatch.setenv("BITACORA_RESPALDO_CLAVE", CLAVE)
    creados = rs.respaldar(tmp_path / "r", URL_PRUEBAS, ahora=datetime(2027, 1, 5, 2, 0))
    volcado = tmp_path / "r" / "bitacora-20270105-0200.sql.cifrado"
    assert volcado in creados and b"CREATE TABLE" not in volcado.read_bytes()
    salida = tmp_path / "base.sql"
    assert cli.main(["descifrar", str(volcado), "--salida", str(salida)]) == 0
    sql = salida.read_text(encoding="utf-8")
    assert "CREATE TABLE `usuario`" in sql and "CREATE TABLE `vehiculo`" in sql


def test_volcado_no_pone_la_clave_en_la_orden(tmp_path, monkeypatch):
    """La contraseña de la base va por el entorno (MYSQL_PWD), no en los argumentos que ve `ps`."""
    from sqlalchemy.engine import make_url
    vistos = {}

    class R:
        returncode, stdout, stderr = 0, "-- volcado", ""

    def falso(orden, **k):
        vistos["orden"], vistos["env"] = orden, k["env"]
        return R()
    monkeypatch.setattr(rs.subprocess, "run", falso)
    texto = rs.volcado_mariadb(make_url("mariadb+pymysql://bitacora:secreta-123@db:3306/bitacora"), "mariadb-dump")
    assert texto == "-- volcado"
    assert not any("secreta-123" in parte for parte in vistos["orden"])
    assert vistos["env"]["MYSQL_PWD"] == "secreta-123"


def test_depurar_borra_solo_copias_viejas(tmp_path, monkeypatch):
    monkeypatch.setenv("BITACORA_RESPALDO_DIAS", "30")
    nombres = ["bitacora-20261101-0200.respaldo", "bitacora-20261101-0200.sql.cifrado",
               "bitacora-20261220-0200.respaldo", "otra-cosa-20200101.respaldo", "bitacora-notas.txt"]
    for n in nombres:
        (tmp_path / n).write_text("x")
    borrados = rs.depurar(tmp_path, datetime(2027, 1, 5))
    assert sorted(b.name for b in borrados) == sorted(nombres[:2])
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(nombres[2:])


def test_descifrar_con_clave_errada(tmp_path, monkeypatch, capsys):
    archivo = tmp_path / "x.sql.cifrado"
    archivo.write_bytes(respaldo.cifrar("SELECT 1;", CLAVE))
    monkeypatch.setenv("BITACORA_RESPALDO_CLAVE", "no-es-la-clave")
    assert cli.main(["descifrar", str(archivo), "--salida", str(tmp_path / "o.sql")]) == 1
    assert not (tmp_path / "o.sql").exists()
    monkeypatch.setenv("BITACORA_RESPALDO_CLAVE", CLAVE)
    assert cli.main(["descifrar", str(archivo), "--salida", str(tmp_path / "o.sql")]) == 0
    assert (tmp_path / "o.sql").read_text() == "SELECT 1;"
