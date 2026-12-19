"""Entrega (F5): respaldo cifrado, copia diaria, datos de ejemplo y modo demostración. Solo datos ficticios."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlmodel import select

import bitacora
from bitacora import servicios as sv
from bitacora.datos import ejemplo, respaldo
from bitacora.datos.db import crear_motor, sesion
from bitacora.dominio.modelos import Mantenimiento, UsoDiario, Vehiculo
from tests.conftest import ADMIN, motor_vacio

RAIZ = Path(__file__).resolve().parents[1]
CLAVE = "clave-de-prueba-123"
HOY = date(2026, 12, 15)


@pytest.fixture
def con_ejemplo():
    s = sesion(motor_vacio(), ADMIN)
    ejemplo.cargar(s, HOY)
    yield s
    s.close()


def test_version_de_entrega():
    assert bitacora.__version__ == "1.0.0"
    assert 'version = "1.0.0"' in (RAIZ / "pyproject.toml").read_text(encoding="utf-8")


def test_ejemplo_carga_datos_ficticios_y_coherentes(con_ejemplo):
    s = con_ejemplo
    v = s.exec(select(Vehiculo)).one()
    assert v.placa == "XXX-0000"
    assert len(s.exec(select(Mantenimiento)).all()) >= 3
    assert s.exec(select(UsoDiario)).all()
    e = sv.estado_vehiculo(s, v.id, HOY)
    tipos = {a.tipo for a in e.alertas}
    assert "posible_reclamo_garantia" in tipos       # el correctivo de ejemplo cae en garantía
    assert not [a for a in e.alertas if a.tipo.startswith("km_")], e.alertas  # el uso no retrocede


def test_respaldo_cifrado_ida_y_vuelta(con_ejemplo):
    contenido = respaldo.exportar_cifrado(con_ejemplo, CLAVE)
    assert respaldo.es_cifrado(contenido)
    assert b"XXX-0000" not in contenido                 # no viaja en claro
    datos = respaldo.leer_archivo(contenido, CLAVE)

    destino = sesion(motor_vacio(segunda=True), ADMIN)
    assert respaldo.vacia(destino)
    cuentas = respaldo.importar(destino, datos)
    assert cuentas["mantenimiento"] == len(con_ejemplo.exec(select(Mantenimiento)).all())
    assert destino.exec(select(Vehiculo)).one().placa == "XXX-0000"
    v = destino.exec(select(Vehiculo)).one()
    assert sv.estado_vehiculo(destino, v.id, HOY).km_actual == sv.estado_vehiculo(con_ejemplo, v.id, HOY).km_actual


def test_respaldo_contrasena_incorrecta_o_corta(con_ejemplo):
    contenido = respaldo.exportar_cifrado(con_ejemplo, CLAVE)
    with pytest.raises(respaldo.ContrasenaIncorrecta):
        respaldo.leer_archivo(contenido, "otra-clave-xyz")
    with pytest.raises(ValueError):
        respaldo.exportar_cifrado(con_ejemplo, "corta")


def test_restaurar_sobre_base_con_datos_exige_reemplazar(con_ejemplo):
    datos = respaldo.exportar(con_ejemplo)
    with pytest.raises(ValueError):
        respaldo.importar(con_ejemplo, datos)
    respaldo.importar(con_ejemplo, datos, reemplazar=True)
    assert len(con_ejemplo.exec(select(Vehiculo)).all()) == 1


def test_restaurar_conserva_los_eventos_de_usuarios_del_servidor(con_ejemplo):
    """Restaurar reemplaza los datos, pero el registro de altas y cambios de usuarios de este servidor queda."""
    from bitacora import usuarios
    from bitacora.dominio.modelos import Evento, Rol
    datos = respaldo.exportar(con_ejemplo)
    usuarios.crear(con_ejemplo, "nuevo@ejemplo.test", "Persona nueva", Rol.lector)
    respaldo.importar(con_ejemplo, datos, reemplazar=True)
    eventos = con_ejemplo.exec(select(Evento).order_by(Evento.id)).all()
    altas = [e for e in eventos if e.entidad == "usuario" and e.detalle.get("correo") == "nuevo@ejemplo.test"]
    assert len(altas) == 1
    assert [e.accion for e in eventos][-1] == "restaurar"
    assert len(eventos) == len(datos["tablas"]["evento"]) + 2


@pytest.mark.solo_sqlite
def test_copia_diaria_una_por_dia_y_rotacion(tmp_path):
    ruta = tmp_path / "bitacora.db"
    with sesion(crear_motor(ruta), ADMIN) as s:
        sv.crear_vehiculo(s, "XXX-0001", km_inicial=0)
    carpeta = tmp_path / "respaldos"
    assert respaldo.copia_diaria(ruta, hoy=HOY).exists()
    assert respaldo.copia_diaria(ruta, hoy=HOY) is None          # una por día
    for d in range(1, respaldo.COPIAS_A_CONSERVAR + 5):
        respaldo.copia_diaria(ruta, hoy=date(2027, 1, d))
    assert len(list(carpeta.glob("*.db"))) == respaldo.COPIAS_A_CONSERVAR
    copia = sorted(carpeta.glob("*.db"))[-1]
    with sesion(crear_motor(copia), ADMIN) as s:
        assert s.exec(select(Vehiculo)).one().placa == "XXX-0001"


def test_modo_demostracion_carga_el_ejemplo_y_avisa(tmp_path, monkeypatch):
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    ruta = tmp_path / "demo" / "bitacora.db"
    monkeypatch.setenv("BITACORA_DEMO", "1")
    monkeypatch.setenv("BITACORA_DB", str(ruta))
    monkeypatch.setenv("BITACORA_SALIDAS", str(tmp_path / "salidas"))
    at = AppTest.from_file(str(RAIZ / "app" / "inicio.py"), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("demostración" in w.value for w in at.sidebar.warning)
    with sesion(crear_motor(ruta), ADMIN) as s:
        assert s.exec(select(Vehiculo)).one().placa == "XXX-0000"


def test_entrega_completa():
    for archivo in ["iniciar.bat", "herramientas/puerto.ps1", "herramientas/crear_acceso_directo.ps1",
                    "herramientas/preparar_paquetes.bat", "docs/manual.md", "ejemplos/gestor_ejemplo.json"]:
        assert (RAIZ / archivo).exists(), archivo
    bat = (RAIZ / "iniciar.bat").read_bytes()
    assert b"\r\n" in bat and b"8641" in bat and b"8642" in bat and b"BITACORA_DEMO" in bat
    assert b"PUERTO+=2" in bat                 # si el puerto esta ocupado prueba el siguiente (real/demo no se cruzan)
