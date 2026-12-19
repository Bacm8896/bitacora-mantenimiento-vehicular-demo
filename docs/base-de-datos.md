# Base de datos (F6)

La app funciona igual con dos bases:

| Dónde | Base | Cómo se elige |
|---|---|---|
| Computadora (como hasta ahora) y modo demostración | SQLite, archivo `datos/bitacora.db` | Por defecto, o `BITACORA_DB` con otra ruta |
| Servidor de la intranet (piloto) | MariaDB | `BITACORA_DB_URL` |

El modo demostración siempre usa su propia base SQLite, aparte, aunque exista `BITACORA_DB_URL`.

## Variables

| Variable | Para qué | Ejemplo |
|---|---|---|
| `BITACORA_DB_URL` | Dirección de MariaDB. Si existe, tiene prioridad sobre `BITACORA_DB`. | `mariadb+pymysql://bitacora@servidor:3306/bitacora` |
| `BITACORA_DB_CLAVE` | Contraseña de MariaDB, aparte de la dirección (no hay que escapar `@`, `:` ni `/`). Si la dirección ya trae contraseña, se usa la de la dirección. | — |
| `BITACORA_DB` | Archivo SQLite. | `D:\bitacora\bitacora.db` |
| `BITACORA_ARCHIVOS` | Carpeta de las actas y contratos subidos cuando la base está en el servidor. Por defecto `datos/archivos`. | `/srv/bitacora/archivos` |

La app nunca muestra la contraseña: en mensajes y en la consola aparece como `***`.

## Tablas y migraciones

Las tablas las crea y actualiza Alembic (`bitacora/datos/migraciones/`); la app aplica lo que falte cada vez que
abre la base, así que no hay un paso aparte.

- **Revisión 0001**: las 13 tablas de la versión 1.0.0. En una base vacía (SQLite o MariaDB) las crea. En una
  base SQLite de la 1.0.0, hecha antes de las migraciones, solo agrega lo que falte y la marca con su versión;
  no toca los datos.
- **Revisión 0002** (F7): tablas `usuario` y `acceso`, y columnas `usuario` e `ip` en `evento`. Los eventos
  anteriores quedan con esas columnas en blanco.
- **Para cambiar una tabla** (fases siguientes): se cambia el modelo en `bitacora/dominio/modelos.py` y se crea una
  migración nueva contra una base vacía:
  ```
  set BITACORA_DB=%TEMP%\vacia.db
  .venv\Scripts\alembic upgrade head
  .venv\Scripts\alembic revision --autogenerate -m "Qué cambia"
  ```
  Se revisa el archivo generado en `bitacora/datos/migraciones/versions/`. La prueba
  `test_esquema_de_las_migraciones_igual_a_los_modelos` falla si un modelo cambia sin su migración.
- `alembic current` muestra la versión de la base que indiquen las variables.

### Diferencias de MariaDB que ya están cubiertas

- Los textos libres (descripciones, observaciones, taller, archivos) son `TEXT`: en MariaDB un `VARCHAR` sin
  largo sería de 255 caracteres y cortaría con error.
- La hora de los eventos guarda microsegundos (`DATETIME(6)`), como SQLite.
- Juego de caracteres `utf8mb4` (tildes, ñ y cualquier símbolo).
- En MariaDB las comparaciones de texto no distinguen mayúsculas: dos códigos de contrato o números de acta que
  solo difieran en mayúsculas cuentan como el mismo (en SQLite contarían como distintos).

## Pasar los datos de la computadora al servidor

Con la base de MariaDB vacía (la app o `alembic upgrade head` ya crearon las tablas, o se crean solas):

```
set BITACORA_DB_CLAVE=la-contraseña
.venv\Scripts\python -m bitacora traspasar --origen datos\bitacora.db --destino "mariadb+pymysql://bitacora@servidor:3306/bitacora"
```

Copia todas las tablas con sus números internos, compara las dos bases fila por fila y muestra cuántas filas pasó
de cada tabla. Si el destino ya tiene datos, no hace nada (los usuarios que ya tenga el servidor no cuentan como datos). Los usuarios y el registro de accesos no se copian
(son de cada servidor); en el destino queda un evento «traspasar». Las actas y contratos subidos (`datos/archivos/`) se
copian aparte a la carpeta `BITACORA_ARCHIVOS` del servidor.

## MariaDB de desarrollo (Docker)

Para probar en la computadora sin servidor:

1. Copie `.env.ejemplo` como `.env` y cambie las dos contraseñas (`.env` no va al repositorio).
2. `docker compose -f docker-compose.dev.yml up -d` (MariaDB 11.4 en `127.0.0.1:3306`, solo esta computadora).
3. Para que la app la use: `set BITACORA_DB_URL=mariadb+pymysql://bitacora@127.0.0.1:3306/bitacora` y
   `set BITACORA_DB_CLAVE=` con la contraseña del `.env`.

### Pruebas contra MariaDB

El contenedor trae dos bases vacías para las pruebas (`bitacora_pruebas` y `bitacora_pruebas2`; cada prueba las
borra, nunca la base `bitacora`):

```
set BITACORA_PRUEBAS_DB_URL=mariadb+pymysql://bitacora:CLAVE@127.0.0.1:3306/bitacora_pruebas
set BITACORA_PRUEBAS_DB_URL2=mariadb+pymysql://bitacora:CLAVE@127.0.0.1:3306/bitacora_pruebas2
.venv\Scripts\python -m pytest
```

Sin esas variables las pruebas usan SQLite. Contra MariaDB se omiten las dos pruebas propias del archivo SQLite
(copia diaria y adopción de una base 1.0.0).

## Copias de seguridad

- SQLite: igual que antes, copia diaria en `datos/respaldos/` y respaldo cifrado en **Ajustes**.
- MariaDB: el respaldo cifrado de **Ajustes** funciona igual. La copia diaria automática la hace el servicio
  `respaldo` del servidor (datos y `mariadb-dump` completo, cifrados; ver `docs/instalacion-linux.md`).
