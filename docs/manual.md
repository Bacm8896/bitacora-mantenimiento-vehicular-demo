# Manual de uso — Bitácora de Mantenimiento Vehicular

Esta app lleva la bitácora del vehículo institucional: mantenimientos (preventivos y correctivos), garantías
del contrato y de fábrica, uso diario (km de inicio y fin) y cargas de gasolina de caja chica. Con eso avisa
cuándo toca el próximo mantenimiento, qué garantías siguen vigentes y qué reparación podría reclamarse en
garantía. Genera la bitácora, el estado de garantías y la hoja mensual en Word y PDF, y un Excel con todo.
Funciona en su computadora, sin internet.

**La app no firma ni envía nada.** Usted revisa los documentos y los firma como siempre.

## 1. Abrir la app

- Doble clic en **iniciar.bat** (o en el acceso directo «Bitácora vehicular» del escritorio). Se abre el
  navegador en `http://localhost:8641`.
- La primera vez instala lo necesario; puede tardar unos minutos. Necesita Python 3.11 o superior.
- Para cerrar, cierre la ventana negra.
- Para practicar sin tocar sus datos: **iniciar.bat demo** (acceso directo «Bitácora vehicular
  (demostración)»). Abre un vehículo ficticio (placa XXX-0000) en una base aparte, en `http://localhost:8642`.

## 2. Primeros pasos (una sola vez)

1. **Inicio → Registrar vehículo**: placa, marca, modelo, año, chasis, motor, fecha de adquisición y km
   inicial. El plan viene en 5.000 km, con aviso 1.000 km antes; se cambia en **Vehículo → Ficha y plan**. Al faltar ese margen, **Inicio** y **Uso diario** avisan «Cerca del mantenimiento de … km: tramite el turno en el taller», con el taller y la OC que lo cubren.
2. **Vehículo → Garantía de fábrica**: meses, km máximos y si exige taller autorizado. La app avisa si un
   mantenimiento se hizo tarde o fuera del taller autorizado, porque eso puede hacer perder la garantía.
3. **Vehículo → Documentos**: matrícula, SOAT, revisión, póliza… con su fecha de vencimiento.
4. **Ajustes → Contratos**: suba el PDF (o Word) de cada orden de compra y, si hace falta, su TDR. La app llena
   código, proveedor, fecha de fin, rango de km y meses de garantía; lo de la orden de compra manda y el TDR
   completa lo que falte. Revise y pulse **Agregar contrato**. Un contrato mal creado se arregla en **Corregir o
   eliminar un contrato** (solo se puede eliminar si ningún mantenimiento lo usa). Las que vienen del Gestor de
   Pagos se crean solas al importar.
5. **Ajustes → Conductores**: los conductores que llenan la hoja de uso. En **Corregir o eliminar un conductor** se cambia el nombre, se desactiva (deja de aparecer en las listas) o se elimina si nunca se usó.
6. **Reportes → Firmas**: quién elabora y quién revisa los reportes.

## 3. Mantenimientos

**Mantenimientos** tiene cuatro pestañas:

| Pestaña | Cuándo |
|---|---|
| **Importar del gestor** | El pago se tramitó en el Gestor de Pagos. Es lo normal. |
| **Cargar documentos** | Mantenimientos anteriores al gestor: suba el acta, el informe de satisfacción, el memorando de pago y/o las facturas. |
| **Registro manual** | No hay acta digital: escriba los datos a mano. |
| **Historial** | Ver, corregir o anular lo registrado. |

**Importar del gestor.** En el Gestor de Pagos, **Historial → Exportar a bitácora** descarga un archivo
`.json`. Súbalo aquí: la app muestra qué es nuevo, qué cambió y qué ya estaba, y pulse **Importar**. Puede
importarlo las veces que quiera: lo que ya estaba se actualiza, no se duplica.

**Cargar documentos.** Suba juntos los documentos de **un mismo mantenimiento** (PDF, Word o el XML de la
factura del SRI); basta con uno. La app reconoce cada uno y junta los datos:

| Documento | Qué aporta |
|---|---|
| Acta de entrega recepción | Número, fechas, km del plan, valores por partida y garantías (manda sobre los demás). |
| Informe de satisfacción | Su número, valores por partida y garantías (la tabla de saldos de la OC se ignora). |
| Memorando de pago | Valores por partida, fecha de realización y los números del acta, informe y facturas anexos. |
| Facturas | El **km real de ingreso** al taller, la fecha de ingreso, la orden del taller y el detalle de lo cambiado. |
| Acta de entrega recepción definitiva | El cierre de la OC: se guarda como respaldo del mantenimiento con el que se sube (no se mezcla con sus datos). |

**Correctivos.** Si el acta o el memorando dicen que el servicio corresponde a un mantenimiento correctivo (y no a un km del plan), la app lo propone como **Mantenimiento correctivo** y no pide km del plan.

Con facturas, cada línea queda con su factura, cantidad, precio unitario y subtotal (sin IVA), y la categoría se
toma de la factura (el taller factura por separado mano de obra, repuestos y lubricantes). Revise todo antes de
guardar: lo que no se encontró aparece en el aviso, y también si el memorando anexa una
factura que no subió o si las facturas no suman lo que dice el documento. Los archivos quedan como respaldos
del mantenimiento.

