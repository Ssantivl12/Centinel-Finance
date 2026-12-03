# Product

<!-- impeccable:product-schema 1 -->

Contexto de producto para diseño. Los recorridos actuales se consultan por API y Swagger. El detalle técnico está en [docs](docs/README.md).

## Platform

API HTTP documentada en OpenAPI

## Stack

Python con FastAPI, Pydantic y LangGraph. PostgreSQL con extensión pgvector disponible. Pricing usa CatBoost, inventario LightGBM y cartera una regresión logística como evidencia de riesgo. Las políticas se consumen desde un catálogo JSONL por módulo y vigencia, con recuperación opcional mediante embeddings locales y pgvector.

## Users

- Gerencia: CFO simulado que revisa, edita, aprueba o rechaza planes sandbox; no concede excepciones implícitas.
- Comercial: investiga interrupción/deterioro de compras, decide tareas y registra seguimiento.
- Cartera: revisa saldo, antigüedad y alternativas financieras de un expediente.
- Compras: consulta demanda mensual, cobertura y reajustes propuestos por SKU/bodega.
- Jurado: evalúa escenarios con el reloj simulado y contrasta cifras con evidencia.

## Product Purpose

Centinela convierte datos de la distribuidora en evidencia revisable y propuestas de decisión. El flujo de alertas exige aprobación antes de generar borradores sandbox. Los servicios de pricing e inventario permiten explorar escenarios y planes sin cambiar precios u órdenes.

## Positioning

Los expedientes de Bandeja documentan el problema, los hechos, las hipótesis, la exposición y la propuesta. Cartera separa decisiones financieras de avisos rutinarios. Inventario ofrece riesgo de quiebre y planificación mensual. Pricing está disponible por API y CLI. Las pérdidas facturadas se registran por separado de la exposición en riesgo. Las muestras y las simulaciones deben conservar su procedencia y sus supuestos.

## Operating Context

Datos sintéticos de 2025-10-01 a 2026-09-30, en COP. La API con fuente empieza sin alertas en el primer día; el modo de ejemplos muestra expedientes al cierre del kit. El estado persistido puede recuperar otro corte.

La API expone Bandeja, Digest y Cartera, el detalle de los expedientes, sus decisiones y la bitácora. Churn y cartera verifican resultados a 7/30/60 días desde la ejecución. Churn también registra contactos y observaciones. Inventario tiene filtros de fecha, horizonte, SKU y bodega. El chat consulta evidencia por streaming y `/config` devuelve reglas de referencia y autonomía Propone. La API registra ofertas comerciales versionadas, tareas, cierres con evidencia para churn y mora creciente, y el acuse de revisión de ventas bajo costo.

## Capabilities and Constraints

| Función | Estado |
|---|---|
| Churn | Detector automático de cadencia/deterioro, cohortes, agentes y seguimiento |
| Cartera | Vigía SQL al avanzar: tendencia, vencido, sobrecupo y concentración. API de control, agentes y verificación de resultados. Los CSV aportan evidencia de respaldo |
| Descuentos | Control semanal por vendedor, medidas de COM-POL-002 y evaluación de beneficio contextual |
| Ventas bajo costo | Pérdida facturada, informe al gerente y revisión; sin aprobación de medidas ni recuperación automática |
| Margen | Alzas de costo, precio bajo lista, puente contable y propuestas aprobables |
| Quiebre | Cobertura, órdenes retrasadas, proyección de stock y opciones de proveedor en sandbox |
| Pricing | Simulación de precios con margen mínimo, demanda y confianza por API y CLI. Margen la usa como evidencia |
| Inventario | Forecasting y compras/reajustes sugeridos; sin emitir órdenes |
| Ejecución | Solo tareas/borradores sandbox del flujo de alertas |
| Datos | Evidencia al corte con limitaciones de atributos que son foto final |
| Identidad | Usuario y rol declarados, sin autenticación empresarial |

Las cifras del grafo enlazan a consultas; los modelos ML entregan supuestos, versión y validación. Exposición, saldo, ganancia esperada y ahorro no son intercambiables. Confianza heurística no significa probabilidad de éxito.

## Brand Commitments

Nombre de producto: Centinela. El [diseño histórico de la interfaz](docs/historico/disenos/2026-10-03-rediseno-ui-design.md) conserva la dirección visual anterior para futuras decisiones.

## Evidence on Hand

Kit sintético, consultas registradas, [replay de churn](docs/escenarios/churn/evaluacion-kit.json), informes de [pricing](docs/escenarios/pricing/README.md), validación de inventario guardada al entrenar y pruebas del repositorio. No hay testimonios, clientes reales, ROI comercial observado ni efecto causal demostrado de una intervención.

## Product Principles

1. Mostrar datos insuficientes y causas desconocidas cuando corresponda.
2. Permitir distinguir hechos, hipótesis, supuestos y consecuencias posibles.
3. Explicar qué cambia la acción y qué riesgo introduce.
4. Conservar aprobación humana y trazabilidad del flujo de alertas.
5. Evitar sumar exposiciones repetidas o confundir una recompra con recuperación atribuible.

## Accessibility & Inclusion

Para la futura interfaz, considera español de Colombia, fechas claras, pesos con separador de miles, severidad con texto, navegación por teclado, foco visible y diseño adaptable.
