"""Humo de la interfaz: cada página carga sin errores (base vacía y con datos) y las acciones principales
llegan a la base."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlmodel import select

from bitacora import servicios as sv
from bitacora.datos.db import crear_motor, sesion
from bitacora.dominio.modelos import CargaCombustible, Conductor, Evento, Rol, UsoDiario, Usuario, Vehiculo
from bitacora.ingreso import gestor as ig
from tests.conftest import ADMIN, CHOFER, SUPERVISOR

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
RAIZ = Path(__file__).resolve().parents[1]
ENTRADA = str(RAIZ / "app" / "inicio.py")
PAGINAS = ["paginas/resumen.py", "paginas/mantenimientos.py", "paginas/garantias.py", "paginas/uso.py",
           "paginas/gasolina.py", "paginas/reportes.py", "paginas/vehiculo.py", "paginas/ajustes.py", "paginas/ayuda.py"]
DATOS = Path(__file__).parent / "datos" / "gestor_ficticio.json"


def _app():
    return AppTest.from_file(ENTRADA, default_timeout=60)


def _sin_errores(at):
    assert not at.exception, [e.value for e in at.exception]


@pytest.fixture
def vacia(destino_db, tmp_path, monkeypatch):
    """Base vacía para la app: archivo SQLite, o la base de pruebas de MariaDB (BITACORA_DB_URL)."""
    if "://" in destino_db:
        monkeypatch.setenv("BITACORA_DB_URL", destino_db)
        monkeypatch.setenv("BITACORA_ARCHIVOS", str(tmp_path / "archivos"))
    else:
        monkeypatch.setenv("BITACORA_DB", destino_db)
    monkeypatch.setenv("BITACORA_SALIDAS", str(tmp_path / "salidas"))
    return destino_db


@pytest.fixture
def con_datos(vacia):
    motor = crear_motor(vacia)
    with sesion(motor, ADMIN) as s:
        v = sv.crear_vehiculo(s, "XXX-0000", km_inicial=10, fecha_adquisicion=date(2025, 1, 15))
        sv.registrar_garantia_fabrica(s, v.id, date(2025, 1, 15), meses=36, km_hasta=100000)
        sv.registrar_documento(s, v.id, "soat", vencimiento=date.today() + timedelta(days=10))
        ig.importar(s, ig.leer(DATOS))
        c = sv.crear_conductor(s, "Conductor Uno")
        ayer = date.today() - timedelta(days=1)
        sv.registrar_uso(s, v.id, ayer, km_inicio=48000, km_fin=48100, conductor_id=c.id)
        sv.registrar_carga_combustible(s, v.id, ayer, 2500, galones="10", km=48100)
    motor.dispose()
    return vacia


@pytest.mark.parametrize("pagina", PAGINAS)
def test_paginas_con_datos(con_datos, pagina):
    at = _app()
    at.run()
    at.switch_page(pagina).run()
    _sin_errores(at)
    assert at.title[0].value


def test_base_vacia_pide_el_vehiculo(vacia):
    for pagina in PAGINAS:
        at = _app()
        at.run()
        at.switch_page(pagina).run()
        _sin_errores(at)


def test_registrar_vehiculo_desde_inicio(vacia):
    at = _app()
    at.run()
    at.text_input[0].input("tst-0009")
    at.text_input[1].input("Marca")
    at.button[0].click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        assert s.exec(select(Vehiculo)).one().placa == "TST-0009"


def test_registrar_un_dia_de_uso(con_datos):
    at = _app()
    at.run()
    at.switch_page("paginas/uso.py").run()
    # solo se anota el odómetro al terminar el día; la lectura anterior (48.100) la pone la app
    assert next(t for t in at.text_input if t.label == "Lectura anterior").value == "48.100 km"
    next(n for n in at.number_input if n.label == "Km del odómetro al terminar el día").set_value(48180)
    next(b for b in at.button if b.label == "Guardar día").click().run()
    _sin_errores(at)
    assert any("80 km usados" in x.value for x in at.success)
    with sesion(crear_motor(con_datos), ADMIN) as s:
        u = s.exec(select(UsoDiario).where(UsoDiario.fecha == date.today())).one()
        assert (u.km_inicio, u.km_fin) == (48100, 48180)


def test_agregar_conductor(con_datos):
    at = _app()
    at.run()
    at.switch_page("paginas/ajustes.py").run()
    next(t for t in at.text_input if t.label == "Nombre del conductor").input("Conductor Dos")
    next(b for b in at.button if b.label == "Agregar conductor").click().run()
    _sin_errores(at)
    with sesion(crear_motor(con_datos), ADMIN) as s:
        assert {c.nombres for c in s.exec(select(Conductor))} == {"Conductor Uno", "Conductor Dos"}


def test_registro_manual_de_mantenimiento(con_datos):
    at = _app()
    at.run()
    at.switch_page("paginas/mantenimientos.py").run()
    _sin_errores(at)
    # el formulario manual es el último de la página
    next(t for t in reversed(at.text_input) if t.label == "Nombre").input("Cambio de batería")
    next(sb for sb in reversed(at.selectbox) if sb.label == "Tipo").set_value("correctivo")
    next(d for d in reversed(at.date_input) if d.label == "Fecha de ejecución").set_value(date(2027, 1, 20))
    next(n for n in reversed(at.number_input) if n.label == "Total con IVA ($)").set_value(120.5)
    next(b for b in reversed(at.button) if b.label == "Guardar mantenimiento").click().run()
    _sin_errores(at)
    assert any("Guardado" in x.value for x in at.success)
    with sesion(crear_motor(con_datos), ADMIN) as s:
        ms = sv.mantenimientos_de(s, s.exec(select(Vehiculo)).one().id)
        m = next(m for m in ms if m.nombre == "Cambio de batería")
        assert (m.tipo.value, m.total_c, m.origen.value) == ("correctivo", 12050, "manual")


def test_generar_bitacora_desde_reportes(con_datos, tmp_path):
    at = _app()
    at.run()
    at.switch_page("paginas/reportes.py").run()
    for cb in at.checkbox:
        if cb.label == "También en PDF":
            cb.uncheck()
    next(b for b in at.button if b.label == "Generar bitácora").click().run()
    _sin_errores(at)
    assert any("Generado" in x.value for x in at.success)
    assert list((tmp_path / "salidas").glob("Bitacora_Mantenimientos_XXX-0000_*.docx"))


def test_cargar_documentos_memorando_y_factura(vacia, tmp_path):
    """Varios documentos del mismo mantenimiento: el memorando da los valores y la factura el km real."""
    import docx
    from tests.test_documentos_historicos import MEMO, XML
    with sesion(crear_motor(vacia), ADMIN) as s:
        sv.crear_vehiculo(s, "XXX-0000", km_inicial=10, fecha_adquisicion=date(2025, 1, 15))
    doc = docx.Document()
    for linea in MEMO.splitlines():
        doc.add_paragraph(linea)
    ruta = tmp_path / "memo.docx"
    doc.save(ruta)
    at = _app()
    at.run()
    at.switch_page("paginas/mantenimientos.py").run()
    next(u for u in at.file_uploader if u.key == "acta_archivos").set_value([
        ("memo.docx", ruta.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("factura.xml", XML.encode("utf-8"), "text/xml")]).run()
    _sin_errores(at)
    km = next(n for n in at.number_input if n.label == "Km de ingreso al taller")
    assert km.value == 30412
    assert next(t for t in at.text_input if t.label == "Número de acta").value == "REG-PRUEBA-2026-0007"
    next(b for b in at.button if b.label == "Guardar mantenimiento").click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        m = sv.mantenimientos_de(s, s.exec(select(Vehiculo)).one().id)[0]
        assert (m.km_programado, m.km_ingreso, m.total_c, m.origen.value) == (30000, 30412, 13800, "acta")
        assert sorted(r.tipo for r in m.respaldos) == ["acta", "factura", "informe", "memorando"]
        assert next(r for r in m.respaldos if r.tipo == "factura").archivo.endswith("factura.xml")


def test_agregar_contrato_desde_la_orden_de_compra(vacia, tmp_path):
    import docx
    from tests.test_contratos import OC_2025
    from bitacora.dominio.modelos import Contrato
    with sesion(crear_motor(vacia), ADMIN) as s:
        sv.crear_vehiculo(s, "XXX-0000", km_inicial=10)
    doc = docx.Document()
    for linea in OC_2025.splitlines():
        doc.add_paragraph(linea)
    ruta = tmp_path / "oc.docx"
    doc.save(ruta)
    at = _app()
    at.run()
    at.switch_page("paginas/ajustes.py").run()
    next(u for u in at.file_uploader if u.key == "oc_archivo").set_value(
        [("oc.docx", ruta.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]).run()
    _sin_errores(at)
    assert next(t for t in at.text_input if t.label == "Código de la OC o contrato").value == "IC-PRUEBA-901-2025"
    next(b for b in at.button if b.label == "Agregar contrato").click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        c = s.exec(select(Contrato)).one()
        assert (c.codigo, c.proveedor, c.fecha_fin) == ("IC-PRUEBA-901-2025", "TALLER DEMO CIA LTDA", date(2025, 12, 31))
        assert {tuple(g["cubre"]): g["meses"] for g in c.garantias} == {("repuesto", "lubricante"): 12, ("mano_obra",): 6}
    # corregir desde la misma página
    at.switch_page("paginas/ajustes.py").run()
    campos = [t for t in at.text_input if t.label == "Proveedor"]
    campos[-1].set_value("TALLER DEMO CORREGIDO")
    next(b for b in at.button if b.label == "Guardar cambios").click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        assert s.exec(select(Contrato)).one().proveedor == "TALLER DEMO CORREGIDO"


def test_cargar_correctivo_con_acta_definitiva(vacia, tmp_path):
    import docx
    from tests.test_documentos_historicos import ACTA_CORRECTIVO, ACTA_DEFINITIVA, MEMO_CORRECTIVO
    with sesion(crear_motor(vacia), ADMIN) as s:
        sv.crear_vehiculo(s, "XXX-0000", km_inicial=10, fecha_adquisicion=date(2025, 1, 15))
    subir = []
    for nombre, texto in (("memo.docx", MEMO_CORRECTIVO), ("parcial.docx", ACTA_CORRECTIVO),
                          ("definitiva.docx", ACTA_DEFINITIVA)):
        doc = docx.Document()
        for linea in texto.splitlines():
            doc.add_paragraph(linea)
        ruta = tmp_path / nombre
        doc.save(ruta)
        subir.append((nombre, ruta.read_bytes(),
                      "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))
    at = _app()
    at.run()
    at.switch_page("paginas/mantenimientos.py").run()
    next(u for u in at.file_uploader if u.key == "acta_archivos").set_value(subir).run()
    _sin_errores(at)
    next(b for b in at.button if b.label == "Guardar mantenimiento").click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        m = sv.mantenimientos_de(s, s.exec(select(Vehiculo)).one().id)[0]
        assert (m.tipo.value, m.nombre, m.km_programado, m.total_c) == ("correctivo", "Mantenimiento correctivo",
                                                                        None, 13800)
        assert sorted(r.tipo for r in m.respaldos) == ["acta", "acta definitiva", "informe", "memorando"]
        assert next(r for r in m.respaldos if r.tipo == "acta").numero == "REG-PRUEBA-2026-0901"


def test_corregir_y_eliminar_conductor(vacia):
    from bitacora.dominio.modelos import Conductor
    with sesion(crear_motor(vacia), ADMIN) as s:
        sv.crear_vehiculo(s, "XXX-0000", km_inicial=10)
        sv.crear_conductor(s, "Conductr Mal Escrito")
    at = _app()
    at.run()
    at.switch_page("paginas/ajustes.py").run()
    next(t for t in at.text_input if t.label == "Nombre").set_value("Conductor Bien Escrito")
    next(b for b in at.button if b.label == "Guardar cambios" and "conductor" in str(b.form_id)).click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        assert s.exec(select(Conductor)).one().nombres == "Conductor Bien Escrito"
    next(b for b in at.button if b.label == "Eliminar Conductor Bien Escrito").click().run()
    _sin_errores(at)
    with sesion(crear_motor(vacia), ADMIN) as s:
        assert s.exec(select(Conductor)).all() == []


def test_al_acercarse_el_mantenimiento_uso_diario_avisa_tramitar_turno(con_datos):
    at = _app()
    at.run()
    at.switch_page("paginas/uso.py").run()
    assert not any("Tramite el turno" in w.value for w in at.warning)
    next(n for n in at.number_input if n.label == "Km del odómetro al terminar el día").set_value(49300)
    next(b for b in at.button if b.label == "Guardar día").click().run()
    _sin_errores(at)
    assert any("Cerca del mantenimiento de 50.000 km" in w.value and "Tramite el turno" in w.value
               for w in at.warning)


# --- Roles en la interfaz (F7) --------------------------------------------------------------------------------

def _app_como(identidad):
    at = _app()
    at.session_state["identidad"] = identidad
    return at


GENERAR = {"Generar bitácora", "Generar estado de garantías", "Generar hoja mensual"}


def test_supervisor_ve_todo_y_genera_reportes_sin_formularios_para_modificar(con_datos):
    for pagina in PAGINAS:
        at = _app_como(SUPERVISOR)
        at.run()
        at.switch_page(pagina).run()
        _sin_errores(at)
        botones = {b.label for b in at.button}
        assert botones == (GENERAR if pagina == "paginas/reportes.py" else set()), pagina
        assert not at.file_uploader and not at.text_input, pagina
    at = _app_como(SUPERVISOR)
    at.run()
    assert any("solo consulta" in x.value for x in at.info)
    assert any("Supervisor" in c.value for c in at.sidebar.caption)
    at.switch_page("paginas/ajustes.py").run()
    assert [t.label for t in at.tabs] == ["Contratos", "Conductores"]
    at.switch_page("paginas/reportes.py").run()
    for c in at.checkbox:
        c.uncheck()                                            # sin PDF: la prueba no depende de Word
    next(b for b in at.button if b.label == "Generar bitácora").click().run()
    _sin_errores(at)
    assert any("Generado en" in x.value for x in at.success)


def test_chofer_registra_el_dia_y_solo_ve_sus_paginas(con_datos):
    at = _app_como(CHOFER)
    at.run()
    _sin_errores(at)
    assert any("Chofer" in c.value for c in at.sidebar.caption)
    assert not any("solo consulta" in x.value for x in at.info)
    for pagina in ("mantenimientos", "garantias", "reportes", "vehiculo", "ajustes"):
        with pytest.raises(ValueError):                        # para el chofer esas páginas no existen
            at.switch_page(f"paginas/{pagina}.py")
    at.switch_page("paginas/ayuda.py").run()
    _sin_errores(at)
    at.switch_page("paginas/uso.py").run()
    next(n for n in at.number_input if n.label == "Km del odómetro al terminar el día").set_value(48180)
    next(b for b in at.button if b.label == "Guardar día").click().run()
    _sin_errores(at)
    with sesion(crear_motor(con_datos)) as s:
        ev = s.exec(select(Evento).where(Evento.entidad == "uso_diario").order_by(Evento.id.desc())).first()
        assert ev.usuario == CHOFER.correo
    next(r for r in at.radio if r.label == "¿Se usó el vehículo?").set_value("No")
    next(b for b in at.button if b.label == "Guardar día").click().run()
    _sin_errores(at)
    with sesion(crear_motor(con_datos)) as s:
        assert not s.exec(select(UsoDiario).order_by(UsoDiario.fecha.desc())).first().usado
    at.switch_page("paginas/gasolina.py").run()
    next(n for n in at.number_input if n.label == "Valor ($)").set_value(30.5)
    next(t for t in at.text_input if t.label == "Número de factura").input("001-001-000000077")
    next(b for b in at.button if b.label == "Registrar carga").click().run()
    _sin_errores(at)
    with sesion(crear_motor(con_datos)) as s:
        carga = s.exec(select(CargaCombustible).where(CargaCombustible.factura == "001-001-000000077")).one()
        assert carga.valor_c == 3050


def test_sin_vehiculo_solo_el_administrador_lo_registra(vacia):
    for quien, ve in ((CHOFER, False), (SUPERVISOR, False), (ADMIN, True)):
        at = _app_como(quien)
        at.run()
        _sin_errores(at)
        assert any(b.label == "Registrar vehículo" for b in at.button) is ve


def test_admin_agrega_usuario_desde_ajustes(con_datos):
    at = _app_como(ADMIN)
    at.run()
    at.switch_page("paginas/ajustes.py").run()
    assert "Usuarios" in [t.label for t in at.tabs]
    next(t for t in at.text_input if t.label == "Correo institucional").input("Nueva.Persona@ejemplo.test")
    next(sb for sb in at.selectbox if sb.label == "Rol" and sb.key is None).set_value(Rol.editor)
    next(b for b in at.button if b.label == "Agregar").click().run()
    _sin_errores(at)
    with sesion(crear_motor(con_datos)) as s:
        u = s.exec(select(Usuario)).one()
        assert (u.correo, u.rol) == ("nueva.persona@ejemplo.test", Rol.editor)


def test_sin_ingreso_la_computadora_local_es_administrador(con_datos, monkeypatch):
    monkeypatch.setenv("BITACORA_USUARIO_LOCAL", "Persona.Local@ejemplo.test")
    at = _app()
    at.run()
    at.switch_page("paginas/ajustes.py").run()
    _sin_errores(at)
    assert "Usuarios" in [t.label for t in at.tabs]
    next(t for t in at.text_input if t.label == "Nombre del conductor").input("Conductor Dos")
    next(b for b in at.button if b.label == "Agregar conductor").click().run()
    with sesion(crear_motor(con_datos)) as s:
        assert "Conductor Dos" in {c.nombres for c in s.exec(select(Conductor))}


# --- Ingreso con correo en el servidor (F8) -------------------------------------------------------------------

CLAVE_FICTICIA = "Clave-de-Prueba-1"


@pytest.fixture
def servidor(con_datos, monkeypatch):
    """App en modo servidor: ingreso con el directorio (simulado) y dos usuarios en la lista."""
    from bitacora import autenticacion, usuarios
    monkeypatch.setenv("BITACORA_INGRESO", "directorio")
    monkeypatch.setenv("BITACORA_LDAP_URL", "ldaps://directorio.ejemplo.test")
    monkeypatch.setenv("BITACORA_LDAP_DOMINIOS", "ejemplo.test")
    monkeypatch.setattr(autenticacion, "verificar_en_directorio",
                        lambda correo, clave, cfg=None: clave == CLAVE_FICTICIA)
    with sesion(crear_motor(con_datos), ADMIN) as s:
        usuarios.crear(s, ADMIN.correo, "Administración", Rol.admin)
        usuarios.crear(s, SUPERVISOR.correo, "Consulta", Rol.lector)
    return con_datos


def _ingresar(at, correo, clave):
    next(t for t in at.text_input if t.label == "Correo institucional").input(correo)
    next(t for t in at.text_input if t.label == "Contraseña").input(clave)
    next(b for b in at.button if b.label == "Ingresar").click().run()
    _sin_errores(at)


def test_servidor_pide_ingresar_antes_de_mostrar_datos(servidor):
    at = _app()
    at.run()
    _sin_errores(at)
    assert at.title[0].value == "Bitácora vehicular"
    assert not any("XXX-0000" in c.value for c in at.caption)                  # nada de los datos
    with pytest.raises(ValueError, match="ingreso.py"):        # las demás páginas ni existen antes de ingresar
        at.switch_page("paginas/ajustes.py")


def test_servidor_ingreso_y_salida(servidor):
    from bitacora.dominio.modelos import Acceso
    at = _app()
    at.run()
    _ingresar(at, SUPERVISOR.correo, "equivocada")
    assert any("incorrectos" in e.value for e in at.error)
    _ingresar(at, SUPERVISOR.correo, CLAVE_FICTICIA)
    assert at.title[0].value != "Bitácora vehicular"
    assert any("solo consulta" in x.value for x in at.info)
    assert all(t.value == "" for t in at.text_input if t.label == "Contraseña")   # el formulario ya no está
    next(b for b in at.button if b.label == "Salir").click().run()
    _sin_errores(at)
    assert any(t.label == "Correo institucional" for t in at.text_input)
    with sesion(crear_motor(servidor)) as s:
        assert [a.resultado for a in s.exec(select(Acceso).order_by(Acceso.id))] == ["rechazado", "ingreso", "salida"]


def test_servidor_sesion_vencida_vuelve_al_ingreso(servidor):
    from datetime import datetime
    at = _app()
    at.session_state["identidad"] = ADMIN
    at.session_state["ultima_actividad"] = datetime.now() - timedelta(minutes=45)
    at.run()
    _sin_errores(at)
    assert any(t.label == "Correo institucional" for t in at.text_input)
    assert any("30 minutos" in x.value for x in at.info)


def test_servidor_mal_configurado_no_deja_entrar(servidor, monkeypatch):
    monkeypatch.setenv("BITACORA_LDAP_URL", "ldap://directorio.ejemplo.test")     # sin cifrar
    at = _app()
    at.session_state["identidad"] = ADMIN
    at.run()
    assert any("no está configurado" in e.value for e in at.error)
    assert not any(t.label == "Nombre del conductor" for t in at.text_input)


def test_imagen_del_servidor_exige_ingreso(con_datos, monkeypatch):
    """En la imagen Docker (BITACORA_SERVIDOR=1) la app no funciona sin el ingreso con correo."""
    monkeypatch.setenv("BITACORA_SERVIDOR", "1")
    monkeypatch.delenv("BITACORA_INGRESO", raising=False)
    at = _app()
    at.run()
    assert any("ingreso con correo no está activado" in e.value for e in at.error)
    assert not any(t.label == "Nombre del conductor" for t in at.text_input)


# --- Archivos subidos (F10) ------------------------------------------------------------------------------------

def test_solo_consulta_no_puede_subir_archivos(con_datos):
    at = _app_como(SUPERVISOR)
    at.run()
    at.switch_page("paginas/mantenimientos.py").run()
    _sin_errores(at)
    assert not [u for u in at.file_uploader if u.key in ("acta_archivos", "json_gestor")]
    at.switch_page("paginas/ajustes.py").run()
    _sin_errores(at)
    assert not [u for u in at.file_uploader if u.key == "oc_archivo"]


def test_archivo_disfrazado_no_se_guarda(con_datos):
    from app import comun
    at = _app()
    at.run()
    at.switch_page("paginas/mantenimientos.py").run()
    next(u for u in at.file_uploader if u.key == "acta_archivos").set_value(
        [("acta.pdf", b"MZ\x90\x00 esto es un programa", "application/pdf")]).run()
    assert any("no es un PDF" in x.value for x in at.error)
    carpeta = comun.carpeta_archivos() / "actas"
    assert not carpeta.exists() or not list(carpeta.iterdir())


def test_firma_del_autor_en_la_barra_lateral_y_en_ayuda(vacia):
    import bitacora
    at = _app()
    at.run()
    assert any(f"Desarrollada por {bitacora.__autor__}" in c.value for c in at.sidebar.caption)
    at.switch_page("paginas/ayuda.py").run()
    _sin_errores(at)
    assert any(bitacora.__autor__ in c.value for c in at.caption)
