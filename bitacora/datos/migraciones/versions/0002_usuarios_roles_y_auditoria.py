"""Usuarios, roles y auditoría (F7).

- Tabla `usuario`: quién puede entrar y con qué rol (admin / editor / lector).
- Tabla `acceso`: registro de entradas y salidas.
- `evento.usuario` y `evento.ip`: quién hizo cada cambio y desde dónde. Los eventos anteriores quedan en blanco.

Revisión: 0002
Anterior: 0001
"""
import sqlalchemy as sa
import sqlmodel  # noqa: F401  (tipos de SQLModel en las columnas)
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

MOMENTO = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mariadb").with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    op.create_table(
        "usuario",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("correo", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("nombre", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("rol", sa.Enum("admin", "editor", "lector", name="rol"), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("creado", MOMENTO, nullable=False),
        sa.Column("ultimo_acceso", MOMENTO, nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_usuario_correo", "usuario", ["correo"], unique=True)

    op.create_table(
        "acceso",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("momento", MOMENTO, nullable=False),
        sa.Column("correo", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("resultado", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("ip", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("detalle", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_acceso_momento", "acceso", ["momento"], unique=False)

    with op.batch_alter_table("evento") as batch_op:
        batch_op.add_column(sa.Column("usuario", sqlmodel.sql.sqltypes.AutoString(), nullable=False,
                                      server_default=""))
        batch_op.add_column(sa.Column("ip", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("evento") as batch_op:
        batch_op.drop_column("ip")
        batch_op.drop_column("usuario")
    op.drop_index("ix_acceso_momento", table_name="acceso")
    op.drop_table("acceso")
    op.drop_index("ix_usuario_correo", table_name="usuario")
    op.drop_table("usuario")
