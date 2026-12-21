# Churn: alcance de datos y límites de interpretación

Revisión del 2026-10-03 contra `main` (`908ef09`). Fuentes: adaptadores, detector y replay versionado. [Guía del escenario](README.md) · [reglas implementadas](datos-y-reglas.md).

## Alcance actual

Churn no contractual no tiene una etiqueta de baja confirmada en el kit. El detector actual combina cadencia con deterioro parcial en tres ventanas y busca coincidencias en cohortes. Canal y proveedor están disponibles tanto en CSV como en vistas. Las señales exploratorias se envían a Digest y requieren revisión comercial.

## Cobertura de datos y decisiones

| Fenómeno | Evidencia disponible y alcance | Implementación / límite |
|---|---|---|
| Interrupción total, latencia o frecuencia decreciente | Fechas de pedidos, intervalos, historial individual | Cadencia y caída persistente de frecuencia implementadas en ventanas comparables |
| Cliente zombi o actividad residual | Compras presentes, ventas muy inferiores a su base | Señal operativa, nunca etiqueta personal ni abandono confirmado |
| Ticket en descenso gradual | Neto por pedido en tres períodos | Tendencia con mínimo de pedidos; contexto separado de cantidad, precios y mezcla |
| Churn parcial de valor | Caída sostenida de ventas aun con pedidos | Revisión exploratoria; exposición histórica no equivale a pérdida |
| Concentración / abandono de líneas | SKU y línea por pedido | Comparar participación, amplitud y desaparición de líneas habituales |
| Compra de productos más baratos | Precios, cantidades y SKU | Índice de precio de canasta a precios de referencia y precio pagado de SKU comunes; no inferir calidad ni comparar unidades heterogéneas como equivalentes |
| Migración de canal o vendedor | Ambos constan en cada pedido | Se muestra el cambio de dominante; con volumen comercial estable es migración interna, no prueba de fuga de la empresa |
| Mora anterior al deterioro | Factura, vencimiento, pagos parciales y fechas | Se reconstruye vencido al inicio de la ventana y al corte; precedencia temporal, nunca causa demostrada ni alerta comercial por mora aislada |
| Coincidencias por segmento, ciudad, canal, vendedor, línea o proveedor | Dimensiones del cliente y compras previas | Cohortes de exposición previa con denominador fijo, tasa actual y anterior; proveedor compartido no implica responsabilidad |
| Estacionalidad, calendario, compras irregulares | Un ciclo anual, días de compra y comparación con pares | Ventanas de 28 días equilibran días de semana; no se confirma estacionalidad anual ni se elimina una señal por una caída de pares |
| Precio, descuento, margen, costo de servir | Neto, costo, descuentos; sin costo logístico/comercial real | Margen y precio incluidos como contexto; beneficio neto y CLV no estimables |
| Quiebre de stock, surtido y proveedor | Inventario por SKU/bodega, órdenes de compra fechadas | Disponibilidad actual ya investigada; atribución de bodega al cliente es una aproximación geográfica. Retrasos históricos y stock antes del deterioro requieren investigación adicional; no se atribuye causalidad |
| Cancelaciones / pedidos no atendidos | Estado final y facturas | No se conoce fecha/motivo de cancelación ni entrega; no reconstruir un evento histórico inventado |
| Cliente nuevo que no repite, único o reactivado | Alta, primer pedido, recompra | Se declara insuficiencia de historia; no aplicar umbrales de compradores frecuentes a nuevos. Recompra no demuestra recuperación sostenida |
| Contracción general del mercado o de cohortes | Comparación interna | No hay mercado externo ni ventas de competidores; coincidencia no demuestra contagio ni pérdida de cuota de cartera |
| Reclamos, calidad, mala atención, salida del vendedor, cierre del negocio, competencia, fraude, cambio de identidad | No hay CRM, devoluciones, visitas, bajas laborales, motivos ni identidad unificada | Evidencia faltante: investigación humana. No emitir diagnósticos ni probabilidades sobre estos motivos |

No es posible garantizar «todas las variables posibles»: se distingue lo observable, las hipótesis investigables y los fenómenos sin datos.

Los umbrales, mínimos de historia y fórmulas se mantienen en [datos y reglas](datos-y-reglas.md), para evitar dos especificaciones distintas. Las señales no equivalen a políticas del kit ni a probabilidades calibradas.

## Qué, consecuencias, sugerencias y consecuencias de sugerir

| Observación | Consecuencia posible, no confirmada | Sugerencia basada en evidencia | Costo / riesgo y comprobación |
|---|---|---|---|
| Menor actividad o valor | Menor venta y margen si persiste | Contacto diagnóstico y comparación con el histórico | Contactos innecesarios si es calendario; registrar motivo y observar recompra, venta y margen |
| Canasta concentrada/barata | Menor amplitud comercial o margen | Verificar necesidades y surtido antes de cotizar | Incentivo puede destruir margen o subsidiar compras existentes; simular políticas, nunca prometer recuperación |
| Migración interna | Pérdida aparente para un canal/vendedor, continuidad para empresa | Conciliar propiedad y atención del cliente | Doble contacto o atribución errónea; verificar continuidad total |
| Mora previa | Restricción de compra y tensión de caja posibles | Coordinar con expediente de Cartera | Ofrecer crédito puede aumentar exposición; aprobación comercial no autoriza excepciones financieras |
| Varios clientes deteriorándose | Problema común que podría extenderse | Investigar clientes afectados y comparables no afectados, cronología, suministro, precios y atención | Culpar al proveedor/vendedor sin evidencia genera decisiones equivocadas; dejar causa desconocida y seguimiento del patrón |
| Falta de causa observable | Persistencia o expansión del patrón posible | Solicitar evidencia faltante, asignar responsable y fecha | Investigar consume capacidad; priorizar exposición histórica sin sumarla entre cohortes |

No hay resultados causales de intervenciones ni contrafactual: ROI y probabilidad de abandono permanecen no cuantificados. El monitor a 7/30/60 días desde ejecución informa observaciones, no atribución causal. Un pedido aislado no cierra el episodio de deterioro parcial; un plan ejecutado sí puede quedar `resuelta` cuando el monitor verifica recompra y señal apagada. El registro de contactos es independiente.

## Validación y pendientes

El [replay del kit](evaluacion-kit.json), al 2026-09-30, contiene 33 alertas por cadencia y 7 adicionales por deterioro parcial. C0061 es el único caso en Bandeja; los otros 39 están en Digest. Ninguna cohorte cumple conjuntamente los umbrales. Esto no prueba ausencia de problemas colectivos fuera de esos criterios.

Las pruebas controladas cubren migración con continuidad, historia corta, pagos parciales, cohortes, ventanas al corte, mezcla/precio y ausencia de futura información en hechos fechados. No equivalen a una medición de precisión comercial. La validación general y sus omisiones están en [operación](../../operacion/configuracion.md).

Antes de promover señales a Bandeja quedan pendientes revisión de falsos positivos, calibración por fecha/segmento y resultados de contactos. Ya hay contraste de la regla oficial en semillas 17/29 en [cumplimiento](../../reto/cumplimiento-kit.md); no valida todas las señales exploratorias ni reemplaza evaluación comercial. Stock previo al deterioro, retrasos logísticos, reclamos y motivos de baja requieren datos o investigación adicional. Las coincidencias no prueban responsabilidad de vendedores o proveedores.

Pricing e inventario aportan servicios analíticos separados. Sus predicciones no están conectadas automáticamente a la investigación de churn ni demuestran por qué un cliente redujo sus compras.
