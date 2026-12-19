# Instalación en un servidor Linux (F9)

Para que TI ponga la bitácora en la intranet. Todo corre con Docker en el mismo servidor:

| Servicio | Qué hace | Red |
|---|---|---|
| `web` | nginx con HTTPS en el puerto **8641** (el mismo de la computadora). Es lo único que se abre. | Hacia la intranet |
| `app` | La bitácora. Siempre pide correo y contraseña de la institución (directorio activo). | Interna, y salida al directorio |
| `mariadb` | La base de datos (MariaDB 11.4). Sin puertos hacia afuera. | Solo interna |
| `respaldo` | Copia cifrada todos los días a las 02:00 en `servidor/respaldos/`. | Solo interna |

## Lo que se necesita

- Linux con Docker Engine y Docker Compose v2 (`docker compose version`), `openssl` y `python3`.
- Para construir la imagen, salida a internet (imágenes de Docker, paquetes de Debian y de Python). Sin internet,
  ver «Servidor sin internet» abajo.
- De TI: la dirección del controlador de dominio con LDAPS (puerto 636), el certificado de la entidad que lo firmó
  (.pem), los dominios de correo y, solo si el correo no es el nombre de inicio de sesión, una cuenta de servicio de
  solo lectura con la base de búsqueda.
- Si se quiere evitar la advertencia del navegador: un certificado HTTPS de la institución para el nombre del
  servidor.

## Instalar

```
git clone <repositorio> bitacora && cd bitacora/servidor
mkdir -p certificados && cp /ruta/ca-del-directorio.pem certificados/directorio-ca.pem
./instalar.sh
```

El instalador:

1. Revisa que estén Docker, Compose, openssl y python3.
2. La primera vez crea `servidor/.env` (permisos 600): genera las contraseñas de MariaDB y pregunta el correo del
   primer administrador, la dirección del directorio, los dominios de correo y la contraseña de las copias.
3. Si no hay certificado HTTPS en `servidor/certificados/`, crea uno provisional para el nombre y las IP del
   servidor (el navegador avisará hasta reemplazarlo).
4. Construye la imagen, arranca todo y espera a que la app responda.

Al final indica la dirección: `https://<servidor>:8641`. Quien escribe `http://` en ese puerto pasa a `https://`.

Para cambiar algo de la configuración: editar `servidor/.env` y correr `docker compose up -d` en `servidor/`.

## Certificados

- `servidor/certificados/servidor.crt` y `servidor.key`: HTTPS. Para usar el de la institución, reemplazar esos dos
  archivos y correr `./instalar.sh` otra vez (o `docker compose restart web`).
- `servidor/certificados/directorio-ca.pem`: para verificar el directorio activo. Sin él (o si no corresponde), la app
  no deja entrar a nadie y lo dice en pantalla.

## Primer ingreso

Entra la persona de `BITACORA_ADMIN_INICIAL` con su correo y la contraseña de su computadora, y en
**Ajustes → Usuarios** agrega a las demás con su rol. Ver `docs/usuarios-y-permisos.md`.

## Pasar los datos de la computadora al servidor

Con la app ya instalada (aunque el primer administrador ya exista: eso no cuenta como datos), copiar
`datos/bitacora.db` de la computadora al servidor y correr en `servidor/`:

```
docker compose run --rm -v /ruta/bitacora.db:/importar/bitacora.db:ro app \
    sh -c 'python -m bitacora traspasar --origen /importar/bitacora.db --destino "$BITACORA_DB_URL"'
```

Copia todo, compara las dos bases fila por fila y muestra cuántas filas pasó. Las actas y contratos subidos
(`datos/archivos/` de la computadora) se copian al volumen de la app:

```
docker compose cp /ruta/archivos/. app:/app/datos/archivos/
```

## Copias de seguridad

Todos los días a `BITACORA_RESPALDO_HORA` (02:00) y al arrancar, en `servidor/respaldos/`, cifradas con
`BITACORA_RESPALDO_CLAVE`. Se guardan `BITACORA_RESPALDO_DIAS` días (30).

- `bitacora-AAAAMMDD-HHMM.respaldo`: los datos. Se restauran desde la app (**Ajustes → Respaldo**, solo
  administradores) con la misma contraseña.
- `bitacora-AAAAMMDD-HHMM.sql.cifrado`: la base entera, con usuarios y registro de accesos, para recuperar el
  servidor completo:

```
docker compose run --rm -v "$PWD/respaldos:/respaldos" respaldo \
    python -m bitacora descifrar /respaldos/bitacora-AAAAMMDD-HHMM.sql.cifrado --salida /respaldos/base.sql
docker compose exec -T mariadb sh -c 'mariadb -u root -p"$MARIADB_ROOT_PASSWORD" bitacora' < respaldos/base.sql
rm respaldos/base.sql
```

Guarde la contraseña de las copias fuera del servidor: sin ella no se pueden abrir. Conviene que TI lleve la carpeta
`servidor/respaldos/` a otro equipo con su sistema de copias habitual.

## Actualizar

```
cd bitacora && git pull && cd servidor && ./instalar.sh
```

No cambia `servidor/.env` ni los certificados. La app aplica sola los cambios de la base al arrancar.

## Servidor sin internet

En un equipo con internet y Docker:

```
docker compose -f servidor/docker-compose.yml build app
docker save bitacora-vehicular:local mariadb:11.4 nginx:stable-alpine -o bitacora-imagenes.tar
```

Llevar `bitacora-imagenes.tar` y el repositorio al servidor, y ahí:

```
docker load -i bitacora-imagenes.tar
cd servidor && SIN_CONSTRUIR=1 ./instalar.sh
```

## Seguridad de la instalación

- Solo el puerto 8641 queda abierto, con TLS 1.2 o 1.3 y cabeceras de seguridad (HSTS, sin incrustar en otros
  sitios, sin referer). MariaDB no tiene puertos hacia afuera.
- La app y la copia corren con un usuario sin privilegios, sin capacidades de Linux y con el sistema de archivos de
  solo lectura; solo escriben en sus volúmenes.
- La IP de cada computadora que queda en la bitácora de cambios la pone nginx; la app no acepta esa cabecera si no
  viene de nginx.
- La imagen del servidor no funciona sin el ingreso con correo (nadie entra como «usuario local»).
- Contraseñas solo en `servidor/.env` (permisos 600), que no va al repositorio. Las copias quedan con permisos 600.
- Registros de Docker limitados a 50 MB por servicio.

## Comandos útiles (en `servidor/`)

| Para | Comando |
|---|---|
| Ver el estado | `docker compose ps` |
| Ver registros | `docker compose logs -f app` |
| Detener / arrancar | `docker compose stop` / `docker compose up -d` |
| Hacer una copia ahora | `docker compose exec respaldo python -m bitacora respaldar --carpeta /respaldos` |
