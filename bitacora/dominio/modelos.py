"""Modelo de datos de la bitácora (ver docs/F0-diseno.md, sección 4).

Convenciones: dinero en centavos enteros (`_c`), kilómetros enteros, fechas `date`. Nada se borra:
los registros se anulan con motivo y cada cambio deja un `Evento`.
"""
# Sin `from __future__ import annotations`: SQLModel necesita las anotaciones reales para las relaciones.
from datetime import date, datetime
from enum import Enum
from typing import Optional

from sqlalchemy import Column, DateTime, JSON, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME
from sqlmodel import Field, Relationship, SQLModel


# Texto libre sin límite (en MariaDB, VARCHAR sería de 255 caracteres y cortaría con error).
TEXTO = Text
# Fecha y hora con microsegundos también en MariaDB (por defecto guarda solo segundos).
MOMENTO = DateTime().with_variant(DATETIME(fsp=6), "mysql", "mariadb")


class Categoria(str, Enum):
    """Qué tipo de trabajo o insumo es un ítem; las garantías cubren categorías."""
    mano_obra = "mano_obra"
    repuesto = "repuesto"
    lubricante = "lubricante"
    otro = "otro"


class TipoMantenimiento(str, Enum):
    preventivo = "preventivo"
    correctivo = "correctivo"
    siniestro = "siniestro"
    otro = "otro"


class Origen(str, Enum):
    manual = "manual"        # digitado en la app
    acta = "acta"            # carga histórica desde un acta firmada
    gestor = "gestor"        # importado del Gestor de Pagos (JSON)


class TipoDocumento(str, Enum):
    matricula = "matricula"
    soat = "soat"
    revision_tecnica = "revision_tecnica"
    poliza = "poliza"
    otro = "otro"


class Vehiculo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    placa: str = Field(index=True, unique=True)
    marca: str = ""
    modelo: str = ""
    anio: Optional[int] = None
    chasis: str = ""
    motor: str = ""
    fecha_adquisicion: Optional[date] = None
    km_inicial: int = 0
    # Plan de mantenimiento preventivo
    intervalo_km: int = 5000
    aviso_km: int = 1000                 # "próximo" cuando faltan estos km o menos
    tolerancia_atraso_km: int = 1000     # atraso admitido antes de alertar por garantía de fábrica
    estado: str = "activo"

    documentos: list["DocumentoVehiculo"] = Relationship(back_populates="vehiculo")
    mantenimientos: list["Mantenimiento"] = Relationship(back_populates="vehiculo")
    usos: list["UsoDiario"] = Relationship(back_populates="vehiculo")
    garantias_fabrica: list["GarantiaFabrica"] = Relationship(back_populates="vehiculo")


class DocumentoVehiculo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vehiculo_id: int = Field(foreign_key="vehiculo.id")
    tipo: TipoDocumento
    numero: str = ""
    emision: Optional[date] = None
    vencimiento: Optional[date] = None
    archivo: str = Field(default="", sa_type=TEXTO)
    vehiculo: Vehiculo = Relationship(back_populates="documentos")