**Garantías del mantenimiento.** La fecha **desde** es la que dice el acta o el informe; si no la dicen, la de
ejecución.
Cada ítem tiene su categoría (mano de obra, repuesto, lubricante); la garantía se aplica por categoría.

**Correctivos.** Si registra un correctivo (o marca un ítem como correctivo) y hay una garantía vigente que
cubre esa categoría, la app avisa: **puede reclamarse en garantía**. Revise el caso con el proveedor.

**Nada se borra.** Un error se corrige o se anula con un motivo, y queda en el historial. Los mantenimientos
importados del gestor se corrigen en el gestor y se vuelven a importar.

## 4. Uso diario

**Uso diario → Registrar un día**: el día, el conductor y el **km que marca el odómetro al terminar el día** (se lee
en la tarde o a la mañana siguiente, antes de salir), o **no se usó**. La app calcula los **km usados** contra la
lectura anterior: si ayer terminó en 50.300 y hoy en 50.700, se usaron 400 km.

La primera vez la app pide también el km con que empezó (propone el del último mantenimiento). Si olvida un día y
lo registra después, el día siguiente se recalcula solo. La hoja mensual en blanco tiene la misma columna para
que el conductor la llene a mano. La app avisa
si el km retrocede, si hay un salto (km sin registrar entre dos días) o un recorrido muy alto.

En **Mes** puede marcar de una vez los fines de semana o los días elegidos como «no se usó».

## 5. Gasolina

**Gasolina**: fecha, valor, galones, factura, reposición de caja chica, gasolinera, conductor y, si lo tiene,
el km al cargar. Con el km, la app calcula el rendimiento (km por galón) entre cargas. Una carga mal registrada se anula con motivo.

## 6. Garantías

**Garantías** muestra las garantías de cada mantenimiento (vigente, por vencer, vencida) y la garantía de
fábrica. El **Inicio** resume las alertas: próximo mantenimiento, garantías, documentos por vencer y posibles
reclamos.

## 7. Reportes

| Reporte | Qué es |
|---|---|
| **Bitácora de mantenimientos** | Todos los mantenimientos del periodo con sus actas, facturas y garantías; el **detalle de respaldos** de cada uno (por factura: concepto, cantidad, precio unitario, subtotal y total con IVA) y el gasto por año. Word y PDF. |
| **Estado de garantías** | Garantías vigentes y vencidas a una fecha. |
| **Hoja mensual de uso** | Llena, con lo registrado; o en blanco, para que el conductor la llene a mano. |
| **Excel** | Todo en un libro: mantenimientos, ítems, garantías, uso y gasolina. |

Los archivos quedan en la carpeta `salidas\`. El PDF se crea con Word; si Word no está, descargue el Word.

## 8. Respaldo

- **Copia automática:** cada día, al abrir la app, se guarda una copia de la base en `datos\respaldos\`
  (se conservan las últimas 14).
- **Respaldo cifrado:** **Ajustes → Respaldo**, escriba una contraseña (mínimo 10 caracteres) y descargue el
  archivo `.respaldo`. Guárdelo en una carpeta protegida (OneDrive institucional) y la contraseña aparte: sin
  ella no se puede abrir, y no hay forma de recuperarla.
- **Restaurar:** en la misma pestaña, suba el `.respaldo` y escriba la contraseña. Si la base tiene datos, se
  reemplazan por completo (pide escribir REEMPLAZAR).

Para pasar la app a otra computadora: copie la carpeta del proyecto, abra **iniciar.bat** y restaure el respaldo.

## 9. Usuarios (en el servidor)

| Usuario | Qué puede hacer |
|---|---|
| **Administrador** | Todo. |
| **Chofer** | Solo registrar el uso diario: los km del día y si se usó o no el vehículo; y las cargas de gasolina con su factura. |
| **Supervisor** | Ver todo y generar los reportes, sin modificar nada. |

El administrador los agrega en **Ajustes → Usuarios**. En la computadora, sin ingreso con correo, se trabaja como
administrador.

## 10. Problemas frecuentes

| Problema | Qué hacer |
|---|---|
| «No se encontró Python» | Instale Python 3.11 o superior desde python.org marcando «Add python.exe to PATH». |
| Computadora sin internet | En otra con internet ejecute `herramientas\preparar_paquetes.bat` y copie la carpeta completa (con `paquetes\`). |
| Se abrió en otro puerto (8643, 8645…) | Otro programa usaba el 8641: la app usa el siguiente libre. Es normal; los datos son los mismos. |
| La app no es visible desde otra computadora | Es a propósito: solo funciona en esta computadora (protección de datos). |
| La app ya estaba abierta | iniciar.bat solo abre el navegador; no se abre dos veces. |
| No se generó el PDF | Word no está instalado o está ocupado: cierre Word y vuelva a generar, o use el Word. |
| El acta no se leyó completa | Si es escaneada (imagen), no tiene texto: registre a mano. Revise siempre lo leído. |
| Se instaló mal | Borre `.venv\instalado.ok` y abra de nuevo iniciar.bat. |
| Tardó en abrir después de actualizar la app | Es normal: si la actualización trae paquetes nuevos, iniciar.bat los instala una vez. |
