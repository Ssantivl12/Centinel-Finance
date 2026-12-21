# Documentación de Centinel Finance

La [demo de portafolio](../README.md#probar-la-demostración) funciona con una operación sintética. La plataforma de la hackathon analiza el kit desde una API independiente. Empieza por el recorrido que quieras reproducir.

## Simulador de portafolio

| Tarea | Guía | Qué comprobar |
|---|---|---|
| Ver un caso sin instalar | [Un pedido, dos decisiones](../README.md#un-pedido-dos-decisiones) | Cuántas unidades siguen pendientes a las 12 horas y cuánto cuesta adelantarlas |
| Ejecutar la demo | [Con Docker](../README.md#con-docker) o [sin Docker](../README.md#sin-docker) | Abrir la comparación en el puerto 8010 sin kit ni credenciales |
| Presentar la demo | [Caso guiado](../apps/simulador-web/README.md#decisiones-y-evaluación) | Qué cambia al autorizar un sobrecosto o renegociar la entrega |
| Elegir un problema | [Seis escenarios](../apps/simulador-web/README.md#de-la-señal-a-la-consecuencia) | Qué sucedió, quién interviene y qué alternativas se pueden comparar |
| Explorar los hechos | [Controles de planta](../apps/simulador-web/README.md#controles-y-representación) | Qué sabía el equipo a la hora seleccionada |
| Reproducir la operación | [Generación y lotes](../simulacion_operativa/README.md) | Semilla, perfil y disponibilidad de los datos |
| Entender la selección de consultas | [Investigación y límites](arquitectura/agentes-simulacion.md) | Cómo se comprueban la entidad, la hora y las fuentes |
| Evaluar la investigación | [Método y pruebas](../apps/simulador-web/README.md#qué-mide-la-evaluación) | Qué miden los aciertos y por qué no prueban un impacto económico |

## Plataforma de la hackathon

[Recuperación ante fallos](../README.md#recuperación-ante-fallos) muestra cómo se recupera una aprobación pendiente y qué queda registrado al reintentar una solicitud tras perder la respuesta.

[Reglas por problema](#módulos) · [Flujos por API](#simulaciones-por-api) · [Arquitectura](#arquitectura-compartida) · [Instalación y pruebas](#operación) · [Material original](#estado-y-antecedentes)

## Módulos

| Módulo | Guía |
|---|---|
| Fuga de clientes (churn) | [Guía](modulos/churn/README.md) · [datos y reglas](modulos/churn/datos-y-reglas.md) · [alcance y límites](modulos/churn/alcance-y-limitaciones.md) |
| Mora y cartera | [Guía](modulos/cartera/README.md) · [consultas y política](modulos/cartera/consultas-y-politica.md) |
| Descuentos | [Guía](modulos/descuentos/README.md) |
| Ventas bajo costo | [Guía](modulos/ventas-bajo-costo/README.md) |
| Erosión del margen | [Guía](modulos/margen/README.md) |
| Quiebre de stock | [Guía](modulos/quiebre/README.md) |
| Pricing | [Guía](modulos/pricing/README.md) |
| Inventario | [Guía](modulos/inventario/README.md) |
| Asistente | [Código de consulta](../backend/agentes/asistente.py) · [pruebas](../backend/tests/test_asistente.py) |
| Precios (módulo independiente) | [Guía](modulos/precios-independiente/README.md) |

## Simulaciones por API

| Recorrido disponible | Qué se puede demostrar |
|---|---|
| [Cotizaciones y descuentos](modulos/descuentos/simulacion-cotizaciones.md) | Preparar y emitir, registrar un compromiso observado, confirmar reincidencia y levantar la revisión previa tras rectificar evidencia |
| [Diagnóstico de churn](modulos/churn/simulacion-diagnostico.md) | Obtener tres intervenciones ante la misma ausencia, revisar una tarea si llega evidencia tardía y recuperar el efecto ante un reintento |
| [Pedidos y Cartera](modulos/cartera/simulacion-pedidos.md) | Confirmar con la condición vigente, reconciliar un pago tardío y seguir la puntualidad después del saneamiento |
| [Operación de quiebre de stock](modulos/quiebre/simulacion-operativa.md) | Resolver una OC retrasada, escalar un sobrecosto y gestionar la pérdida de ruta con un pedido comprometido |
| [Retención integrada](modulos/churn/simulacion-retencion-integrada.md) | Decidir si observar o intervenir, coordinar plazos entre áreas y confirmar solo con una oferta aceptada y respaldo vigente |

Cada guía incluye flujogramas, pasos en Swagger y pruebas de referencia. Las [instrucciones del repositorio](../AGENTS.md) explican cómo acordar cambios a las decisiones de estas simulaciones.

## Arquitectura compartida

| Documento | Contenido |
|---|---|
| [Visión general](arquitectura/README.md) | Capas, flujo de una alerta, estados, mapa del código y decisiones de diseño |
| [Datos y corte](arquitectura/datos-y-corte.md) | Fuentes, modos PostgreSQL y CSV, fecha de corte, calidad de datos y significado de las cifras |
| [Agentes y decisiones](arquitectura/agentes-y-decisiones.md) | Grafo, roles, verificador, decisor, memoria de decisiones, aprobación, ejecución y seguimiento |
| [Plataforma](arquitectura/README.md#capas-y-código) | API, estado, persistencia, cola de trabajos, eventos en vivo y bitácora |
| [IA y consumo](arquitectura/ia-y-consumo.md) | GPT, Claude y JEV, configuración, prueba sintética y consumo |
| [Roles y autoridad](arquitectura/roles-y-autoridad.md) | Quién decide qué, planes combinados, versiones y límites de la autoridad |
| [Contratos y API](arquitectura/contratos-y-api.md) | Contratos Pydantic, endpoints, estados, errores y eventos |
| [Políticas](../knowledge/README.md) | Catálogo JSONL, vigencias, exportación y búsqueda vectorial |

## Operación

| Documento | Contenido |
|---|---|
| [Configuración](operacion/configuracion.md) | Todas las variables de entorno, agrupadas, con su efecto si faltan |
| [Docker](operacion/configuracion.md#docker-compose) | Servicios de Compose, scripts de base de datos, volúmenes y actualización |
| [Desarrollo local](operacion/configuracion.md#desarrollo-local-con-postgres) | API en la máquina, con base de Compose, base existente o CSV |
| [Modelos y artefactos](operacion/configuracion.md#recorrido-y-modelos) | Entrenar pricing e inventario y preparar los embeddings de políticas |
| [Corte y replay](arquitectura/datos-y-corte.md) | Fecha de corte, actualización de datos y cómo reproducir fechas pasadas |
| [Pruebas](operacion/configuracion.md#comprobaciones) | Pruebas del backend y evaluaciones con el kit |
| [Diagnóstico](operacion/configuracion.md#diagnóstico-habitual) | Síntomas habituales y cómo resolverlos |

## Estado y antecedentes

- [Reto original](reto/material-original.md), [cumplimiento del kit](reto/cumplimiento-kit.md) y [demo de cinco minutos de la plataforma](reto/demo-cinco-minutos.md).
- [Estado, verificaciones y pendientes](estado-y-pendientes.md), [diseños anteriores](historico/disenos/) y [registros de integración](historico/merges/).

## Cómo mantener esta documentación

Consulta [cómo agregar un módulo](guias/agregar-un-modulo.md) y [cómo diseñar un escenario](../GUIA_DE_ESCENARIOS.md) antes de ampliar los recorridos.

- Al cambiar un módulo, actualiza su guía en `modulos/` y, si cambia algo compartido, el documento de `arquitectura/` correspondiente.
- Los esquemas completos viven en Pydantic y OpenAPI. Aquí se describe el comportamiento; no copies esquemas a Markdown.
- Los resultados de evaluaciones indican corte, método y origen del informe JSON. Una cifra archivada no se presenta como ejecución nueva.
- Las rutas de código se escriben relativas a la raíz del repositorio.