class GarantiaFabrica(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vehiculo_id: int = Field(foreign_key="vehiculo.id")
    descripcion: str = Field(default="Garantía de fábrica", sa_type=TEXTO)
    desde: date
    meses: Optional[int] = None          # cobertura por tiempo
    km_hasta: Optional[int] = None       # cobertura por kilometraje (odómetro)
    requiere_taller_autorizado: bool = True
    condiciones: str = Field(default="", sa_type=TEXTO)
    vehiculo: Vehiculo = Relationship(back_populates="garantias_fabrica")


class Conductor(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    nombres: str
    activo: bool = True


class UsoDiario(SQLModel, table=True):
    """Una fila por vehículo y día: km de inicio y de fin, o «no se usó»."""
    __table_args__ = (UniqueConstraint("vehiculo_id", "fecha"),)
    id: Optional[int] = Field(default=None, primary_key=True)
    vehiculo_id: int = Field(foreign_key="vehiculo.id")
    fecha: date
    usado: bool = True
    km_inicio: Optional[int] = None
    km_fin: Optional[int] = None
    conductor_id: Optional[int] = Field(default=None, foreign_key="conductor.id")
    observacion: str = Field(default="", sa_type=TEXTO)
    vehiculo: Vehiculo = Relationship(back_populates="usos")


class CargaCombustible(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vehiculo_id: int = Field(foreign_key="vehiculo.id")
    fecha: date
    km: Optional[int] = None
    galones: str = "0"                   # texto decimal exacto, como en el gestor
    valor_c: int = 0
    gasolinera: str = Field(default="", sa_type=TEXTO)
    factura: str = ""
    reposicion_caja_chica: str = ""
    conductor_id: Optional[int] = Field(default=None, foreign_key="conductor.id")
    anulado: bool = False


class Contrato(SQLModel, table=True):
    """Contrato u orden de compra de mantenimiento. Las garantías técnicas son datos del contrato:
    `garantias` = [{"cubre": ["repuesto", "lubricante"], "meses": 12, "tipo": "Técnica"}, ...],
    contadas desde la fecha del acta (según los TDR del contrato)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    codigo: str = Field(index=True, unique=True)
    proveedor: str = Field(default="", sa_type=TEXTO)
    km_desde: Optional[int] = None
    km_hasta: Optional[int] = None
    fecha_fin: Optional[date] = None
    garantias: list = Field(default_factory=list, sa_column=Column(JSON))


class Mantenimiento(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vehiculo_id: int = Field(foreign_key="vehiculo.id")
    contrato_id: Optional[int] = Field(default=None, foreign_key="contrato.id")
    tipo: TipoMantenimiento = TipoMantenimiento.preventivo
    nombre: str = Field(default="", sa_type=TEXTO)   # "Mantenimiento 55.000 km"
    km_programado: Optional[int] = None  # hito del plan (solo preventivos)
    km_ingreso: Optional[int] = None     # odómetro al entrar al taller
    fecha_ejecucion: date
    fecha_acta: Optional[date] = None    # recepción documentada: desde aquí corren las garantías
    taller: str = Field(default="", sa_type=TEXTO)
    taller_autorizado: bool = True
    orden_trabajo: str = ""
    total_c: int = 0                     # con IVA
    estado_pago: str = ""                # "", "aprobado", "pagado"
    origen: Origen = Origen.manual
    clave_origen: Optional[str] = Field(default=None, index=True, unique=True)  # p. ej. "gestor:12"
    observacion: str = Field(default="", sa_type=TEXTO)
    anulado: bool = False
    motivo_anulacion: str = Field(default="", sa_type=TEXTO)

    vehiculo: Vehiculo = Relationship(back_populates="mantenimientos")
    items: list["ItemMantenimiento"] = Relationship(back_populates="mantenimiento")
    garantias: list["Garantia"] = Relationship(back_populates="mantenimiento")
    respaldos: list["Respaldo"] = Relationship(back_populates="mantenimiento")


class ItemMantenimiento(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    mantenimiento_id: int = Field(foreign_key="mantenimiento.id")
    descripcion: str = Field(sa_type=TEXTO)
    categoria: Categoria = Categoria.otro
    correctivo: bool = False             # trabajo correctivo dentro de cualquier mantenimiento
    partida: str = ""                    # partida presupuestaria (530405, 530813, 530803)
    cantidad: str = "1"
    precio_unitario_c: Optional[int] = None   # sin IVA, como en la factura
    valor_c: int = 0                     # sin IVA (subtotal de la línea)
    factura: str = ""                    # número de la factura que respalda la línea
    mantenimiento: Mantenimiento = Relationship(back_populates="items")


class Garantia(SQLModel, table=True):
    """Garantía técnica de un mantenimiento. `desde` es la fecha «DESDE» que escribe el acta (o, si se
    calcula, la del acta); sin fecha queda pendiente. `hasta_fijo` guarda el «HASTA» del acta tal cual."""
    id: Optional[int] = Field(default=None, primary_key=True)
    mantenimiento_id: int = Field(foreign_key="mantenimiento.id")
    cubre: list = Field(default_factory=list, sa_column=Column(JSON))   # categorías
    tipo: str = "Técnica"
    meses: int
    desde: Optional[date] = None
    hasta_fijo: Optional[date] = None
    mantenimiento: Mantenimiento = Relationship(back_populates="garantias")


class Respaldo(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    mantenimiento_id: int = Field(foreign_key="mantenimiento.id")
    tipo: str                            # informe / acta / factura / memorando / cur
    numero: str = ""
    fecha: Optional[date] = None
    valor_c: Optional[int] = None
    archivo: str = Field(default="", sa_type=TEXTO)
    mantenimiento: Mantenimiento = Relationship(back_populates="respaldos")


class Evento(SQLModel, table=True):
    """Bitácora de cambios: importaciones, correcciones y anulaciones. Solo se agregan filas: nunca se cambian
    ni se borran (lo impide bitacora/seguridad.py)."""
    id: Optional[int] = Field(default=None, primary_key=True)
    momento: datetime = Field(default_factory=lambda: datetime.now().astimezone(), sa_type=MOMENTO)
    entidad: str
    entidad_id: Optional[int] = None
    accion: str                          # crear / corregir / anular / importar / reimportar
    detalle: dict = Field(default_factory=dict, sa_column=Column(JSON))
    usuario: str = ""                    # correo de quien hizo el cambio («sistema» para la consola)
    ip: str = ""                         # computadora desde donde se hizo, si se conoce


class Rol(str, Enum):
    """Qué puede hacer cada usuario (ver bitacora/seguridad.py)."""
    admin = "admin"          # Administrador: todo
    editor = "editor"        # Chofer: solo registrar el uso diario y la gasolina
    lector = "lector"        # Supervisor: solo consultar y generar reportes


class Usuario(SQLModel, table=True):
    """Quién puede entrar a la app en el servidor. Se entra con el correo institucional (F8); aquí se decide el
    rol. No se borra: se desactiva."""
    id: Optional[int] = Field(default=None, primary_key=True)
    correo: str = Field(index=True, unique=True)          # en minúsculas
    nombre: str = ""
    rol: Rol = Rol.lector
    activo: bool = True
    creado: datetime = Field(default_factory=lambda: datetime.now().astimezone(), sa_type=MOMENTO)
    ultimo_acceso: Optional[datetime] = Field(default=None, sa_type=MOMENTO)


class Acceso(SQLModel, table=True):
    """Registro de entradas y salidas (correctas o no). Solo se agregan filas; se conservan un año."""
    id: Optional[int] = Field(default=None, primary_key=True)
    momento: datetime = Field(default_factory=lambda: datetime.now().astimezone(), sa_type=MOMENTO, index=True)
    correo: str = ""
    resultado: str                       # ingreso / rechazado / bloqueado / salida / sin_permiso
    ip: str = ""
    detalle: str = Field(default="", sa_type=TEXTO)


class Ajuste(SQLModel, table=True):
    """Valores de configuración (p. ej. «firmas»: quién elabora y quién revisa los reportes)."""
    clave: str = Field(primary_key=True)
    valor: dict = Field(default_factory=dict, sa_column=Column(JSON))
