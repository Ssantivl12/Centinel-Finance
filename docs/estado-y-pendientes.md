# Estado del proyecto y pendientes

Revisión documental del 2026-10-03 contra `main` (`908ef09`). La [matriz de cumplimiento](cumplimiento-kit.md) distingue implementación, pruebas disponibles y resultados históricos. [Autoridades y planes](autoridad-y-planes-demo.md) define el alcance simulado.

## Cobertura disponible

Churn, mora, descuentos, margen y quiebre de stock tienen detección automática, evidencia al corte, propuestas, decisión humana y ejecución sandbox. Margen vigila las alzas de costo con su plazo hábil de OPE-POL-007, los precios bajo la lista y la caída del margen por línea, y atribuye cada caída a una causa ya detectada con un puente contable para no duplicar expedientes. Churn usa la fórmula oficial por pedidos y conserva deterioro/cohortes como exploración. Hay planes combinados, ofertas con validación determinista, versiones, tareas con dependencias, seguimiento 7/30/60 y cierre explícito. Chat entrega evidencia por SSE y no dispone de herramientas de escritura. Configuración muestra reglas, responsables y autonomía fija en Propone.

Los recorridos activos se consultan por API y Swagger. Ventas bajo costo genera un informe al gerente y registra el acuse de revisión. El monitor de churn y cartera parte de la ejecución, mientras `/seguimientos` conserva contactos y observaciones. El cierre manual de alertas está limitado a churn y mora creciente.

Las políticas admiten catálogo o recuperación vectorial con embeddings locales y pgvector, con el límite de cobertura indicado abajo. Pricing e inventario conservan sus servicios analíticos; sus resultados también alimentan los escenarios de margen y quiebre.

## Pendientes identificados

| Área | Pendiente concreto |
|---|---|
| Proveedores reales | Validar los nueve tipos registrados en el grafo, el selector de chat y el informe de bajo costo con sus proveedores; registrar fecha, modelo, resultado y costo |
| Validación del checkout | Preparar dependencias y kit y ejecutar suites/build sobre `908ef09`; los resultados archivados corresponden a revisiones anteriores |
| Infraestructura | Revalidar Compose completo y pgvector real; se corrigieron migraciones `02`/`03` y ubicación de la extensión `vector` después del merge documentado |
| Políticas vectoriales de cartera | `agentes/recuperacion_politicas.py` solo mapea `mora_creciente`; faltan `cartera_vencida`, `sobrecupo` y `concentracion_cartera`. Usar modo `catalogo` para cubrir todos los tipos |
| Vigencia de propuestas SQL | Las alertas de cartera SQL no llevan `data_version`; falta aplicarles la misma invalidación por corte/huella y exigencia de versión que a las de snapshot |
| Política financiera y configuración | El Vigía SQL usa constantes de umbrales y no filtra por vigencia documental; el replay incluye alertas en 2025 aunque FIN-POL-004 comienza en 2026. El resumen de mora en `/config` aún describe la regla OR de snapshot, no todo el triage SQL |
| Pagos parciales | Saldo/antigüedad descuentan importes pagados, pero tendencia SQL, riesgo ML y monitor de recuperación presuponen pagos completos del kit; adaptar antes de usar pagos parciales reales |
| Evaluación comercial | Calibrar señales exploratorias y revisar falsos positivos/negativos con expertos; cumplimiento de fórmula no mide precisión |
| Producción | Validar autoridad organizacional, delegaciones, excepciones, separación de funciones, autenticación, integraciones y criterios económicos |
| Ampliaciones | Aprobación del plan mensual de inventario y fraccionamiento de pedidos |
| Quiebre de stock | Validar las probabilidades de JEV con proveedores reales; cotizaciones de proveedores alternos en lugar del costo estimado; lead time, capacidad y flete urgente reales |
| Margen | Validar con Comercial la lectura acumulada de PRECIO-001 y el criterio de explicación por residuo; elasticidad medida con experimentos de precio; vista de proveedor en `v_costos_historicos` |
| Operación a escala | Bus SSE entre procesos, recuperación de eventos perdidos y persistencia por agregados en lugar de instantánea global |

## Evidencia y límites

La [evaluación multisemilla](evaluacion-kit.json) archiva el contraste de churn con un oráculo independiente en tres cortes y semillas 17/29; su mora es el detector de snapshot. El [replay SQL financiero](escenarios/mora/evaluacion-kit.json) evalúa kit y semillas 7/17/29/123. Los informes anteriores registran comprobaciones PostgreSQL y frontend. Esta revisión contrastó documentación con código, esquemas e informes, sin volver a ejecutar esas pruebas. Los comandos y la procedencia están en [cumplimiento](cumplimiento-kit.md).

No existen resultados causales de retención, motivos de abandono ni historial completo de acuerdos/reclamos. Un ciclo anual no certifica estacionalidad. Cupo, cancelaciones y atributos de catálogo son fotos finales. La memoria de rechazos no reentrena modelos. Estas limitaciones deben seguir visibles en la demo y en cualquier ampliación.
