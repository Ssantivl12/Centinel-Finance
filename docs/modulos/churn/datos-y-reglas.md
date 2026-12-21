# Datos y reglas de churn

Revisión del 2026-10-03. Son reglas del detector actual, no un modelo supervisado de probabilidad de abandono.

Esta página permite auditar la implementación. El inventario amplio de variables, consecuencias y límites está en [alcance y límites](alcance-y-limitaciones.md). Las fórmulas vigentes están en `backend/datos/churn.py`, `backend/datos/clientes.py` y `backend/vigia/clientes.py`.

## Datos al corte

| Fuente del kit | Uso |
|---|---|
| `clientes`, `pedidos`, `pedidos_detalle` | Alta, cadencia, ventas netas, ticket, línea, SKU, canal y vendedor |
| `productos`, `proveedores` | Proveedor y clase de producto; son atributos de catálogo sin versión histórica |
| `facturas`, `pagos` | Saldo vencido en dos fechas, pagos parciales y restricciones de cartera |
| `inventario_diario`, `lista_precios`, `costos_proveedor` | Contexto de disponibilidad y precios; un faltante actual no prueba causa histórica |
| Políticas PDF | Límites de crédito, descuentos y margen; nunca autorizan excepciones automáticas |

En Postgres, el agente solo lee vistas `v_*`; `infra/db/06_churn_dimensiones.sql` incorpora canal y proveedor. El adaptador CSV conserva esas dimensiones para comparar ambos modos. `Snapshot` corta pedidos, facturas, pagos y precios por fecha. La fecha del corte, la versión de la fórmula y una huella de los datos acompañan la evidencia.

## Detección individual

**Cadencia oficial.** Requiere al menos diez pedidos no cancelados, incluidos pedidos distintos del mismo día. El intervalo es `(última fecha − primera fecha)/(n−1)`; todas las compras en un día implican historia insuficiente. La ausencia debe superar estrictamente tres intervalos: se compara `ausencia × (n−1) > 3 × duración` antes de redondear. CV < 0,5 prioriza Bandeja; los patrones irregulares o con CV ausente quedan en Digest sin eliminar incumplimientos oficiales. CV no es una probabilidad. La [variante por días distintos](../../reto/cumplimiento-kit.md) es una alternativa futura que requiere evaluación comercial.

**Deterioro parcial.** Compara tres ventanas completas de 28 días (antigua, intermedia, reciente), con al menos cinco pedidos en cada ventana base y detalle de los pedidos. La base económica es la media de las dos primeras. Se comprueba:

| Señal | Regla de exploración |
|---|---|
| Actividad residual | Hay compra reciente, pero venta reciente entre 0 y 25% de la base |
| Ventas / frecuencia en descenso | Dos transiciones sucesivas, cada una ≤ 80% de la ventana anterior |
| Ticket gradual | Dos transiciones sucesivas ≤ 85%; al menos cinco pedidos recientes |
| Concentración de línea | Tres o más líneas en cada ventana base y una en la reciente, con cinco pedidos recientes |
| Canasta de menor precio | Índice de composición ≤ 0,8 usando los mismos SKU y precios base, cobertura monetaria ≥ 80% de ambos lados y cinco pedidos recientes |

El índice de canasta compara el precio de referencia de SKU comunes ponderado por cantidades. Se informa aparte el cambio de precio efectivamente pagado, para no confundir mezcla y descuentos; comparar cantidades de unidades distintas sigue siendo un proxy imperfecto. Cambios de canal/vendedor dominante necesitan participación de al menos 60% en ambos períodos; si ventas y pedidos totales recientes conservan al menos 80% de la base, se describen como migración interna y no disparan churn por sí solos.

## Coincidencias entre clientes

Las cohortes usan segmento, ciudad, canal, vendedor, línea y proveedor observados **antes** de medir el deterioro. Se comparan los mismos miembros en el corte actual y 28 días antes. El denominador incluye a quien dejó de comprar, siempre que tuviera historial evaluable en el corte anterior. Una coincidencia requiere ≥ 10 clientes evaluables, ≥ 3 afectados, tasa actual ≥ 30% y aumento ≥ 15 puntos porcentuales. Se informa también la tasa del resto.

Las cohortes pueden superponerse: un cliente aparece en su segmento, ciudad, canal, vendedor, línea y proveedor. La consulta compartida conserva una sola huella por corte y no suma seis veces su exposición. Una coincidencia en una ventana de 28 días no demuestra que las bajas fueran simultáneas ni que el atributo de la cohorte sea la causa. Cuando no se conoce la causa, la acción propuesta es investigar y seguir si el patrón persiste o se extiende.

## Evidencia y ciclo de vida

El catálogo de consultas registradas incluye `actividad_cliente`, `exposicion_comercial`, `ventanas_churn`, `senales_churn`, `cohortes_churn`, `mezcla_y_migracion`, `precios_canasta`, `mora_previa`, `contexto_cartera`, `productos_habituales` e `historial_compras`. Los anexos del detalle muestran sus filas y parámetros. `mora_previa` recompone facturas y pagos a cada fecha para establecer precedencia temporal, sin inferir motivo.

Un episodio de ausencia se cierra cuando se observa una recompra posterior a su última compra; el registro declara que no es atribuible a la acción. El deterioro parcial pasa a observación cuando desaparecen sus señales, sin cerrarse solo por una compra aislada. La propuesta se vuelve obsoleta si cambia el corte o la versión de datos antes de aprobarla. Editar incrementa la versión y exige aprobar después; el rol es declarado, sin autenticación empresarial.

Los contactos viven en `/alertas/{id}/seguimientos`. El monitor (`vigia/resultados.py`) verifica a 7/30/60 días **desde la ejecución** con datos de la fecha exacta, al avanzar: exige recompra y desaparición de la señal para cambiar `estado` a `resuelta`; a los 60 días sin cumplirlo pasa a `sin_resolver`. `estado_episodio` y el estado del plan son campos distintos. El monitor genera revisiones hasta el fin del dataset.

## Validación

El [replay archivado](evaluacion-kit.json) informa **40 alertas** al 2026-09-30: **33 por cadencia y 7 por deterioro**, con C0061 en Bandeja y 39 en Digest. Encontró cero cohortes por encima de los umbrales. `backend/tests/test_churn_ampliado.py` cubre continuidad tras migración, historia insuficiente, pagos parciales, cohortes, corte y diferencia entre precio y mezcla. `test_cumplimiento_kit.py` incluye el monitor desde ejecución y horizontes fuera del dataset. Son informes y pruebas existentes, no una ejecución nueva durante esta revisión documental.
