# F0 — Diseño de la Bitácora de Mantenimiento Vehicular

Documento de diseño. Todavía no hay código. Sigue el mismo método del Gestor de Pagos (otro sistema propio): primero el diseño, luego fases cortas que se revisan una por una, todo offline y sin datos personales en el código.

## 1. Objetivo

Lo que se pidió: **una bitácora de los mantenimientos para controlar qué se le hace al vehículo y ver las garantías.** Ese es el núcleo.

Como complemento, la app registra el **uso diario** (km de inicio y de fin, o "no se usó") y la **gasolina** pagada por caja chica. Con eso, el kilometraje del vehículo siempre está al día y la app sabe cuándo toca el próximo mantenimiento.

**Quién la usa:** una sola persona (el administrador) registra todo con la información que le pasan los conductores.

## 2. Alcance

| Incluye | No incluye |
|---|---|
| Historial de mantenimientos (preventivos cada 5.000 km, correctivos y otros) con sus respaldos | Órdenes de movilización (no se usan) |
| **Garantías**: qué está cubierto, hasta cuándo, avisos de vencimiento, aviso si una falla cae dentro de una garantía vigente | Pasajeros, destinos detallados |
| Uso diario: km del odómetro al terminar el día (los km usados se calculan), o "no se usó" | Trámite del pago (lo hace el Gestor) |
| Gasolina pagada por caja chica | Varios usuarios, GPS |
| Ficha del vehículo y vencimientos (matrícula, SOAT, revisión técnica, póliza) | |
| Reportes en Word/PDF y Excel | |

El diseño admite varios vehículos desde el inicio, aunque hoy haya uno.

## 3. Fuentes de datos

```
 Gestor de Pagos ──(JSON por pago)──────────► ┐
 Actas firmadas (mantenimientos anteriores) ──► Carga histórica ┼──► Bitácora (SQLite) ──► Reportes / Alertas
 Hoja del conductor (a mano) ──► Registro diario ┤
 Facturas de gasolina (caja chica) ──────────► ┘
```

### 3.1 Gestor de Pagos (enlace)
No se comparte la base de datos. En el gestor, *Historial y saldos → Pagos → Exportar a bitácora* descarga un JSON con todos los pagos del contrato que ya tienen el acta firmada (estado «firmado» o posterior):

```json
{
  "formato": "bitacora-mantenimiento/1",
  "contrato": {"codigo": "IC-IEJ-901-2026", "proveedor": "…", "km_desde": 40000, "km_hasta": 70000,
               "garantias": [{"cubre": ["repuesto", "lubricante"], "meses": 12}, {"cubre": ["mano_obra"], "meses": 6}]},
  "mantenimientos": [{
    "origen": {"sistema": "gestor-pagos", "pago_id": 12, "contrato": "IC-IEJ-901-2026"},
    "vehiculo": {"placa": "XXX-0000"},
    "mantenimiento": {"nombre": "Mantenimiento 55.000 km", "km_programado": 55000, "km_ingreso": 55180,
                      "fecha_ejecucion": "2027-02-10", "taller": "…", "orden_trabajo": "…",
                      "items": [{"descripcion": "…", "categoria": "mano_obra", "correctivo": false,
                                 "partida": "530405", "cantidad": "1", "valor_c": 2000}],
                      "total_con_iva_c": 13570},
    "garantias": [{"cubre": ["repuesto", "lubricante"], "meses": 12, "desde": "2027-02-10"}, "…"],
    "respaldos": {"nro_informe": "…", "nro_acta": "…", "fecha_acta": "2027-02-12", "nro_memorando": "…",
                  "cur": "…", "facturas": [{"numero": "…", "fecha": "…", "total_c": 0}]},
    "estado_pago": "pagado"
  }]
}
```

- Ítems sin IVA; total con IVA; todo en centavos enteros.
- Las garantías se guardan **como datos de cada contrato**. El `desde` es la misma fecha «DESDE» que escribe el acta firmada. El contrato define si se cuenta desde la ejecución o desde la recepción (`base_garantia`).
- Un ítem `correctivo` dentro de un preventivo también se revisa contra las garantías vigentes.
- La clave `gestor:<contrato>:<pago_id>` evita duplicados. Reimportar muestra antes qué cambia (por ejemplo, CUR y estado «pagado») y deja constancia en un Evento. Lo anulado en la bitácora no se reimporta.
- El contrato se crea o actualiza en la bitácora con el rango de km (sacado de los entregables) y los términos de garantía.

