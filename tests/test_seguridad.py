"""Usuarios, roles y auditoría (F7): permisos en la base, bitácora firmada y registro de accesos."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlmodel import select

from bitacora import servicios as sv
from bitacora import usuarios
from bitacora.datos import respaldo
from bitacora.datos.db import sesion
from bitacora.dominio.modelos import Acceso, Evento, Rol, Usuario, Vehiculo
from bitacora.seguridad import SISTEMA, SinPermiso, asignar
from tests.conftest import ADMIN, CHOFER, SUPERVISOR, motor_vacio


@pytest.fixture
def motor():
    return motor_vacio()


@pytest.fixture
def base(motor):
    """Un vehículo, un mantenimiento y tres usuarios (uno por rol)."""
    with sesion(motor, ADMIN) as s:
        sv.crear_vehiculo(s, "tst-0001", km_inicial=10)
        for ident in (ADMIN, CHOFER, SUPERVISOR):
            usuarios.crear(s, ident.correo, ident.nombre, ident.rol)
    return motor


def _vehiculo(s) -> Vehiculo:
    return s.exec(select(Vehiculo)).one()


def test_sin_identidad_no_se_guarda_nada(motor):
    with sesion(motor) as s:
        with pytest.raises(SinPermiso, match="No se identificó"):
            sv.crear_vehiculo(s, "tst-0002", km_inicial=0)
        s.rollback()
        assert s.exec(select(Vehiculo)).all() == []          # pero sí se puede leer


def test_lector_solo_consulta(base):
    with sesion(base, SUPERVISOR) as s:
        v = _vehiculo(s)
        assert sv.estado_vehiculo(s, v.id, date(2027, 1, 1)).km_actual == 10       # leer: sí
        with pytest.raises(SinPermiso, match="solo consulta"):
            sv.crear_conductor(s, "Conductor Nuevo")
        s.rollback()
        with pytest.raises(SinPermiso):
            sv.registrar_uso(s, v.id, date(2027, 1, 2), km_inicio=10, km_fin=50)
        s.rollback()
        v.km_inicial = 999                                     # ni cambiando un objeto a mano
        with pytest.raises(SinPermiso):
            s.commit()
        s.rollback()
    with sesion(base, ADMIN) as s:
        assert _vehiculo(s).km_inicial == 10


def test_chofer_solo_registra_el_uso_diario_y_la_gasolina(base):
    with sesion(base, ADMIN) as s:
        conductor = sv.crear_conductor(s, "Conductor Uno").id
    with sesion(base, CHOFER) as s:
        v = _vehiculo(s)
        sv.registrar_lectura(s, v.id, date(2027, 1, 2), 60, conductor_id=conductor, km_partida=10)
        sv.registrar_lectura(s, v.id, date(2027, 1, 4), 90)
        sv.registrar_lectura(s, v.id, date(2027, 1, 2), 70, km_partida=10)         # corrige y encadena el día 4
        sv.registrar_uso(s, v.id, date(2027, 1, 3), usado=False)
        assert [(u.usado, u.km_inicio, u.km_fin) for u in sv.usos_de(s, v.id)] == [
            (True, 10, 70), (False, None, None), (True, 70, 90)]
        ev = s.exec(select(Evento).where(Evento.entidad == "uso_diario")).all()
        assert {e.usuario for e in ev} == {CHOFER.correo}
        carga = sv.registrar_carga_combustible(s, v.id, date(2027, 1, 2), 1000, factura="001-001-000000001")
        assert sv.anular_carga_combustible(s, carga.id, "valor equivocado").anulado

        def borrar_dia():
            s.delete(sv.usos_de(s, v.id)[0])
            s.commit()

        def mezclar():                                         # un día válido no deja pasar otro cambio
            sv.usos_de(s, v.id)[0].observacion = "cambio"
            v.km_inicial = 0
            s.commit()

        for accion in (lambda: sv.crear_conductor(s, "Conductor Nuevo"),
                       lambda: sv.registrar_contrato(s, "OC-PRUEBA-009"),
                       lambda: sv.actualizar_vehiculo(s, v.id, {"marca": "Otra"}),
                       lambda: sv.guardar_firmas(s, {"unidad": "Otra"}),
                       borrar_dia, mezclar):
            with pytest.raises(SinPermiso, match="solo puede registrar el uso diario y la gasolina"):
                accion()
            s.rollback()
        assert len(sv.usos_de(s, v.id)) == 3 and _vehiculo(s).km_inicial == 10


def test_chofer_no_administra_usuarios(base):
    with sesion(base, CHOFER) as s:
        with pytest.raises(SinPermiso, match="administrador"):
            usuarios.crear(s, "otra@ejemplo.test")
        u = usuarios.buscar(s, SUPERVISOR.correo)
        with pytest.raises(SinPermiso):
            usuarios.cambiar_rol(s, u.id, Rol.admin)            # no puede subirse ni subir a otros
        u.rol = Rol.admin                                      # tampoco cambiando el objeto a mano
        with pytest.raises(SinPermiso):
            s.commit()
        s.rollback()
        with pytest.raises(SinPermiso):
            respaldo.importar(s, respaldo.exportar(s), reemplazar=True)


def test_cada_cambio_queda_firmado_con_usuario_e_ip(base):
    with sesion(base, CHOFER) as s:
        sv.registrar_uso(s, _vehiculo(s).id, date(2027, 1, 2), usado=False)
    with sesion(base) as s:                                    # leer no necesita identidad
        ev = s.exec(select(Evento).where(Evento.entidad == "uso_diario").order_by(Evento.id.desc())).first()
        assert (ev.usuario, ev.ip) == (CHOFER.correo, CHOFER.ip)
        alta = s.exec(select(Evento).where(Evento.entidad == "usuario", Evento.accion == "crear")).all()
        assert {e.usuario for e in alta} == {ADMIN.correo}


def test_la_bitacora_y_los_accesos_no_se_modifican_ni_borran(base):
    with sesion(base) as s:
        usuarios.registrar_acceso(s, SUPERVISOR.correo, "ingreso", ip="10.0.0.3")
    with sesion(base, ADMIN) as s:                             # ni siquiera un administrador
        ev = s.exec(select(Evento)).first()
        ev.accion = "otra cosa"
        with pytest.raises(SinPermiso, match="no se pueden modificar"):
            s.commit()
        s.rollback()
        s.delete(s.exec(select(Acceso)).one())
        with pytest.raises(SinPermiso):
            s.commit()
        s.rollback()
        assert s.exec(select(Acceso)).one().resultado == "ingreso"


def test_usuarios_correo_unico_en_minusculas_y_valido(motor):
    with sesion(motor, ADMIN) as s:
        u = usuarios.crear(s, "  Persona.Uno@Ejemplo.TEST ", "Persona Uno", Rol.editor)
        assert u.correo == "persona.uno@ejemplo.test"
        with pytest.raises(sv.ErrorValidacion, match="Ya existe"):
            usuarios.crear(s, "PERSONA.UNO@ejemplo.test")
        with pytest.raises(sv.ErrorValidacion, match="no es un correo"):
            usuarios.crear(s, "persona sin arroba")
        assert usuarios.buscar(s, "persona.UNO@ejemplo.test").id == u.id


def test_siempre_queda_un_administrador_activo(base):
    with sesion(base, ADMIN) as s:
        admin = usuarios.buscar(s, ADMIN.correo)
        with pytest.raises(sv.ErrorValidacion, match="al menos un administrador"):
            usuarios.activar(s, admin.id, False)
        with pytest.raises(sv.ErrorValidacion, match="al menos un administrador"):
            usuarios.cambiar_rol(s, admin.id, Rol.lector)
        otro = usuarios.buscar(s, CHOFER.correo)
        usuarios.cambiar_rol(s, otro.id, Rol.admin)
        usuarios.activar(s, admin.id, False)                   # ahora sí: queda el otro
        assert not usuarios.buscar(s, ADMIN.correo).activo
        acciones = [e.accion for e in s.exec(select(Evento).where(Evento.entidad == "usuario")
                                              .order_by(Evento.id))]
        assert acciones[-2:] == ["cambiar_rol", "desactivar"]


def test_admin_inicial_solo_si_no_hay_usuarios(motor, monkeypatch):
    monkeypatch.setenv("BITACORA_ADMIN_INICIAL", "Primera.Admin@ejemplo.test")
    with sesion(motor) as s:                                   # al arrancar todavía no hay nadie identificado
        u = usuarios.asegurar_admin_inicial(s)
        assert (u.correo, u.rol) == ("primera.admin@ejemplo.test", Rol.admin)
        assert usuarios.asegurar_admin_inicial(s, "otra@ejemplo.test") is None     # ya hay usuarios
        assert len(s.exec(select(Usuario)).all()) == 1
        with pytest.raises(SinPermiso):                        # la identidad del sistema no quedó puesta
            sv.crear_vehiculo(s, "tst-0003", km_inicial=0)
        s.rollback()
    monkeypatch.delenv("BITACORA_ADMIN_INICIAL")
    with sesion(motor_vacio()) as s:
        assert usuarios.asegurar_admin_inicial(s) is None      # sin correo configurado no crea nada


def test_accesos_se_conservan_un_anio(motor):
    ahora = datetime(2027, 6, 1, 12, 0)
    with sesion(motor) as s:
        s.add(Acceso(momento=ahora - timedelta(days=400), correo="vieja@ejemplo.test", resultado="ingreso"))
        s.add(Acceso(momento=ahora - timedelta(days=30), correo="reciente@ejemplo.test", resultado="rechazado"))
        s.commit()
        with pytest.raises(SinPermiso):
            usuarios.depurar_accesos(s, ahora)
        s.rollback()
        asignar(s, SISTEMA)
        assert usuarios.depurar_accesos(s, ahora) == 1
        assert [a.correo for a in usuarios.accesos(s)] == ["reciente@ejemplo.test"]
        ev = s.exec(select(Evento).where(Evento.accion == "depurar")).one()
        assert (ev.usuario, ev.detalle["borrados"]) == ("sistema", 1)


def test_restaurar_respaldo_no_toca_usuarios_ni_accesos(base):
    with sesion(base, ADMIN) as s:
        datos = respaldo.exportar(s)
        assert "usuario" not in datos["tablas"] and "acceso" not in datos["tablas"]
        usuarios.registrar_acceso(s, ADMIN.correo, "ingreso")
        respaldo.importar(s, datos, reemplazar=True)
        assert {u.correo for u in usuarios.listar(s)} == {ADMIN.correo, CHOFER.correo, SUPERVISOR.correo}
        assert len(usuarios.accesos(s)) == 1
        ultimo = s.exec(select(Evento).order_by(Evento.id.desc())).first()
        assert (ultimo.accion, ultimo.usuario) == ("restaurar", ADMIN.correo)
