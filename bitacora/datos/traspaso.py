"""Pasar todos los datos de una base a otra (p. ej. de la SQLite de la computadora a MariaDB en el servidor).

Usa el mismo formato que el respaldo (`respaldo.exportar` / `respaldo.importar`), así que copia todas las tablas
con sus identificadores (no los usuarios ni el registro de accesos, que son de cada servidor). La base de destino
debe estar vacía; puede tener ya sus usuarios (p. ej. el primer administrador del servidor), y esos eventos se
conservan. Al terminar compara las dos bases fila por fila y deja un evento «traspasar» en el destino.
La sesión de destino debe ser de un administrador (la consola usa la identidad del sistema).

Consola:  python -m bitacora traspasar --origen datos/bitacora.db --destino "mariadb+pymysql://bitacora@servidor/bitacora"
          (contraseña del destino en BITACORA_DB_CLAVE)
"""
from __future__ import annotations

from sqlmodel import Session

from bitacora.datos import respaldo
from bitacora.dominio.modelos import Evento


class TraspasoIncompleto(RuntimeError):
    pass


def traspasar(origen: Session, destino: Session) -> dict[str, int]:
    """Copia todo de `origen` a `destino` (vacía) y verifica que quedaron iguales. Devuelve filas por tabla."""
    if not respaldo.vacia(destino):
        raise ValueError("La base de destino ya tiene datos: el traspaso solo se hace a una base vacía.")
    datos = respaldo.exportar(origen)
    cuentas = respaldo.importar(destino, datos, registrar=False)
    diferencias = comparar(origen, destino)
    if diferencias:
        raise TraspasoIncompleto("El destino no quedó igual al origen en: " + ", ".join(diferencias))
    destino.add(Evento(entidad="respaldo", entidad_id=None, accion="traspasar",
                       detalle={"version_app": datos.get("version_app", ""), "filas": sum(cuentas.values())}))
    destino.commit()
    return cuentas


def comparar(a: Session, b: Session) -> list[str]:
    """Tablas cuyo contenido difiere entre dos bases (vacío si son iguales). En `b` no cuentan los eventos de
    seguridad propios del servidor (los que no vienen de `a`), que el traspaso conserva."""
    ta, tb = respaldo.exportar(a)["tablas"], respaldo.exportar(b)["tablas"]
    ids_a = {f["id"] for f in ta.get("evento", [])}
    tb["evento"] = [f for f in tb.get("evento", [])
                    if not (f["entidad"] in respaldo.ENTIDADES_SEGURIDAD and f["id"] not in ids_a)]
    return [t for t in ta if _ordenar(ta[t]) != _ordenar(tb.get(t, []))]


def _ordenar(filas: list[dict]) -> list[dict]:
    return sorted(filas, key=lambda f: str(f.get("id", f.get("clave"))))