### 3.2 Carga histórica (actas)
Hay actas de todos los mantenimientos. Cada mantenimiento anterior se registra con un formulario que sigue el orden del acta: fecha, km, taller, ítems, valores, garantías, número de acta e informe, y la ruta del PDF.

Si el PDF o Word tiene texto, la app **lee el acta y llena el formulario** para que solo lo revises: número, orden de compra, placa, fecha del acta, km, fecha real de ejecución, valores por partida, subtotal, IVA, total y la tabla de garantías con sus fechas «DESDE» y «HASTA» tal cual. No extrae nombres de personas. Lo que no encuentra lo indica como faltante, y si las partidas no suman el subtotal, avisa. Un PDF escaneado (sin texto) se ingresa a mano. Los mantenimientos que ya están en el gestor se importan con la exportación JSON.

### 3.3 Registro diario de uso
Reemplaza la hoja a mano con un formulario por día:

| Campo | Nota |
|---|---|
| Fecha | Una fila por día y vehículo |
| ¿Se usó? | Sí / No |
| Km de inicio | Si se usó. La app propone el km final del último día registrado |
| Km de fin | Si se usó. Debe ser ≥ km de inicio |
| Conductor | Lista de conductores |
| Observación | Opcional (novedades, fallas) |

Para ponerse al día rápido, hay una **vista de mes** donde se marcan en bloque los días que no se usó (fines de semana, feriados) y se llenan los demás. También se puede **imprimir la hoja mensual** en blanco para el conductor, con las mismas columnas, para que lo que entrega a mano se digite fácil.

### 3.4 Gasolina (caja chica)
Cada carga: fecha, km al cargar (opcional), galones, valor, gasolinera, número de factura y número de reposición de caja chica. Con esto se tiene el gasto mensual y un rendimiento aproximado en km/galón.

## 4. Modelo de datos (borrador)

| Tabla | Campos principales |
|---|---|
| **Vehiculo** | placa, marca, modelo, año, chasis, motor, fecha de adquisición, km inicial, estado |
| **DocumentoVehiculo** | tipo (matrícula / SOAT / revisión técnica / póliza), número, vencimiento, archivo |
| **Conductor** | nombres, activo |
| **UsoDiario** | vehículo, fecha (única), usado, km inicio, km fin, conductor, observación |
| **CargaCombustible** | vehículo, fecha, km, galones, valor, gasolinera, factura, reposición de caja chica |
| **Contrato** | código (p. ej. IC-IEJ-901-2026), proveedor, rango de km cubierto (p. ej. 40.000–70.000) |
| **Mantenimiento** | vehículo, contrato, tipo (preventivo / correctivo / siniestro / otro), km programado, km de ingreso, fecha, taller, orden de trabajo, total, estado del pago, origen (gestor / acta / manual), clave de origen |
| **ItemMantenimiento** | mantenimiento, descripción, categoría (mano de obra / repuesto / lubricante), cantidad, valor |
| **Garantia** | mantenimiento, qué cubre (categoría o ítem), tipo, meses, km (si aplica), desde, hasta (calculado), estado |
| **GarantiaFabrica** | vehículo, cobertura (años y km), desde (fecha de adquisición), hasta, condiciones (por ejemplo, mantenimientos en taller autorizado de la marca) |
| **Respaldo** | mantenimiento, tipo (informe / acta / factura / memorando / CUR), número, fecha, archivo |
| **Evento** | registro de importaciones, correcciones y anulaciones (nada se borra) |

Datos personales (LOPDP): solo el nombre del conductor. La base y los respaldos van cifrados como en el gestor.

## 5. Reglas

1. **Plan de mantenimiento:** preventivo cada 5.000 km. Próximo = último preventivo + 5.000. Avisos: *próximo* (por ejemplo, a 1.000 km) y *vencido*.
2. **Garantías:**
   - "Hasta" = fecha del acta + meses, según los datos del contrato.
   - Estados: vigente / por vencer (30 días) / vencida.
   - Al registrar un **correctivo**, la app revisa si alguna garantía vigente cubre esa categoría o ítem y lo marca: *"posible reclamo de garantía — mantenimiento X, acta Y"*.
3. **El kilometraje no retrocede:**
   - El km de inicio de un día debe coincidir con el km de fin del día usado anterior. Si no coincide, aparece la alerta *km sin registrar* (no bloquea, pero queda visible).
   - El km de ingreso de un mantenimiento debe cuadrar con el uso diario de esa fecha.
