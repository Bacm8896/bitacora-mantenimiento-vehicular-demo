# Usuarios, permisos, auditoría e ingreso (F7, F8 y F10)

Prepara la app para varias personas en el servidor de la intranet: quién puede hacer qué, el registro de quién hizo
cada cosa (F7) y el ingreso con el correo institucional y la contraseña de la computadora (F8, al final).

## Roles

| Rol | Puede |
|---|---|
| Administrador (`admin`) | Todo: mantenimientos, uso diario, gasolina, documentos, contratos, conductores, firmas, respaldos, usuarios y registro de accesos. |
| Chofer (`editor`) | Registrar y corregir el uso diario (km del día y si se usó o no), y registrar y anular cargas de gasolina con su factura. Ve únicamente Inicio, Uso diario, Gasolina y Ayuda. |
| Supervisor (`lector`) | Ver todas las páginas y generar los reportes. No guarda nada y no ve los formularios para modificar. |

El nombre entre paréntesis es el que se guarda en la base.

Los usuarios se manejan en **Ajustes → Usuarios** (solo la ve un administrador). No se borran: se desactivan, para
que la bitácora de cambios siga diciendo quién fue. Siempre queda al menos un administrador activo.

## Dónde se comprueban los permisos

En la base, no en los botones: `bitacora/seguridad.py` revisa cada cambio antes de guardarlo, venga de cualquier
página, de una importación o de la consola. Sin usuario identificado no se guarda nada. Si alguien sin permiso
intenta guardar, la app muestra «No se guardó: … solo consulta» y la base queda como estaba.

## Auditoría

- **Bitácora de cambios** (tabla `evento`): cada cambio queda con el correo de quien lo hizo y la IP de su
  computadora. Solo se agregan filas: nadie, ni un administrador, puede cambiarlas ni borrarlas desde la app.
  También quedan los cambios de usuarios, restaurar un respaldo y el traspaso de datos.
- **Registro de accesos** (tabla `acceso`): entradas correctas, rechazadas y salidas, con correo, IP y hora (lo
  llena el ingreso). Se conserva un año: la app borra lo más antiguo una vez al día y deja constancia en la
  bitácora de cambios.

## Primer administrador

En el servidor, la variable `BITACORA_ADMIN_INICIAL` lleva el correo del primer administrador. Si la base no
tiene ningún usuario, la app lo crea al arrancar; si ya hay usuarios, no hace nada. Ese administrador agrega a los
demás desde **Ajustes → Usuarios**. El correo va en la configuración del servidor, nunca en el repositorio.

## En la computadora de siempre

Sin `BITACORA_INGRESO=directorio` (por ejemplo al usar `iniciar.bat` en una computadora), la app trabaja como
**usuario local** con permisos de administrador, igual que la versión 1.0.0. Con `BITACORA_USUARIO_LOCAL` se pone
el correo que quedará en la bitácora de cambios. El modo demostración firma como «demostracion».

## Respaldos

El respaldo cifrado y el traspaso **no** incluyen usuarios ni registro de accesos: son de cada servidor. Restaurar
un respaldo no cambia quién puede entrar ni borra el registro de accesos.

## Ingreso con el correo de la institución (servidor)

Con `BITACORA_INGRESO=directorio` la app pide correo y contraseña antes de mostrar cualquier página. Es la misma
contraseña con la que se entra a la computadora: la comprueba el directorio activo (Active Directory) de la
institución. Quien entra debe estar además en **Ajustes → Usuarios**; con una cuenta válida que no está en la lista,
la app responde que no tiene acceso y que lo pida al administrador.

- **La contraseña no se guarda.** Se envía al directorio por una conexión cifrada (`ldaps://`, o `ldap://` con
  StartTLS) y se descarta. No queda en la base, en registros ni en la pantalla. Una contraseña vacía nunca se acepta.
- **El certificado del directorio siempre se verifica.** Si el certificado no es de la entidad indicada en
  `BITACORA_LDAP_CA` o no corresponde al nombre del servidor, nadie entra y el registro de accesos muestra el error.
- **Intentos fallidos:** 5 seguidos con un mismo correo, o 10 desde una misma computadora, en 15 minutos bloquean
  el ingreso 15 minutos. El mensaje es el mismo si el correo no existe o si la contraseña está mal.
- **Sesión:** se cierra sola tras 30 minutos sin uso, y con el botón **Salir**. En cada página se vuelve a leer el
  rol: si el administrador le quita el acceso o le cambia el rol a alguien, vale desde su siguiente clic.
- **Configuración incompleta o insegura** (por ejemplo `ldap://` sin cifrar): la app no deja entrar a nadie y dice
  qué falta.

Lo que TI tiene que dar: la dirección del controlador de dominio con LDAPS (puerto 636), el certificado de la
entidad que lo firmó, los dominios de correo, y, solo si el correo no es el nombre de inicio de sesión, una cuenta
de servicio de solo lectura con la base de búsqueda. Las variables están comentadas en `.env.ejemplo`.

## Archivos subidos (F10)

- Solo el administrador ve los campos para subir documentos (actas, facturas, órdenes de compra, archivo del
  gestor). Al supervisor y al chofer no les aparecen.
- Cada archivo se revisa por lo que contiene, no solo por la extensión (`bitacora/archivos.py`): un .pdf tiene que
  ser un PDF; un .docx, un documento de Word que al abrirse no pase de 200 MB; un .xml no puede traer DOCTYPE ni
  definiciones de entidades (las facturas del SRI no las usan); un .json o .respaldo tiene que leerse como tal.
  Máximo 50 MB por archivo, igual que el servidor web.
- Lo que no pasa la revisión no se guarda y se informa cuál y por qué.
- Al descargar un documento de un mantenimiento, la ruta guardada en la base solo se usa si queda dentro de la
  carpeta de archivos.

## Pruebas automáticas (F10)

`.github/workflows/pruebas.yml` corre en GitHub, en cada solicitud de unión y en cada cambio que llega a main:
todas las pruebas con SQLite, todas otra vez contra una MariaDB 11.4 desechable, y `pip-audit`, que avisa si alguna
versión de `requirements.txt` tiene fallas de seguridad publicadas. Solo usa datos ficticios. En un repositorio
privado consume minutos del plan gratuito de GitHub Actions (unos pocos por corrida).
