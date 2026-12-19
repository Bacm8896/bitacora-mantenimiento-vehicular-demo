"""Ingreso con correo y contraseña del directorio (F8). El directorio se simula: ldap3 en modo de prueba
(MOCK_SYNC) para la búsqueda y la verificación, y una función falsa para las pruebas de la app."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from ldap3 import MOCK_SYNC, Connection, Server
from sqlmodel import select

from bitacora import autenticacion as au
from bitacora import usuarios
from bitacora.datos.db import sesion
from bitacora.dominio.modelos import Acceso, Rol, Usuario
from tests.conftest import ADMIN, motor_vacio

BASE = "DC=ejemplo,DC=test"
SERVICIO = f"CN=svc-bitacora,OU=Servicios,{BASE}"
PERSONA = f"CN=Persona Uno,OU=Personal,{BASE}"
CLAVE = "Clave-de-Prueba-1"        # ficticia


def _cfg(**cambios) -> au.Config:
    datos = dict(url="ldaps://directorio.ejemplo.test", starttls=False, ca=None, dominios=("ejemplo.test",),
                 base=BASE, cuenta=SERVICIO, clave_cuenta="clave-servicio")
    datos.update(cambios)
    return au.Config(**datos)


@pytest.fixture
def directorio():
    """Directorio simulado con una cuenta de servicio, una persona y una cuenta deshabilitada."""
    srv = Server("directorio-simulado")
    cx = Connection(srv, user=SERVICIO, password="clave-servicio", client_strategy=MOCK_SYNC)
    cx.strategy.add_entry(SERVICIO, {"userPassword": "clave-servicio", "objectClass": "user"})
    cx.strategy.add_entry(PERSONA, {"userPassword": CLAVE, "objectClass": "user", "mail": "persona.uno@ejemplo.test",
                                    "userPrincipalName": "puno@ejemplo.local", "userAccountControl": 512,
                                    "distinguishedName": PERSONA})
    baja = f"CN=Persona Baja,OU=Personal,{BASE}"
    cx.strategy.add_entry(baja, {"userPassword": CLAVE, "objectClass": "user", "mail": "persona.baja@ejemplo.test",
                                 "userAccountControl": 514, "distinguishedName": baja})
    return srv


def _verificar(srv, correo, clave, **cfg):
    return au.verificar_en_directorio(correo, clave, _cfg(**cfg), MOCK_SYNC, srv)


def test_directorio_busca_por_correo_y_comprueba_la_contrasena(directorio):
    assert _verificar(directorio, "persona.uno@ejemplo.test", CLAVE)
    assert not _verificar(directorio, "persona.uno@ejemplo.test", "otra-clave")
    assert not _verificar(directorio, "nadie@ejemplo.test", CLAVE)


def test_contrasena_vacia_nunca_entra(directorio):
    """En LDAP una contraseña vacía es un ingreso anónimo: no debe contar como correcto."""
    assert not _verificar(directorio, "persona.uno@ejemplo.test", "")


def test_cuenta_deshabilitada_no_entra(directorio):
    assert not _verificar(directorio, "persona.baja@ejemplo.test", CLAVE)


def test_correo_con_caracteres_de_filtro_no_amplia_la_busqueda(directorio):
    assert not _verificar(directorio, "*", CLAVE)
    assert not _verificar(directorio, "persona.uno@ejemplo.test)(mail=*", CLAVE)


def test_cuenta_de_servicio_mal_configurada_avisa(directorio):
    with pytest.raises(au.DirectorioNoDisponible):
        _verificar(directorio, "persona.uno@ejemplo.test", CLAVE, clave_cuenta="equivocada")


def test_configuracion_exige_conexion_cifrada(monkeypatch):
    monkeypatch.setenv("BITACORA_LDAP_DOMINIOS", "ejemplo.test")
    monkeypatch.delenv("BITACORA_LDAP_URL", raising=False)
    with pytest.raises(au.ErrorConfiguracion, match="BITACORA_LDAP_URL"):
        au.config()
    monkeypatch.setenv("BITACORA_LDAP_URL", "ldap://directorio.ejemplo.test")
    with pytest.raises(au.ErrorConfiguracion, match="cifrado"):
        au.config()
    monkeypatch.setenv("BITACORA_LDAP_STARTTLS", "1")
    assert au.config().starttls
    monkeypatch.setenv("BITACORA_LDAP_URL", "ldaps://directorio.ejemplo.test")
    monkeypatch.setenv("BITACORA_LDAP_CA", "/no/existe.pem")
    with pytest.raises(au.ErrorConfiguracion, match="certificado"):
        au.config()
    monkeypatch.delenv("BITACORA_LDAP_CA")
    monkeypatch.delenv("BITACORA_LDAP_DOMINIOS")
    with pytest.raises(au.ErrorConfiguracion, match="DOMINIOS"):
        au.config()


# --- Ingreso completo: directorio + lista de usuarios + registro ---------------------------------------------

@pytest.fixture
def servidor(monkeypatch):
    """Base con dos usuarios (uno activo, otro desactivado) y el directorio reemplazado por una función falsa."""
    monkeypatch.setenv("BITACORA_LDAP_URL", "ldaps://directorio.ejemplo.test")
    monkeypatch.setenv("BITACORA_LDAP_DOMINIOS", "ejemplo.test")
    for v in ("BITACORA_LDAP_CUENTA", "BITACORA_LDAP_CA", "BITACORA_LDAP_STARTTLS"):
        monkeypatch.delenv(v, raising=False)
    claves = {"persona.uno@ejemplo.test": CLAVE, "persona.baja@ejemplo.test": CLAVE,
              "sin.acceso@ejemplo.test": CLAVE}
    monkeypatch.setattr(au, "verificar_en_directorio", lambda correo, clave, cfg=None: claves.get(correo) == clave)
    motor = motor_vacio()
    with sesion(motor, ADMIN) as s:
        usuarios.crear(s, "persona.uno@ejemplo.test", "Persona Uno", Rol.editor)
        baja = usuarios.crear(s, "persona.baja@ejemplo.test", "Persona Baja", Rol.editor)
        usuarios.crear(s, ADMIN.correo, rol=Rol.admin)
        usuarios.activar(s, baja.id, False)
    return motor


def _resultados(s):
    return [(a.correo, a.resultado) for a in s.exec(select(Acceso).order_by(Acceso.id))]


def test_ingreso_correcto_da_el_rol_de_la_lista(servidor):
    with sesion(servidor) as s:
        r = au.ingresar(s, " Persona.Uno@ejemplo.test ", CLAVE, ip="10.1.1.5")
        assert r.ok and (r.identidad.correo, r.identidad.rol, r.identidad.ip) == (
            "persona.uno@ejemplo.test", Rol.editor, "10.1.1.5")
        assert _resultados(s)[-1] == ("persona.uno@ejemplo.test", "ingreso")
        assert s.exec(select(Usuario).where(Usuario.correo == "persona.uno@ejemplo.test")).one().ultimo_acceso


def test_mismo_mensaje_si_el_correo_no_existe_o_la_clave_es_mala(servidor):
    with sesion(servidor) as s:
        mala = au.ingresar(s, "persona.uno@ejemplo.test", "otra")
        nadie = au.ingresar(s, "nadie@ejemplo.test", CLAVE)
        assert not mala.ok and mala.mensaje == nadie.mensaje == au.MENSAJE_FALLO


def test_clave_correcta_sin_acceso_a_la_app(servidor):
    with sesion(servidor) as s:
        for correo in ("sin.acceso@ejemplo.test", "persona.baja@ejemplo.test"):
            r = au.ingresar(s, correo, CLAVE)
            assert not r.ok and r.mensaje == au.MENSAJE_SIN_ACCESO
        assert [x[1] for x in _resultados(s)] == ["sin_permiso", "sin_permiso"]


def test_otros_dominios_no_llegan_al_directorio(servidor, monkeypatch):
    llamadas = []
    monkeypatch.setattr(au, "verificar_en_directorio", lambda *a, **k: llamadas.append(a) or True)
    with sesion(servidor) as s:
        assert not au.ingresar(s, "persona@otro-dominio.test", CLAVE).ok
        assert not au.ingresar(s, "persona.uno@ejemplo.test", "x" * 1000).ok
    assert llamadas == []


def test_bloqueo_tras_varios_intentos_fallidos(servidor):
    ahora = datetime.now()
    with sesion(servidor) as s:
        for _ in range(au.INTENTOS_POR_CORREO):
            assert au.ingresar(s, "persona.uno@ejemplo.test", "mala", ahora=ahora).mensaje == au.MENSAJE_FALLO
        r = au.ingresar(s, "persona.uno@ejemplo.test", CLAVE, ahora=ahora)        # ni con la clave buena
        assert not r.ok and r.mensaje == au.MENSAJE_BLOQUEO
        assert _resultados(s)[-1] == ("persona.uno@ejemplo.test", "bloqueado")
        despues = ahora + timedelta(minutes=au.MINUTOS_BLOQUEO + 1)
        assert au.ingresar(s, "persona.uno@ejemplo.test", CLAVE, ahora=despues).ok


def test_bloqueo_por_computadora(servidor):
    with sesion(servidor) as s:
        for i in range(au.INTENTOS_POR_IP):
            au.ingresar(s, f"prueba{i}@ejemplo.test", "mala", ip="10.9.9.9")
        assert au.ingresar(s, "persona.uno@ejemplo.test", CLAVE, ip="10.9.9.9").mensaje == au.MENSAJE_BLOQUEO
        assert au.ingresar(s, "persona.uno@ejemplo.test", CLAVE, ip="10.9.9.10").ok


def test_la_contrasena_no_queda_en_ningun_registro(servidor):
    with sesion(servidor) as s:
        au.ingresar(s, "persona.uno@ejemplo.test", "Clave-Equivocada-Secreta")
        au.ingresar(s, "persona.uno@ejemplo.test", CLAVE)
        texto = repr([a.model_dump() for a in s.exec(select(Acceso))])
        assert "Secreta" not in texto and CLAVE not in texto


def test_cambio_de_rol_o_baja_se_aplica_en_la_sesion_abierta(servidor):
    with sesion(servidor) as s:
        ident = au.ingresar(s, "persona.uno@ejemplo.test", CLAVE).identidad
    with sesion(servidor, ADMIN) as s:
        u = usuarios.buscar(s, ident.correo)
        usuarios.cambiar_rol(s, u.id, Rol.lector)
    with sesion(servidor) as s:
        assert au.vigente(ident, s).rol == Rol.lector
    with sesion(servidor, ADMIN) as s:
        usuarios.activar(s, u.id, False)
    with sesion(servidor) as s:
        assert au.vigente(ident, s) is None


def test_sesion_vence_a_los_30_minutos_sin_uso():
    ahora = datetime(2027, 1, 1, 10, 0)
    assert not au.expirada(ahora - timedelta(minutes=29), ahora)
    assert au.expirada(ahora - timedelta(minutes=31), ahora)
    assert au.expirada(None, ahora)
