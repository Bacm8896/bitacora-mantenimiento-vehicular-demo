"""Entorno de Alembic. La app pasa su propia conexión (bitacora.datos.db.preparar_esquema); desde la consola,
`alembic` usa BITACORA_DB_URL / BITACORA_DB como la app (ver alembic.ini en la raíz)."""
from alembic import context
from sqlmodel import SQLModel

from bitacora.dominio import modelos  # noqa: F401  (registra las tablas)

objetivo = SQLModel.metadata


def _configurar(conexion):
    context.configure(
        connection=conexion,
        target_metadata=objetivo,
        render_as_batch=conexion.dialect.name == "sqlite",   # SQLite no sabe cambiar columnas con ALTER
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


conexion = context.config.attributes.get("connection")
if conexion is not None:
    _configurar(conexion)
else:
    from bitacora.datos.db import crear_motor
    motor = crear_motor(preparar=False)
    with motor.begin() as cx:
        _configurar(cx)
    motor.dispose()
