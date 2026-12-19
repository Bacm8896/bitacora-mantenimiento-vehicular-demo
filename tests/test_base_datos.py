"""F6: base configurable (SQLite o MariaDB), migraciones y traspaso de datos. Solo datos ficticios.

Corren con SQLite y, si se indica BITACORA_PRUEBAS_DB_URL, también contra MariaDB (ver tests/conftest.py)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlmodel import SQLModel, select

from bitacora import cli
from bitacora import servicios as sv
from bitacora.datos import db, ejemplo, traspaso
from bitacora.datos.db import crear_motor, sesion
from bitacora.dominio.modelos import Categoria, Evento, Mantenimiento, Vehiculo
from tests.conftest import ADMIN, CON_MARIADB, motor_vacio, preventivo

HOY = date(2026, 12, 15)


def _ultima_version() -> str:
    from alembic.script import ScriptDirectory
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRACIONES))
    return ScriptDirectory.from_config(cfg).get_current_head()


ULTIMA_VERSION = _ultima_version()


# --- Qué base se usa -----------------------------------------------------------------------------------------

def test_sin_variables_usa_el_archivo_sqlite(tmp_path, monkeypatch):
    monkeypatch.delenv("BITACORA_DB_URL", raising=False)
    monkeypatch.setenv("BITACORA_DB", str(tmp_path / "b.db"))
    url = db.url_db()
    assert db.es_sqlite(url) and db.ruta_sqlite(url) == tmp_path / "b.db"


def test_direccion_de_mariadb_y_contrasena_aparte(monkeypatch):
    monkeypatch.setenv("BITACORA_DB_URL", "mariadb+pymysql://bitacora@servidor:3306/bitacora")
    monkeypatch.setenv("BITACORA_DB_CLAVE", "cl@ve:con/raros#1")
    url = db.url_db()
    assert db.es_mariadb(url) and not db.es_sqlite(url) and db.ruta_sqlite(url) is None
    assert url.password == "cl@ve:con/raros#1"          # sin escaparla en la dirección
    assert url.query["charset"] == "utf8mb4"
    assert "cl@ve" not in db.describir(url) and "***" in db.describir(url)


def test_la_contrasena_de_la_direccion_tiene_prioridad(monkeypatch):
    monkeypatch.setenv("BITACORA_DB_URL", "mariadb+pymysql://bitacora:propia@servidor/bitacora")
    monkeypatch.setenv("BITACORA_DB_CLAVE", "otra-clave")
    assert db.url_db().password == "propia"


# --- Esquema y migraciones ------------------------------------------------------------------------------------

def test_esquema_de_las_migraciones_igual_a_los_modelos():
    """Si alguien cambia un modelo sin agregar la migración, esta prueba falla."""
    motor = motor_vacio()
    assert db.version_esquema(motor) == ULTIMA_VERSION
    with motor.connect() as cx:
        diferencias = compare_metadata(MigrationContext.configure(cx, opts={"compare_type": True}),
                                       SQLModel.metadata)
    assert diferencias == []


def test_abrir_dos_veces_no_cambia_nada():
    motor = motor_vacio()
    with sesion(motor, ADMIN) as s:
        sv.crear_vehiculo(s, "TST-0001", km_inicial=10)
    db.preparar_esquema(motor)
    with sesion(motor, ADMIN) as s:
        assert s.exec(select(Vehiculo)).one().placa == "TST-0001"


@pytest.mark.solo_sqlite
def test_base_de_la_version_1_0_0_se_adopta_sin_perder_datos(tmp_path):
    """Base hecha antes de las migraciones (sin versión) y sin una columna que se agregó después."""
    ruta = tmp_path / "antigua.db"
    viejo = crear_motor(ruta, preparar=False)
    SQLModel.metadata.create_all(viejo)
    viejo.dispose()
    cx = sqlite3.connect(ruta)
    cx.execute("DROP INDEX ix_mantenimiento_clave_origen")
    for tabla in ("usuario", "acceso"):                     # tablas y columnas que la 1.0.0 no tenía
        cx.execute(f"DROP TABLE {tabla}")
    cx.execute("ALTER TABLE evento DROP COLUMN usuario")
    cx.execute("ALTER TABLE evento DROP COLUMN ip")
    cx.execute("ALTER TABLE vehiculo DROP COLUMN tolerancia_atraso_km")
    cx.execute("INSERT INTO vehiculo (placa, marca, modelo, chasis, motor, km_inicial, intervalo_km, aviso_km, estado)"
               " VALUES ('TST-0009', 'Marca', '', '', '', 10, 5000, 1000, 'activo')")
    cx.commit()
    cx.close()

    motor = crear_motor(ruta)
    assert db.version_esquema(motor) == ULTIMA_VERSION
    with sesion(motor, ADMIN) as s:
        v = s.exec(select(Vehiculo)).one()
        assert (v.placa, v.marca, v.tolerancia_atraso_km) == ("TST-0009", "Marca", 1000)   # valor del modelo
    with motor.connect() as cx:
        assert compare_metadata(MigrationContext.configure(cx), SQLModel.metadata) == []


# --- Tipos que en MariaDB podrían cortar datos ----------------------------------------------------------------

def test_textos_largos_y_hora_con_microsegundos(s, vehiculo, contrato):
    largo = "Cambio de pastillas, discos y revisión completa del sistema de frenos. " * 8   # > 255 caracteres
    d = preventivo(vehiculo.id, 55000, date(2027, 2, 10), date(2027, 2, 12), contrato.id, observacion=largo)
    d.items[0].descripcion = largo
    m = sv.registrar_mantenimiento(s, d).mantenimiento
    s.expire_all()
    m = s.get(Mantenimiento, m.id)
    assert m.observacion == largo and len(largo) > 255
    assert any(i.descripcion == largo and i.categoria == Categoria.mano_obra for i in m.items)
    s.add(Evento(momento=datetime(2027, 1, 1, 10, 0, 0, 123456), entidad="prueba", accion="crear"))
    s.commit()
    s.expire_all()
    assert s.exec(select(Evento).where(Evento.entidad == "prueba")).one().momento.microsecond == 123456


# --- Traspaso de datos (SQLite de la computadora -> MariaDB del servidor) -------------------------------------

@pytest.fixture
def origen_sqlite(tmp_path):
    ruta = tmp_path / "computadora.db"
    motor = crear_motor(ruta)
    with sesion(motor, ADMIN) as s:
        ejemplo.cargar(s, HOY)
    motor.dispose()
    return ruta


def test_traspaso_copia_todo_y_verifica(origen_sqlite):
    origen = crear_motor(origen_sqlite)
    destino = motor_vacio(segunda=True)
    with sesion(origen, ADMIN) as so, sesion(destino, ADMIN) as sd:
        cuentas = traspaso.traspasar(so, sd)
        assert cuentas["vehiculo"] == 1 and cuentas["mantenimiento"] >= 3 and cuentas["evento"] > 0
        assert traspaso.comparar(so, sd) == ["evento"]             # solo el evento que deja el traspaso
        ultimo = sd.exec(select(Evento).order_by(Evento.id.desc())).first()
        assert (ultimo.accion, ultimo.usuario) == ("traspasar", ADMIN.correo)
        v = sd.exec(select(Vehiculo)).one()
        assert sv.estado_vehiculo(sd, v.id, HOY).km_actual == sv.estado_vehiculo(so, v.id, HOY).km_actual
        # la base de destino sigue funcionando: los identificadores nuevos no chocan con los copiados
        nuevo = sv.crear_vehiculo(sd, "TST-0100", km_inicial=0)
        assert nuevo.id > v.id
    origen.dispose()


def test_traspaso_a_un_servidor_con_su_primer_administrador(origen_sqlite, monkeypatch):
    """El servidor recién instalado ya creó su primer administrador: el traspaso igual se hace y el registro de
    esa alta queda en la bitácora de cambios, después de los eventos copiados."""
    from bitacora import usuarios
    from bitacora.datos import respaldo
    from bitacora.seguridad import SISTEMA
    monkeypatch.setenv("BITACORA_ADMIN_INICIAL", ADMIN.correo)
    origen = crear_motor(origen_sqlite)
    destino = motor_vacio(segunda=True)
    with sesion(destino, SISTEMA) as sd:
        usuarios.asegurar_admin_inicial(sd)
        assert respaldo.vacia(sd)
    with sesion(origen, ADMIN) as so, sesion(destino, ADMIN) as sd:
        traspaso.traspasar(so, sd)
        eventos = list(sd.exec(select(Evento).order_by(Evento.id)))
        altas = [e for e in eventos if e.entidad == "usuario"]
        assert len(altas) == 1 and altas[0].detalle["correo"] == ADMIN.correo
        assert altas[0].id > max(e.id for e in eventos if e.entidad not in ("usuario", "respaldo"))
        assert eventos[-1].accion == "traspasar"
        assert usuarios.buscar(sd, ADMIN.correo) is not None
    origen.dispose()


def test_traspaso_solo_a_una_base_vacia(origen_sqlite):
    origen = crear_motor(origen_sqlite)
    destino = motor_vacio(segunda=True)
    with sesion(destino, ADMIN) as sd:
        sv.crear_vehiculo(sd, "TST-0200", km_inicial=0)
    with sesion(origen, ADMIN) as so, sesion(destino, ADMIN) as sd:
        with pytest.raises(ValueError, match="vacía"):
            traspaso.traspasar(so, sd)
        assert sd.exec(select(Vehiculo)).one().placa == "TST-0200"      # no tocó lo que había
    origen.dispose()


def test_consola_traspasar(origen_sqlite, destino_db, capsys):
    assert cli.main(["traspasar", "--origen", str(origen_sqlite), "--destino", destino_db]) == 0
    salida = capsys.readouterr().out
    assert "Traspaso completo y verificado" in salida and "vehiculo: 1" in salida
    if CON_MARIADB:
        assert "clave" not in salida.split("->")[1]                   # la contraseña no se muestra
    assert cli.main(["traspasar", "--origen", str(origen_sqlite), "--destino", destino_db]) == 1   # ya tiene datos
    assert "No se hizo el traspaso" in capsys.readouterr().out
