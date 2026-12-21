# Product

<!-- impeccable:product-schema 1 -->

El [simulador de portafolio](apps/simulador-web/README.md) presenta la operación de Distribuidora Andina y sus decisiones. La [plataforma del kit](docs/README.md#plataforma-de-la-hackathon) expone expedientes y procesos de aprobación por API.

## Platform

Web de simulación y API HTTP de la plataforma documentada en OpenAPI.

## Stack

La demo combina React, Vite y Three.js con un servidor local en Python. La investigación utiliza consultas acotadas sobre hechos sintéticos. La plataforma del kit usa FastAPI, Pydantic, LangGraph y PostgreSQL con pgvector. Pricing usa CatBoost, inventario LightGBM y cartera una regresión logística como evidencia de riesgo. Las políticas se consumen desde un catálogo JSONL por módulo y vigencia, con recuperación opcional mediante embeddings locales y pgvector.

## Users

- Quien visita el portafolio puede empezar con Ferretería Norte, investigar uno de los seis problemas o revisar las pruebas del sistema.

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

La web muestra cuatro destinos y un acceso directo a **Cómo funciona**. Este acceso abre la explicación de la arquitectura con ejemplos de los seis escenarios. El portafolio usa reglas locales y datos sintéticos. Planta reproduce la operación. En Escenarios, cada problema reúne en una página el hecho, la investigación y las decisiones disponibles con sus consecuencias. Caso guiado presenta un guion independiente. Evaluación separa las pruebas técnicas de los resultados de la sesión. Las proyecciones no modifican la corrida.

El kit contiene datos sintéticos del 2025-10-01 al 2026-09-30, en COP. La plataforma puede recuperar otro corte desde el estado persistido. El simulador operativo tiene su propio calendario.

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

El simulador usa el nombre Centinel, superficies oscuras, acentos ámbar, Inter y Barlow Condensed. La solución original conserva el nombre Centinela y su [diseño histórico](docs/historico/disenos/2026-10-03-rediseno-ui-design.md).

## Evidence on Hand

Kit sintético, consultas registradas, [replay de churn](docs/modulos/churn/evaluacion-kit.json), informes de [pricing](docs/modulos/pricing/README.md), validación de inventario guardada al entrenar y pruebas del repositorio. No hay testimonios, clientes reales, ROI comercial observado ni efecto causal demostrado de una intervención.

## Product Principles

1. Mostrar datos insuficientes y causas desconocidas cuando corresponda.
2. Permitir distinguir hechos, hipótesis, supuestos y consecuencias posibles.
3. Explicar qué cambia la acción y qué riesgo introduce.
4. Conservar aprobación humana y trazabilidad del flujo de alertas.
5. Evitar sumar exposiciones repetidas o confundir una recompra con recuperación atribuible.

## Accessibility & Inclusion

La interfaz debe usar español de Colombia, fechas claras, pesos con separador de miles, severidad con texto, navegación por teclado, foco visible y diseño adaptable.
