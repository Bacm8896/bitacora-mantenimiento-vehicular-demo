# Bitácora de Mantenimiento Vehicular

Aplicación para llevar la bitácora de los vehículos de una institución: mantenimientos con sus respaldos y garantías, uso diario (km de inicio y de fin) y gasolina pagada por caja chica. Funciona sin conexión en una computadora (SQLite) o en un servidor Linux de la intranet con Docker, MariaDB e ingreso con Active Directory. Se enlaza con un Gestor de Pagos propio mediante un archivo JSON (ver `docs/F0-diseno.md`).

> Versión de demostración: la institución, el membrete, los códigos de documentos y todos los datos son genéricos y ficticios. La sigla con la que se numeran actas e informes se configura con `BITACORA_CODIGO_UNIDAD` (por defecto `IEJ-ADM-VEH`).

Desarrollada por **Byron Andrés Carvajal Mosquera**.

## Qué hace

- **Garantías:** calcula vigencias por contrato y avisa de un *posible reclamo* cuando un correctivo cae dentro de una garantía vigente; controla la garantía de fábrica por fecha y km.
- **Plan de mantenimiento:** preventivo cada 5.000 km, avisos de próximo y vencido, validación de que el kilometraje no retroceda.
- **Carga histórica:** lee actas de entrega recepción, informes, memorandos (PDF o Word) y facturas electrónicas del SRI (XML o PDF) y propone el registro para revisarlo; no extrae nombres de personas.
- **Reportes:** bitácora de mantenimientos, estado de garantías y hoja mensual de uso en Word/PDF y Excel.
- **Seguridad:** usuarios y roles, permisos comprobados en la base, registro de cambios y de accesos, respaldos cifrados (AES-256-GCM), archivos subidos revisados por su contenido.

**Tecnologías:** Python 3.11, Streamlit, SQLModel/SQLAlchemy, Alembic, MariaDB, ldap3, python-docx, pdfplumber, openpyxl, Docker, nginx, pytest + Hypothesis, GitHub Actions (SQLite, MariaDB y pip-audit).

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| F0 | Diseño (`docs/F0-diseno.md`) | Hecha |
| F1 | Núcleo: modelo, plan de 5.000 km, garantías y posibles reclamos, validación de km, alertas | Hecha |
| F2 | Ingreso de datos: JSON del gestor, lectura de actas (PDF/Word), uso diario en bloque, gasolina | Hecha |
| F3 | Interfaz Streamlit (puerto 8641) | Hecha |
| F4 | Reportes: bitácora de mantenimientos, estado de garantías, hoja mensual de uso (Word/PDF) y Excel | Hecha |
| F5 | Entrega: `iniciar.bat`, respaldo cifrado y copia diaria, modo demostración, manual (v1.0.0) | En revisión |
| F6 | Base configurable: SQLite o MariaDB (`BITACORA_DB_URL`), migraciones con Alembic, traspaso de datos (`docs/base-de-datos.md`) | En revisión |
| F7 | Usuarios y roles (administrador, chofer, supervisor), permisos comprobados en la base, bitácora de cambios con usuario e IP, registro de accesos (`docs/usuarios-y-permisos.md`) | En revisión |
| F8 | Ingreso con el correo y la contraseña de la institución (Active Directory por LDAPS), bloqueo por intentos, sesión de 30 minutos (`docs/usuarios-y-permisos.md`) | En revisión |
| F9 | Servidor Linux con Docker: instalador, HTTPS en el puerto 8641, PDF con LibreOffice, copias diarias cifradas (`docs/instalacion-linux.md`) | En revisión |
| F10 | Revisiones de seguridad: archivos subidos revisados por su contenido (no solo por la extensión), solo consulta no sube archivos, pruebas automáticas en GitHub con SQLite y MariaDB, revisión de fallas conocidas en dependencias (`docs/usuarios-y-permisos.md`) | En revisión |

## Uso

Doble clic en `iniciar.bat`: instala lo necesario la primera vez (Python 3.11+), crea los accesos directos y abre http://localhost:8641. `iniciar.bat demo` abre una base aparte con datos ficticios en el puerto 8642. Manual: `docs/manual.md` (también en la página Ayuda). Para una computadora sin internet: `herramientas\preparar_paquetes.bat`. Servidor Linux de la intranet: `docs/instalacion-linux.md`.

## Desarrollo

```
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m bitacora estado            # resumen del vehículo (base en datos/bitacora.db)
.venv\Scripts\python -m bitacora traspasar --origen datos\bitacora.db --destino URL   # pasar los datos a MariaDB
.venv\Scripts\python -m streamlit run app\inicio.py   # interfaz en http://localhost:8641
```

La base de datos (`datos/`), los reportes generados (`salidas/`), los documentos reales (`referencias/`) y las contraseñas (`.env`) no van al repositorio.

Base de datos: SQLite por defecto; MariaDB con `BITACORA_DB_URL`. Variables, migraciones, traspaso y pruebas contra MariaDB en `docs/base-de-datos.md`.

`plantillas/base.docx` (membrete genérico de ejemplo) se puede reemplazar por el de cualquier institución con `herramientas/crear_base.py`, a partir de una plantilla de Word propia. El PDF se genera con Microsoft Word del equipo.