4. **Garantía de fábrica:**
   - Se muestra vigente o vencida por fecha y por km actual, lo que se cumpla primero.
   - Mientras esté vigente, la app avisa si un mantenimiento se registra en un taller no autorizado o con un atraso mayor a la tolerancia (1.000 km por defecto, configurable por vehículo), porque podría hacer perder la garantía. El contrato puede exigir un taller autorizado para conservarla.
5. **Contrato:** la app avisa si un mantenimiento cae fuera del rango de km de su contrato, o si el siguiente preventivo ya no está cubierto (por ejemplo, al acercarse a 70.000 km se necesita una nueva contratación).
6. Los registros importados no se editan a mano: se corrigen en el origen y se reimportan, o se anulan con un motivo.
7. Vencimientos de matrícula, SOAT, revisión técnica y póliza: avisos a 30 días.

## 6. Pantallas (Streamlit)

1. **Inicio:** km actual, próximo mantenimiento, garantías vigentes y por vencer, alertas.
2. **Mantenimientos:** historial y detalle (ítems, garantías, respaldos), *Importar del gestor*, *Cargar documentos* (acta, informe, memorando y facturas del mismo mantenimiento).
3. **Garantías:** tabla de vigentes y vencidas, filtro por categoría.
4. **Uso diario:** vista de mes y formulario del día.
5. **Gasolina:** cargas y gasto del mes.
6. **Vehículo:** ficha y documentos.
7. **Reportes**, **Ajustes y respaldo**.

## 7. Documentos

Con el estilo de los documentos del gestor (encabezado institucional, tablas, firmas), en plantillas docxtpl:

| Documento | Contenido | Prioridad |
|---|---|---|
| **Bitácora de mantenimientos** | Ficha del vehículo y todos los mantenimientos en orden: fecha, km, tipo, trabajos, valor, acta, informe, factura y garantía | **Principal** |
| **Estado de garantías** | Garantías vigentes y por vencer a una fecha | Principal |
| **Hoja mensual de uso** | Días del mes con km de inicio y de fin, km recorridos y gasolina. Sirve en blanco (para el conductor) o llena (para archivo) | Complemento |
| Excel de la bitácora | Lo mismo, para filtrar y revisar | Complemento |

## 8. Técnica

- Python, Streamlit, SQLite (SQLModel) y docxtpl, igual que el gestor. Se reutilizan el respaldo cifrado, `iniciar.bat` y el modo `demo`.
- Puertos **8641** (real) y **8642** (demo). Solo escucha en localhost y no envía estadísticas.

## 9. Fases

| Fase | Entrega |
|---|---|
| **F0** | Este diseño |
| **F1** | Núcleo: modelo, plan de 5.000 km, garantías y aviso de posible reclamo, validación de km, tests |
| **F2** | Ingreso de datos: exportador en el gestor + importación JSON, carga de actas (con lectura del PDF), uso diario, gasolina |
| **F3** | Interfaz Streamlit |
| **F4** | Documentos: bitácora de mantenimientos, estado de garantías, hoja mensual |
| **F5** | Entrega: `iniciar.bat`, respaldo cifrado, modo demo, manual |

Al final de cada fase, la entrega queda para tu revisión. Commit solo con tu aprobación.

## 10. Decisiones tomadas (2026-12-15)

1. El uso se registra por día (km de inicio y de fin, o "no se usó"), no por viaje.
2. No hay órdenes de movilización.
3. La gasolina se paga con caja chica y se registra con factura y número de reposición.
4. Preventivo cada 5.000 km. Cada contrato cubre un rango de km.
5. Hay actas de todos los mantenimientos: carga histórica completa.
6. Lo principal es la bitácora de mantenimientos y las garantías.
7. No se registran pasajeros.
8. Las garantías técnicas son solo por tiempo y se guardan por contrato. Por ejemplo: 12 meses repuestos y lubricantes, 6 meses mano de obra, desde la ejecución. Para contratos anteriores se toman de cada acta o TDR al cargarlas.
9. El vehículo tiene garantía de fábrica y se registra aparte (tabla GarantiaFabrica).

## 11. Pendientes (no bloquean F1)

1. Cobertura de la garantía de fábrica (años y km) y sus condiciones, del certificado o manual de garantía del vehículo.
2. ~~Fecha desde la que corre la garantía~~ **Resuelto:** se cuenta desde la ejecución, como el acta firmada (`base_garantia: ejecucion`).
