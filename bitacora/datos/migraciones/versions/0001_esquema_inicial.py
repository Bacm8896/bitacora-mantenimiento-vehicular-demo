"""Esquema de la versión 1.0.0 (13 tablas).

Crea las tablas en una base vacía (SQLite o MariaDB). En una base SQLite de la versión 1.0.0, hecha antes de
usar migraciones, solo crea las tablas e índices que falten y agrega las columnas que falten, sin tocar los
datos: así una base de cualquier punto de la 1.0.0 queda igual a esta revisión.

Revisión: 0001
Anterior: ninguna
"""
import sqlalchemy as sa
import sqlmodel  # noqa: F401  (tipos de SQLModel en las columnas)
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


# Valores por defecto del modelo en la 1.0.0 distintos de "", 0 y False.
_DEFECTOS = {
    "conductor.activo": True, "vehiculo.intervalo_km": 5000, "vehiculo.aviso_km": 1000,
    "vehiculo.tolerancia_atraso_km": 1000, "vehiculo.estado": "activo", "cargacombustible.galones": "0",
    "garantiafabrica.descripcion": "Garantía de fábrica", "garantiafabrica.requiere_taller_autorizado": True,
    "mantenimiento.tipo": "preventivo", "mantenimiento.taller_autorizado": True, "mantenimiento.origen": "manual",
    "usodiario.usado": True, "garantia.tipo": "Técnica", "itemmantenimiento.categoria": "otro",
    "itemmantenimiento.cantidad": "1",
}


def _inspector():
    return sa.inspect(op.get_bind())


def _crear_o_completar(nombre, *elementos):
    insp = _inspector()
    if not insp.has_table(nombre):
        op.create_table(nombre, *elementos)
        return
    existentes = {c["name"] for c in insp.get_columns(nombre)}
    for col in elementos:
        if not isinstance(col, sa.Column) or col.name in existentes:
            continue
        # Columna que una base antigua no tenía: las filas existentes reciben el valor por defecto del modelo
        # de la 1.0.0 (como hacía la app antes de las migraciones).
        defecto = None
        valor = _DEFECTOS.get(f"{nombre}.{col.name}")
        if valor is not None:
            defecto = str(int(valor)) if isinstance(valor, bool) else str(valor)
        elif not col.nullable:
            defecto = "0" if isinstance(col.type, (sa.Boolean, sa.Integer)) else ""
        op.add_column(nombre, sa.Column(col.name, col.type, nullable=col.nullable, server_default=defecto))


def _indice(tabla, nombre, columnas, unique=False):
    if nombre not in {i["name"] for i in _inspector().get_indexes(tabla)}:
        op.create_index(nombre, tabla, columnas, unique=unique)


