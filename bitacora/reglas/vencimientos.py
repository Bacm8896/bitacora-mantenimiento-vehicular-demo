"""Vencimientos de los documentos del vehículo: matrícula, SOAT, revisión técnica, póliza (F0 §5.7)."""
from __future__ import annotations

from datetime import date

from bitacora.dominio.modelos import DocumentoVehiculo
from bitacora.reglas.comun import AVISO, CRITICO, Alerta, ffecha

NOMBRES = {"matricula": "Matrícula", "soat": "SOAT", "revision_tecnica": "Revisión técnica",
           "poliza": "Póliza", "otro": "Documento"}
DIAS_AVISO = 30


def _nombre(d: DocumentoVehiculo) -> str:
    tipo = d.tipo.value if hasattr(d.tipo, "value") else str(d.tipo)
    return NOMBRES.get(tipo, tipo) + (f" {d.numero}" if d.numero else "")


def vigentes(documentos: list[DocumentoVehiculo]) -> list[DocumentoVehiculo]:
    """El más reciente de cada tipo (una matrícula renovada reemplaza a la anterior)."""
    ultimos: dict[str, DocumentoVehiculo] = {}
    for d in documentos:
        clave = d.tipo.value if hasattr(d.tipo, "value") else str(d.tipo)
        if clave == "otro":
            clave = f"otro:{d.id or id(d)}"
        actual = ultimos.get(clave)
        if actual is None or (d.vencimiento or date.min) > (actual.vencimiento or date.min):
            ultimos[clave] = d
    return list(ultimos.values())


def alertas_documentos(documentos: list[DocumentoVehiculo], hoy: date, dias_aviso: int = DIAS_AVISO) -> list[Alerta]:
    out = []
    for d in vigentes(documentos):
        if d.vencimiento is None:
            continue
        if hoy > d.vencimiento:
            out.append(Alerta(CRITICO, "documento_vencido",
                              f"{_nombre(d)} vencido desde el {ffecha(d.vencimiento)}.", {"documento_id": d.id}))
        elif (d.vencimiento - hoy).days <= dias_aviso:
            out.append(Alerta(AVISO, "documento_por_vencer",
                              f"{_nombre(d)} vence el {ffecha(d.vencimiento)}.", {"documento_id": d.id}))
    return out
