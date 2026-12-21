# Datos y corte

De dónde salen los datos, qué fecha toma Centinela como «hoy» y cómo leer cada cifra. Las reglas propias de cada problema están en su [módulo](../README.md#módulos).

## El dataset

Distribuidora Andina es una distribuidora ficticia con **500 clientes, 200 SKU, 25 vendedores, 40 proveedores y 2 bodegas**, con datos del 2025-10-01 al 2026-09-30. Los importes están en pesos colombianos (COP) y son sintéticos. El kit trae 20.013 pedidos, 60.103 líneas y 146.000 registros de inventario diario, además de su diccionario de datos y las tres políticas en PDF. El kit no se versiona en Git.

| Grupo | Tablas | Uso |
|---|---|---|
| Comercial | clientes, pedidos, pedidos_detalle, vendedores | Cadencia de compra, ventanas, segmento, canal, vendedor, precio efectivo y ventas |
| Catálogo y precio | productos, lista_precios, costos_proveedor | Línea, clase ABC, proveedor, vigencias de precio y costo |
| Cartera | facturas, pagos | Saldo abierto, vencido y días de pago |
| Abastecimiento | inventario_diario, ordenes_compra, proveedores, bodegas | Existencias, demanda atendida, suministro y planificación |
| Referencias | ref_topes_descuento, ref_margen_minimo_linea | Topes comerciales y margen mínimo por línea |

Los nombres personales no llegan a la evidencia que reciben los modelos.

## Fuentes y modos

| Modo | Cómo se activa | Qué funciona |
|---|---|---|
| PostgreSQL | `DATABASE_URL` con el rol `centinela_ro` (y `CENTINELA_DATOS=postgres` o vacía) | Todo: detectores por snapshot, Vigía SQL de cartera, evidencia SQL de los agentes y control `GET /cartera/control` |
| CSV | `CENTINELA_DATOS=csv` y `KIT_DIR` | Churn, descuentos, margen, quiebre y ventas bajo costo. Sin detección de cartera; `/cartera/control` responde 503 |
| Sin fuente | Ninguna de las anteriores | Siete expedientes de ejemplo al 2026-09-30, consultables por API |

Si `DATABASE_URL` está definida, el Vigía SQL de cartera la usa aunque el snapshot venga de CSV. Inventario y quiebre leen siempre los CSV del kit (`INVENTARIO_KIT_DIR`, o `KIT_DIR` como respaldo), también en modo PostgreSQL. Pricing lee CSV o las vistas `v_pricing_*`.

En PostgreSQL la aplicación solo lee vistas `centinela.v_*` creadas por los scripts de `infra/db/`. Las consultas son fijas y parametrizadas; ningún agente construye SQL.

### Snapshot al corte

`backend/datos/clientes.py` arma un **Snapshot**: pedidos, líneas, catálogo de clientes, facturas, pagos, stock de los últimos 30 días, precios y costos con fecha menor o igual al corte. Cada detector y cada consulta de los agentes trabajan sobre él.

Leer las vistas de una base remota tarda segundos. `FuenteCacheada` guarda el snapshot de los dos últimos cortes durante cinco minutos, compartido entre la API, el monitor y los agentes. `POST /corte/actualizar` descarta la caché para leer datos nuevos.

## La fecha de corte

El corte es el día que Centinela considera «hoy». Vive en el estado de la aplicación (`fecha_simulada` en los contratos) y va del 2025-10-01 al 2026-09-30.

- **Operación normal.** Con una fuente configurada, la API trabaja al último día con datos. Al arrancar, si el estado está atrasado, lo lleva a ese día con una sola detección. `POST /corte/actualizar` repite la detección en ese día, incluido el Vigía SQL de cartera, y reintenta los análisis que quedaron en error.
- **Replay.** Para reproducir una fecha pasada, `POST /simulacion/reiniciar?dia=AAAA-MM-DD` archiva el estado y empieza en ese día; `POST /simulacion/avanzar?dias=N` avanza y detecta. [Corte y replay](../reto/demo-cinco-minutos.md) explica cuándo usar cada uno.

La función `centinela.fecha_corte()` del kit no es este corte: la carga de la base ajusta sus permisos, pero las consultas propias pasan el corte como parámetro explícito.

Cada servicio analítico elige el modelo entrenado hasta su corte: pricing exige que el corte de la petición coincida con el de la aplicación; inventario acepta un corte explícito, pero no uno anterior al entrenamiento de su modelo.

## Cómo cambia la fuente según el problema

| Módulo | Fuente y objetivo | Inventario y cancelaciones |
|---|---|---|
| Churn | Snapshot: interrupción y deterioro de compras | Stock actual como contexto; pedidos cancelados excluidos según el estado final |
| Mora y cartera | SQL en vivo y snapshot como respaldo de evidencia | Se acumulan abonos por factura al corte. La tendencia usa la liquidación completa, el riesgo descuenta abonos observados y el monitor acota la recuperación por el saldo inicial de cada factura |
| Descuentos y margen | Snapshot, listas, costos y política vigente | Excluyen cancelaciones según el estado final; el puente de margen no demuestra causalidad |
| Ventas bajo costo | Líneas facturadas del día y aporte del vendedor en 30 días | Neto frente al costo registrado en cada línea; excluye pendientes y cancelados |
| Quiebre | Snapshot, CSV de inventario y modelo LightGBM o promedio histórico | Cobertura retrospectiva y proyección de suministro son medidas distintas; una OC vencida no cuenta como llegada |
| Pricing | Ocho tablas CSV o vistas; unidades diarias de pedidos no cancelados | Días con stock no positivo o desconocido se excluyen del entrenamiento |
| Inventario | Seis CSV; por defecto unidades pedidas brutas | Incluye pedidos que luego se cancelaron, porque el kit no trae fecha de cancelación |

Estos objetivos **no son intercambiables**: la demanda de inventario no se usa como curva de pricing, y una baja de ventas no basta para declarar churn.

## Tiempo y calidad de los datos

- El corte filtra hechos fechados: pedidos, facturas, pagos, precios y costos. Las features y etiquetas de los modelos tienen sus propios cortes, documentados en cada módulo.
- Cliente, segmento, cupo, proveedor y estados finales no tienen historial. Filtrar por fecha no reconstruye versiones que el kit no guarda.
- La clase ABC del kit usa el año completo. Inventario la reconstruye con los 90 días previos para sus features; pricing usa la del catálogo y conserva esa limitación.
- Los pedidos no traen bodega; se infiere por la ciudad, con el mapa del generador.
- Las órdenes de compra pendientes se reconstruyen por fechas de creación, entrega esperada y recepción, no por su estado final. El kit no trae recepciones parciales.
- Un año de datos permite ver tendencias, pero no confirmar estacionalidad anual.
- Las vistas originales del kit no filtran todas sus fechas con `fecha_corte()`. No uses una vista del kit como prueba de un corte histórico sin revisarla.

Los módulos rechazan datos incompletos o incompatibles con errores explícitos. No hay un validador universal para cualquier ERP.

## Políticas

Las reglas vienen de tres políticas del kit, convertidas en un catálogo JSONL de 43 fragmentos con vigencia (`knowledge/Vectorizable/`). `backend/conocimiento/catalogo.py` las valida y selecciona la versión vigente por módulo y fecha. La [guía del catálogo](../../knowledge/README.md) explica el formato, la exportación y la búsqueda vectorial.

| Política | Cubre |
|---|---|
| FIN-POL-004 | Plazos, cupo, tramos de mora, comunicación y escalamiento |
| COM-POL-002 | Topes de descuento por segmento, aprobación especial, prohibición de vender bajo costo y revisión comercial |
| OPE-POL-007 | Cobertura por clase ABC, órdenes retrasadas, revisión de precios y margen mínimo por línea |

Las políticas rigen desde el 2026-01-01. Pricing, inventario, descuentos y margen leen sus umbrales del catálogo y rechazan cortes sin regla vigente. El Vigía SQL de cartera es la excepción: usa constantes (`UmbralesMora`, `UmbralesCartera`) y detecta también en 2025; está en [pendientes](../estado-y-pendientes.md).

## Qué significa cada cifra

| Cifra | Significa | No significa |
|---|---|---|
| Exposición de churn | Ventas históricas de referencia del cliente | Pérdida confirmada ni recuperación esperada de una campaña |
| Saldo de cartera | Saldo del tramo o exceso sobre el cupo | Cobro garantizado |
| Ganancia de pricing | Ganancia bruta condicionada al precio, costo y demanda simulados | Suma contable de facturas |
| Plan de inventario | Unidades de demanda y suministro recomendado | Ahorro financiero ni disponibilidad diaria garantizada |
| Pérdida de ventas bajo costo | Pérdida bruta ya facturada | Exposición futura; no se suma al dinero en riesgo |
| Confianza o probabilidad del decisor | Juicio del modelo sobre la evidencia | Probabilidad calibrada de éxito |

Cada consulta registrada guarda nombre, parámetros, corte, filas, columnas y huella; las SQL guardan además `sql_hash`. Los modelos ML guardan huellas de datos y del modelo, esquema y validación.

Los ID de clientes y SKU que aparecen en estas guías son ejemplos del kit. Ningún detector los usa como regla; las evaluaciones con otras semillas del generador lo comprueban.

## Expedientes de ejemplo

`backend/plataforma/datos_ejemplo.json` trae siete expedientes al 2026-09-30, generados por `backend/herramientas/generar_datos_ejemplo.py`. Solo se cargan cuando no hay fuente configurada y sirven para probar los recorridos por API con expedientes precargados. Con una fuente, cada caso lo crea su detector con otro número.

| ID | Caso | Con fuente lo detecta |
|---|---|---|
| A-0001 | Mora creciente de C0496 | El Vigía SQL de cartera |
| A-0002 | Alza de costo de PR08 en cuatro SKU de Hogar | El control de [margen](../modulos/margen/README.md) |
| A-0003 | Cobertura de P0119 en BOD-MDE y retraso de OC-003421 | El control de [quiebre](../modulos/quiebre/README.md) |
| A-0004 | Descuentos sobre el tope de V03 | El control de [descuentos](../modulos/descuentos/README.md) |
| A-0005 | Fuga de C0061 | El detector de [churn](../modulos/churn/README.md) |
| A-0006 | P0097 vendido bajo la lista | Los controles de margen y descuentos |
| A-0007 | Cartera vencida de C0063 | El Vigía SQL de cartera |