def upgrade() -> None:
    _crear_o_completar('ajuste',
    sa.Column('clave', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('valor', sa.JSON(), nullable=True),
    sa.PrimaryKeyConstraint('clave')
    )
    _crear_o_completar('conductor',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nombres', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('contrato',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('codigo', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('proveedor', sa.Text(), nullable=False),
    sa.Column('km_desde', sa.Integer(), nullable=True),
    sa.Column('km_hasta', sa.Integer(), nullable=True),
    sa.Column('fecha_fin', sa.Date(), nullable=True),
    sa.Column('garantias', sa.JSON(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    _indice('contrato', 'ix_contrato_codigo', ['codigo'], unique=True)
    _crear_o_completar('evento',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('momento', sa.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mariadb').with_variant(mysql.DATETIME(fsp=6), 'mysql'), nullable=False),
    sa.Column('entidad', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('entidad_id', sa.Integer(), nullable=True),
    sa.Column('accion', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('detalle', sa.JSON(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('vehiculo',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('placa', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('marca', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('modelo', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('anio', sa.Integer(), nullable=True),
    sa.Column('chasis', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('motor', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('fecha_adquisicion', sa.Date(), nullable=True),
    sa.Column('km_inicial', sa.Integer(), nullable=False),
    sa.Column('intervalo_km', sa.Integer(), nullable=False),
    sa.Column('aviso_km', sa.Integer(), nullable=False),
    sa.Column('tolerancia_atraso_km', sa.Integer(), nullable=False),
    sa.Column('estado', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    _indice('vehiculo', 'ix_vehiculo_placa', ['placa'], unique=True)
    _crear_o_completar('cargacombustible',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vehiculo_id', sa.Integer(), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('km', sa.Integer(), nullable=True),
    sa.Column('galones', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('valor_c', sa.Integer(), nullable=False),
    sa.Column('gasolinera', sa.Text(), nullable=False),
    sa.Column('factura', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('reposicion_caja_chica', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('conductor_id', sa.Integer(), nullable=True),
    sa.Column('anulado', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['conductor_id'], ['conductor.id'], ),
    sa.ForeignKeyConstraint(['vehiculo_id'], ['vehiculo.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('documentovehiculo',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vehiculo_id', sa.Integer(), nullable=False),
    sa.Column('tipo', sa.Enum('matricula', 'soat', 'revision_tecnica', 'poliza', 'otro', name='tipodocumento'), nullable=False),
    sa.Column('numero', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('emision', sa.Date(), nullable=True),
    sa.Column('vencimiento', sa.Date(), nullable=True),
    sa.Column('archivo', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['vehiculo_id'], ['vehiculo.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('garantiafabrica',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vehiculo_id', sa.Integer(), nullable=False),
    sa.Column('descripcion', sa.Text(), nullable=False),
    sa.Column('desde', sa.Date(), nullable=False),
    sa.Column('meses', sa.Integer(), nullable=True),
    sa.Column('km_hasta', sa.Integer(), nullable=True),
    sa.Column('requiere_taller_autorizado', sa.Boolean(), nullable=False),
    sa.Column('condiciones', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['vehiculo_id'], ['vehiculo.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('mantenimiento',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vehiculo_id', sa.Integer(), nullable=False),
    sa.Column('contrato_id', sa.Integer(), nullable=True),
    sa.Column('tipo', sa.Enum('preventivo', 'correctivo', 'siniestro', 'otro', name='tipomantenimiento'), nullable=False),
    sa.Column('nombre', sa.Text(), nullable=False),
    sa.Column('km_programado', sa.Integer(), nullable=True),
    sa.Column('km_ingreso', sa.Integer(), nullable=True),
    sa.Column('fecha_ejecucion', sa.Date(), nullable=False),
    sa.Column('fecha_acta', sa.Date(), nullable=True),
    sa.Column('taller', sa.Text(), nullable=False),
    sa.Column('taller_autorizado', sa.Boolean(), nullable=False),
    sa.Column('orden_trabajo', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('total_c', sa.Integer(), nullable=False),
    sa.Column('estado_pago', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('origen', sa.Enum('manual', 'acta', 'gestor', name='origen'), nullable=False),
    sa.Column('clave_origen', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('observacion', sa.Text(), nullable=False),
    sa.Column('anulado', sa.Boolean(), nullable=False),
    sa.Column('motivo_anulacion', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['contrato_id'], ['contrato.id'], ),
    sa.ForeignKeyConstraint(['vehiculo_id'], ['vehiculo.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    _indice('mantenimiento', 'ix_mantenimiento_clave_origen', ['clave_origen'], unique=True)
    _crear_o_completar('usodiario',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vehiculo_id', sa.Integer(), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('usado', sa.Boolean(), nullable=False),
    sa.Column('km_inicio', sa.Integer(), nullable=True),
    sa.Column('km_fin', sa.Integer(), nullable=True),
    sa.Column('conductor_id', sa.Integer(), nullable=True),
    sa.Column('observacion', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['conductor_id'], ['conductor.id'], ),
    sa.ForeignKeyConstraint(['vehiculo_id'], ['vehiculo.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('vehiculo_id', 'fecha')
    )
    _crear_o_completar('garantia',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('mantenimiento_id', sa.Integer(), nullable=False),
    sa.Column('cubre', sa.JSON(), nullable=True),
    sa.Column('tipo', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('meses', sa.Integer(), nullable=False),
    sa.Column('desde', sa.Date(), nullable=True),
    sa.Column('hasta_fijo', sa.Date(), nullable=True),
    sa.ForeignKeyConstraint(['mantenimiento_id'], ['mantenimiento.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('itemmantenimiento',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('mantenimiento_id', sa.Integer(), nullable=False),
    sa.Column('descripcion', sa.Text(), nullable=False),
    sa.Column('categoria', sa.Enum('mano_obra', 'repuesto', 'lubricante', 'otro', name='categoria'), nullable=False),
    sa.Column('correctivo', sa.Boolean(), nullable=False),
    sa.Column('partida', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('cantidad', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('precio_unitario_c', sa.Integer(), nullable=True),
    sa.Column('valor_c', sa.Integer(), nullable=False),
    sa.Column('factura', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.ForeignKeyConstraint(['mantenimiento_id'], ['mantenimiento.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    _crear_o_completar('respaldo',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('mantenimiento_id', sa.Integer(), nullable=False),
    sa.Column('tipo', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('numero', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=True),
    sa.Column('valor_c', sa.Integer(), nullable=True),
    sa.Column('archivo', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['mantenimiento_id'], ['mantenimiento.id'], ),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    for tabla in ("respaldo", "itemmantenimiento", "garantia", "usodiario", "mantenimiento", "garantiafabrica",
                  "documentovehiculo", "cargacombustible", "vehiculo", "evento", "contrato", "conductor", "ajuste"):
        op.drop_table(tabla)
