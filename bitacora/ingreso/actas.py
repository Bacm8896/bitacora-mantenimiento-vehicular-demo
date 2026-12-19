"""Carga histórica: lee los documentos de un mantenimiento (acta de entrega recepción, informe de
satisfacción, memorando de pago y facturas; PDF con texto, Word o XML del SRI) y propone el mantenimiento
para que el usuario lo revise y complete antes de guardar (F0 §3.2). `combinar` junta lo leído de varios
documentos del mismo mantenimiento: acta > informe > memorando para los datos del acta; las facturas aportan
el km de ingreso, la fecha de ingreso al taller y, si no hay otro documento, el detalle y los valores.

Se lee lo que el acta trae en el formato de acta de entrega recepción de compras públicas: número, orden de compra, placa, fecha del acta, km
del mantenimiento, fecha real de ejecución, liquidación por partida, total y tabla de garantías con sus
fechas «DESDE» y «HASTA». Nombres de personas no se extraen. Lo que no se encuentra se informa en
`faltantes`; nada se inventa.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from bitacora import servicios as sv
from bitacora.dominio.modelos import Categoria, Origen, TipoMantenimiento
from bitacora.reglas.comun import ffecha, sumar_meses

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
NOMBRES_CATEGORIA = {Categoria.repuesto: "repuestos", Categoria.lubricante: "lubricantes",
                     Categoria.mano_obra: "mano de obra", Categoria.otro: "otros"}
_FECHA = r"(\d{1,2})/(\d{1,2})/(\d{4})"
_MONTO = r"\$\s*([\d.]+,\d{2})"
# Sigla de la institución y de la unidad que numera actas e informes (p. ej. «REG-IEJ-ADM-VEH-2026-0901»).
CODIGO_UNIDAD = os.environ.get("BITACORA_CODIGO_UNIDAD", "IEJ-ADM-VEH").upper()
NOMBRES_PARTIDA = {"530803": "Lubricantes", "530813": "Repuestos y accesorios",
                   "530405": "Servicio para mantenimiento y reparación"}


# --- Texto del archivo --------------------------------------------------------------------------

def texto_de(ruta: str | Path) -> str:
    """Texto plano del acta. Word: párrafos y filas de tabla («celda | celda»). PDF: texto por página
    (un PDF escaneado sin texto devuelve "")."""
    ruta = Path(ruta)
    ext = ruta.suffix.lower()
    if ext == ".docx":
        return _texto_docx(ruta)
    if ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(ruta) as pdf:
            return "\n".join(p.extract_text() or "" for p in pdf.pages)
    raise ValueError(f"Formato no admitido: {ext} (use PDF o Word .docx)")


def _texto_docx(ruta: Path) -> str:
    import docx
    from docx.oxml.ns import qn
    lineas = []
    for el in docx.Document(str(ruta)).element.body.iterchildren():
        if el.tag == qn("w:p"):
            lineas.append("".join(t.text or "" for t in el.iter(qn("w:t"))))
        elif el.tag == qn("w:tbl"):
            for fila in el.iter(qn("w:tr")):
                celdas = ["".join(t.text or "" for t in c.iter(qn("w:t"))).strip() for c in fila.iter(qn("w:tc"))]
                lineas.append(" | ".join(celdas))
    return "\n".join(lineas)


# --- Lectura ------------------------------------------------------------------------------------

def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _centavos(monto: str) -> int:
    return int(monto.replace(".", "").replace(",", ""))


def _fecha(d: str, m: str, a: str) -> date | None:
    try:
        return date(int(a), int(m), int(d))
    except ValueError:
        return None


def _seccion(lineas: list[str], inicio: str, fin: str) -> list[str]:
    """Líneas entre el primer encabezado que empieza con `inicio` y el siguiente que empieza con `fin`."""
    dentro, out = False, []
    for ln in lineas:
        clave = re.sub(r"^\d+[.)]\s*", "", _sin_tildes(ln).strip().upper())   # «6. LIQUIDACION…»
        if not dentro and clave.startswith(inicio):
            dentro = True
            continue
        if dentro and clave.startswith(fin):
            break
        if dentro:
            out.append(ln)
    return out


def _lineas_con_monto(lineas: list[str]) -> list[str]:
    """Une los fragmentos de una fila partida hasta la línea que trae el monto («… de los 45.000» + «$ 15,18»).
    Los restos sueltos tras el monto («km») se descartan."""
    out, pendiente = [], ""
    for ln in lineas:
        if re.search(_MONTO, ln):
            out.append(f"{pendiente} {ln}".strip())
            pendiente = ""
        elif re.fullmatch(r"\s*km\s*", ln, re.IGNORECASE):
            continue
        elif "|" in ln:                      # fila de tabla de Word sin monto: encabezado
            pendiente = ""
        else:
            pendiente = f"{pendiente} {ln}".strip()
    return out


def _filas_garantia(lineas: list[str]) -> list[tuple[str, str, date, date]]:
    """(texto alrededor, texto en la misma línea antes de las fechas, desde, hasta) por cada fila con dos
    fechas. En PDF la celda «ITEM» puede quedar repartida antes y después de la línea de las fechas."""
    con_fechas = [i for i, ln in enumerate(lineas) if len(re.findall(_FECHA, ln)) >= 2]
    filas, consumido = [], 0
    for n, i in enumerate(con_fechas):
        fin = con_fechas[n + 1] if n + 1 < len(con_fechas) else len(lineas)
        antes = " ".join(lineas[consumido:i])
        despues = " ".join(lineas[i + 1:fin])
        consumido = fin
        ln = lineas[i]
        fechas = [f for f in (_fecha(*x) for x in re.findall(_FECHA, ln)) if f]
        if len(fechas) < 2:
            continue
        inline = ln[:re.search(_FECHA, ln).start()]
        filas.append((f"{antes} {inline} {despues}", inline, fechas[0], fechas[1]))
    return filas


def _categorias_garantia(texto: str) -> list[Categoria]:
    t = _sin_tildes(texto).lower()
    return [cat for palabra, cat in (("repuesto", Categoria.repuesto), ("lubricante", Categoria.lubricante),
                                     ("mano de obra", Categoria.mano_obra)) if palabra in t]


def _meses_entre(a: date, b: date) -> int:
    m = (b.year - a.year) * 12 + b.month - a.month
    return m if b.day >= a.day or sumar_meses(a, m) == b else m - 1


def categoria_de(texto: str) -> Categoria:
    t = _sin_tildes(texto).lower()
    if "lubricante" in t:
        return Categoria.lubricante
    if "repuesto" in t:
        return Categoria.repuesto
    if "mano de obra" in t or "servicio para mantenimiento" in t or "reparacion" in t:
        return Categoria.mano_obra
    return Categoria.otro


@dataclass
class GarantiaLeida:
    cubre: list[Categoria]
    texto: str
    desde: date
    hasta: date
    tipo: str = "Técnica"

    @property
    def meses(self) -> int:
        return max(1, _meses_entre(self.desde, self.hasta))


@dataclass
class ItemLeido:
    descripcion: str
    partida: str
    categoria: Categoria
    valor_c: int
    correctivo: bool = False
    cantidad: str = "1"
    precio_unitario_c: int | None = None
    factura: str = ""


@dataclass
class ActaLeida:
    numero: str = ""
    tipo_acta: str = ""                    # parcial / definitiva
    orden_compra: str = ""
    placa: str = ""
    proveedor: str = ""
    fecha_acta: date | None = None
    km: int | None = None
    fecha_ejecucion: date | None = None
    items: list[ItemLeido] = field(default_factory=list)
    subtotal_c: int | None = None
    iva_c: int | None = None
    total_c: int | None = None
    garantias: list[GarantiaLeida] = field(default_factory=list)
    faltantes: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    documento: str = "acta"                # acta / informe / memorando / combinado
    numero_informe: str = ""
    numero_memo: str = ""
    numeros_factura: list[str] = field(default_factory=list)
    km_ingreso: int | None = None
    orden_trabajo: str = ""
    facturas: list = field(default_factory=list)        # FacturaLeida (bitacora.ingreso.facturas)
    acta_definitiva: str = ""              # acta de cierre de la OC subida junto con el mantenimiento
    fecha_acta_definitiva: date | None = None

    @property
    def correctivo(self) -> bool:
        return bool(self.items) and all(i.correctivo for i in self.items) and self.km is None

    def a_mantenimiento(self, vehiculo_id: int, contrato_id: int | None = None, archivo: str = "",
                        km_ingreso: int | None = None) -> sv.MantenimientoIn:
        """Propuesta para revisar y guardar con `servicios.registrar_mantenimiento`."""
        if self.fecha_ejecucion is None and self.fecha_acta is None:
            raise ValueError("El acta no tiene fecha de ejecución ni fecha del acta: complétela a mano.")
        correctivo = self.correctivo
        nombre = (f"Mantenimiento {self.km:,} km".replace(",", ".") if self.km
                  else "Mantenimiento correctivo" if correctivo else "Mantenimiento")
        return sv.MantenimientoIn(
            vehiculo_id=vehiculo_id, contrato_id=contrato_id,
            tipo=TipoMantenimiento.correctivo if correctivo else TipoMantenimiento.preventivo,
            nombre=nombre, km_programado=self.km, km_ingreso=km_ingreso if km_ingreso is not None else self.km_ingreso,
            fecha_ejecucion=self.fecha_ejecucion or self.fecha_acta, fecha_acta=self.fecha_acta,
            taller=self.proveedor, total_c=self.total_c, origen=Origen.acta,
            clave_origen=f"acta:{self.numero}" if self.numero else None,
            items=[sv.ItemIn(descripcion=i.descripcion, categoria=i.categoria, correctivo=i.correctivo,
                             partida=i.partida, cantidad=i.cantidad, precio_unitario_c=i.precio_unitario_c,
                             valor_c=i.valor_c, factura=i.factura) for i in self.items],
            respaldos=[sv.RespaldoIn(tipo="acta", numero=self.numero, fecha=self.fecha_acta, archivo=archivo)],
            garantias=[sv.GarantiaIn(cubre=g.cubre, meses=g.meses, tipo=g.tipo, desde=g.desde, hasta=g.hasta)
                       for g in self.garantias],
        )


_CODIGO = r"([A-Z]{2,}(?:[ \t]*-[ \t]*[A-Z0-9]+)+)"


def _tipo_documento(plano: str) -> str:
    inicio = plano[:600].upper()
    if "INFORME DE SATISFACCION" in inicio:
        return "informe"
    if re.match(r"\s*MEMORANDO", inicio):
        return "memorando"
    return "acta"


def leer_acta(texto: str) -> ActaLeida:
    """Lee un acta, un informe de satisfacción o un memorando de pago (el tipo se detecta solo)."""
    plano = _sin_tildes(texto)
    a = ActaLeida(documento=_tipo_documento(plano))
    lineas = [ln for ln in texto.splitlines() if ln.strip()]

    if a.documento == "acta":
        m = re.search(r"ACTA\s+N(?:RO|O|°|º)?\.?\s*:?\s*" + _CODIGO, plano, re.IGNORECASE)
        if m:
            a.numero = re.sub(r"\s+", "", m.group(1)).upper()
    elif a.documento == "informe":
        m = re.search(r"No\.?\s*De\s+Informe\s*:?\s*\|?\s*" + _CODIGO, plano, re.IGNORECASE)
        if m:
            a.numero_informe = re.sub(r"\s+", "", m.group(1)).upper()
            # PDF firmado: «INF-IEJ-ADM-» queda en una línea anterior y «VEH-2026-0905» tras el rótulo
            previo = re.findall(r"(?m)^\s*([A-Z]{2,}(?:-[A-Z0-9]+)*-)\s*$", plano[max(0, m.start() - 400):m.start()])
            if previo and not a.numero_informe.startswith(previo[-1]):
                a.numero_informe = previo[-1] + a.numero_informe
    else:
        m = re.search(r"Memorando\s+(?:N\S*\s*)?" + _CODIGO, plano, re.IGNORECASE)
        if m and m.group(1).upper().endswith("-M"):
            a.numero_memo = m.group(1).upper()
        anexos = plano[plano.upper().rfind("ANEXO"):] if "ANEXO" in plano.upper() else ""
        m = re.search(r"Acta\s+(?:de\s+)?entrega\s+recepcion\D{0,40}?N(?:ro|o|°|º)?\.?\s*" + _CODIGO, anexos, re.I)
        if m:
            a.numero = m.group(1).upper()
        m = re.search(r"Informe\s+de\s+satisfaccion\s+N(?:ro|o|°|º)?\.?\s*" + _CODIGO, anexos, re.I)
        if m:
            a.numero_informe = m.group(1).upper()
        if not a.numero:                     # anexos con el código sin guiones: «REGIEJADMVEH20260901»
            a.numero = _codigo_anexo("REG", anexos)
        if not a.numero_informe:
            a.numero_informe = _codigo_anexo("INF", anexos)
        a.numeros_factura = re.findall(r"Factura\s+N\S*\s*(\d{3}-\d{3}-\d{9})", anexos, re.I)
        m = re.search(r"realizad[oa]\s+el\s+(\d{1,2})\s+de\s+([a-z]+)\s+del?\s+(\d{4})", plano, re.I)
        if m and m.group(2).lower() in MESES:
            a.fecha_ejecucion = _fecha(m.group(1), str(MESES[m.group(2).lower()]), m.group(3))
    m = re.search(r"ACTA\s+DE\s+ENTREGA\s+RECEPCION\s+(PARCIAL|DEFINITIVA)", plano, re.IGNORECASE)
    if m and a.documento == "acta":          # el memorando puede mencionar el acta definitiva de cierre
        a.tipo_acta = m.group(1).lower()
    m = re.search(r"ORDEN\s+DE\s+COMPRA\s+N(?:RO|O|°|º)?\.?\s*([A-Z]{2,}-[A-Z0-9\-]+\d)", plano, re.IGNORECASE)
    if m:
        a.orden_compra = m.group(1).upper()
    m = re.search(r"\bplaca\s+([A-Z]{3}-?\d{3,4})\b", plano, re.IGNORECASE)
    if m:
        a.placa = m.group(1).upper()
    m = re.search(r"empresa\s+(.{3,80}?)\s*,?\s+con\s+RUC", plano, re.IGNORECASE | re.DOTALL)
    if m:
        a.proveedor = re.sub(r"\s+", " ", m.group(1)).strip().rstrip(".")
    m = re.search(r"a\s+los\s+(\d{1,2})\s+d[i]as?\s+(?:del\s+mes\s+)?de\s+([a-z]+)\s+del?\s+ano\s+(\d{4})",
                  plano, re.IGNORECASE)
    if m and m.group(2).lower() in MESES:
        a.fecha_acta = _fecha(m.group(1), str(MESES[m.group(2).lower()]), m.group(3))
    m = (re.search(r"correspondiente\s+a\s+los\s+([\d.]+)\s*km", plano, re.IGNORECASE)
         or re.search(r"Mant\.?\s*([\d.]+)\s*km", plano, re.IGNORECASE))
    if m:
        a.km = int(m.group(1).replace(".", ""))

    plazos = _seccion(lineas, "LIQUIDACION DE PLAZOS", "LIQUIDACION ECON")
    fechas = [f for ln in plazos for f in (_fecha(*x) for x in re.findall(_FECHA, ln)) if f]
    if fechas:
        a.fecha_ejecucion = fechas[-1]      # última columna: fecha real del mantenimiento

    liquidacion = lineas if a.documento == "memorando" else _seccion(lineas, "LIQUIDACION ECON", "GARANTIA")
    for ln in _lineas_con_monto(liquidacion):
        montos = re.findall(_MONTO, ln)
        antes = ln[:ln.rfind("$")]
        partida = re.search(r"\((\d{6})\)", antes)
        celda = next((c for c in antes.split("|") if partida and partida.group(0) in c), antes)
        etiqueta = _sin_tildes(next((c for c in reversed(antes.split("|")) if c.strip()), "")).strip().lower()
        valor = _centavos(montos[-1])
        if partida:
            desc = re.split(r"\s*\(POR PAGAR\)|\s+de\s+los\s+[\d.]+\s*km", celda, flags=re.IGNORECASE)[0]
            desc = re.sub(r"^.*?\bValor\s+total\s*", "", desc, flags=re.IGNORECASE)   # encabezado pegado
            if valor == 0:                   # partida sin gasto («Lubricantes $ 0,00»)
                continue
            a.items.append(ItemLeido(desc.strip(" |"), partida.group(1), categoria_de(desc), valor,
                                     correctivo="correctiv" in _sin_tildes(celda).lower()))
        elif etiqueta.startswith("iva"):
            a.iva_c = valor
        elif "subtotal" in etiqueta:
            a.subtotal_c = valor
        elif etiqueta.startswith("total"):
            a.total_c = valor
            break                            # lo que sigue (saldos de la OC en el informe) no es del pago

    for texto_item, inline, desde, hasta in _filas_garantia(_seccion(lineas, "GARANTIA", "CONSTANCIA")):
        cubre = _categorias_garantia(inline) or _categorias_garantia(texto_item)
        if not cubre:
            a.avisos.append(f"Garantía sin categoría reconocible ({ffecha(desde)} a {ffecha(hasta)}).")
            continue
        a.garantias.append(GarantiaLeida(cubre, ", ".join(NOMBRES_CATEGORIA[c] for c in cubre), desde, hasta))

    if a.documento == "memorando":
        m = re.search(r"(?m)^\s*SUBTOTAL\s*" + _MONTO, plano, re.IGNORECASE)
        en_orden = _items_en_orden(lineas)
        if m and en_orden and sum(i.valor_c for i in en_orden) == _centavos(m.group(1)) \
                and sum(i.valor_c for i in a.items) != _centavos(m.group(1)):
            a.items, a.subtotal_c = en_orden, _centavos(m.group(1))

    zona = plano[:1500] if a.documento == "memorando" else plano[max(0, plano.upper().find("CONDICIONES GENERALES")):]
    if a.km is None and re.search(r"mantenimientos?\s+(?:vehicular\s+)?correctivos?\b", zona, re.IGNORECASE):
        for i in a.items:                    # «servicio … correspondiente a los mantenimientos correctivos»
            i.correctivo = True

    if a.subtotal_c is not None and a.items and sum(i.valor_c for i in a.items) != a.subtotal_c:
        a.avisos.append(f"La suma de las partidas no coincide con el subtotal del {a.documento}: revise los valores.")
    a.faltantes = _faltantes(a)
    return a


def _codigo_anexo(prefijo: str, anexos: str) -> str:
    partes = CODIGO_UNIDAD.split("-")
    m = re.search(prefijo + "".join(r"-?" + re.escape(p) for p in partes) + r"-?(20\d\d)-?(\d{4})\b",
                  anexos, re.IGNORECASE)
    return f"{prefijo}-{CODIGO_UNIDAD}-{m.group(1)}-{m.group(2)}" if m else ""


def _items_en_orden(lineas: list[str]) -> list[ItemLeido]:
    """Tabla del memorando con las columnas mezcladas al extraer el PDF: los montos y las partidas
    aparecen en el mismo orden, así que se emparejan por posición (hasta el SUBTOTAL)."""
    zona = []
    for ln in lineas:
        if re.match(r"\s*SUBTOTAL", _sin_tildes(ln), re.IGNORECASE):
            break
        zona.append(ln)
    encabezado = [n for n, ln in enumerate(zona) if re.search(r"\bITEMS?\b", ln, re.IGNORECASE)]
    texto = "\n".join(zona[encabezado[-1]:] if encabezado else zona)
    montos = re.findall(_MONTO, texto)
    partidas = re.findall(r"\((\d{6})\)", texto)
    if not partidas or len(montos) != len(partidas):
        return []
    items = []
    for partida, monto in zip(partidas, montos):
        nombre = NOMBRES_PARTIDA.get(partida, f"Partida {partida}")
        if _centavos(monto):
            items.append(ItemLeido(nombre, partida, categoria_de(nombre), _centavos(monto)))
    return items


def _faltantes(a: ActaLeida) -> list[str]:
    return [nombre for nombre, valor in (
        ("número de acta", a.numero), ("fecha del acta", a.fecha_acta),
        ("km del mantenimiento", a.km or a.correctivo),
        ("fecha de ejecución", a.fecha_ejecucion), ("valores por partida", a.items), ("total", a.total_c),
        ("garantías", a.garantias)) if not valor]


def categoria_de_factura(descripcion: str) -> Categoria:
    """Categoría de una línea de factura por sus palabras (los filtros de aceite son repuestos)."""
    t = _sin_tildes(descripcion).lower()
    if re.search(r"filtro|pastilla|zapata|bujia|pluma|repuesto|kit|banda|correa|bateria|foco|empaque|disco|arandela|perno|tornillo|sello|reten|amortiguador|rotula", t):
        return Categoria.repuesto
    if re.search(r"aceite|lubric|grasa|refrigerante|liquido|atf|valvulina", t):
        return Categoria.lubricante
    if re.search(r"chequeo|mano de obra|servicio|revision|inspeccion|alineac|balanceo|diagnostic|mantenimiento"
                 r"|lavado|limpieza|instalacion|cambio de", t):
        return Categoria.mano_obra
    return categoria_de(descripcion)


def items_de_factura(f) -> list[ItemLeido]:
    """Líneas de una factura con su categoría. El taller suele facturar por categoría (mano de obra,
    repuestos, lubricantes): si las líneas reconocibles coinciden, las demás («Suministros», «Limpiador»)
    toman esa misma categoría; si la factura mezcla categorías, cada línea queda con la suya."""
    cats = [categoria_de_factura(i.descripcion) for i in f.items]
    claras = {c for c in cats if c != Categoria.otro}
    if len(claras) == 1:
        cats = [next(iter(claras))] * len(cats)
    return [ItemLeido(i.descripcion, "", c, i.valor_c, cantidad=i.cantidad, precio_unitario_c=i.precio_unitario_c,
                      factura=f.numero) for i, c in zip(f.items, cats)]


_PRIORIDAD = {"acta": 0, "informe": 1, "memorando": 2}


def combinar(documentos: list[ActaLeida], facturas: list | None = None) -> ActaLeida:
    """Junta lo leído de los documentos de un mismo mantenimiento. No inventa nada: si dos documentos
    dicen cosas distintas, gana el de mayor prioridad (acta > informe > memorando) y se avisa del total."""
    facturas = list(facturas or [])
    r = ActaLeida(documento="combinado", facturas=facturas)
    definitivas = [d for d in documentos if d.documento == "acta" and d.tipo_acta == "definitiva"]
    otros = [d for d in documentos if not any(d is x for x in definitivas)]
    if definitivas and (otros or facturas):  # el acta de cierre de la OC va como respaldo, no se mezcla
        r.acta_definitiva, r.fecha_acta_definitiva = definitivas[0].numero, definitivas[0].fecha_acta
        documentos = otros
    elif definitivas:
        r.avisos.append("Es el acta de entrega recepción definitiva (cierre de la orden de compra): no describe un "
                        "mantenimiento. Súbala junto con los documentos del último mantenimiento.")
    docs = sorted(documentos, key=lambda d: _PRIORIDAD.get(d.documento, 9))
    for campo in ("numero", "tipo_acta", "orden_compra", "placa", "proveedor", "fecha_acta", "km",
                  "fecha_ejecucion", "numero_informe", "numero_memo"):
        setattr(r, campo, next((getattr(d, campo) for d in docs if getattr(d, campo)), getattr(r, campo)))
    con_valores = next((d for d in docs if d.items), None) or next((d for d in docs if d.total_c), None)
    if con_valores:
        r.items, r.subtotal_c, r.iva_c, r.total_c = (list(con_valores.items), con_valores.subtotal_c,
                                                     con_valores.iva_c, con_valores.total_c)
    r.garantias = next((list(d.garantias) for d in docs if d.garantias), [])
    for d in docs:
        r.avisos += d.avisos
        r.numeros_factura += [n for n in d.numeros_factura if n not in r.numeros_factura]

    if facturas:
        for f in facturas:
            r.avisos += f.avisos
        kms = sorted({f.km for f in facturas if f.km})
        r.km_ingreso = kms[-1] if kms else None
        if len(kms) > 1:
            r.avisos.append("Las facturas traen km distintos (" + ", ".join(f"{k:,}".replace(",", ".") for k in kms)
                            + "): se propone el mayor.")
        ingresos = sorted(f.fecha_inicial for f in facturas if f.fecha_inicial)
        if not r.fecha_ejecucion and ingresos:
            r.fecha_ejecucion = ingresos[0]
        r.orden_trabajo = next((f.orden_taller for f in facturas if f.orden_taller), "")
        r.placa = r.placa or next((f.placa for f in facturas if f.placa), "")
        r.proveedor = r.proveedor or next((f.emisor for f in facturas if f.emisor), "")
        if not r.km:                         # «CHEQUEO DE 45000KM»: km del plan según la factura
            m = next((re.search(r"(\d{1,3}[.,]?\d{3})\s*KM\b", i.descripcion, re.I)
                      for f in facturas for i in f.items if re.search(r"\d{4,6}\s*KM\b", i.descripcion.replace(".", ""), re.I)), None)
            if m:
                r.km = int(re.sub(r"[.,]", "", m.group(1)))
        detalle = [i for f in facturas for i in items_de_factura(f)]
        sub_facturas = sum(f.subtotal_c or 0 for f in facturas)
        if detalle and (not r.items or (r.subtotal_c is not None and sub_facturas == r.subtotal_c)):
            # el detalle de las facturas es más fino que las partidas del acta; la partida se toma de esta
            partidas = {i.categoria: i.partida for i in r.items if i.partida}
            for i in detalle:
                i.partida = partidas.get(i.categoria, "")
            r.items = detalle
        totales = [f.total_c for f in facturas if f.total_c is not None]
        suma = sum(totales) if len(totales) == len(facturas) else None
        if r.total_c is None and suma is not None:
            r.subtotal_c = sum(f.subtotal_c or 0 for f in facturas)
            r.iva_c = sum(f.iva_c or 0 for f in facturas)
            r.total_c = suma
        elif suma is not None and suma != r.total_c and (not r.numeros_factura or len(facturas) >= len(r.numeros_factura)):
            r.avisos.append(f"Las facturas suman ${suma / 100:,.2f} y el documento dice ${r.total_c / 100:,.2f}: "
                            "revise los valores.")
        subidas = {f.numero for f in facturas}
        faltan = [n for n in r.numeros_factura if n not in subidas]
        if faltan:
            r.avisos.append("El memorando menciona facturas que no se subieron: " + ", ".join(faltan) + ".")
        r.numeros_factura += [f.numero for f in facturas if f.numero and f.numero not in r.numeros_factura]
    r.faltantes = _faltantes(r)
    return r


def leer_archivo(ruta: str | Path) -> ActaLeida:
    texto = texto_de(ruta)
    if not texto.strip():
        a = ActaLeida(faltantes=["todo: el PDF no tiene texto (¿escaneado?), ingrese los datos a mano"])
        return a
    return leer_acta(texto)
