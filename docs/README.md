# Documentación de Centinela

Índice de la documentación técnica y funcional. El [README principal](../README.md) explica qué es Centinela y cómo ponerlo en marcha; aquí está el detalle, ordenado en cinco partes.

| Parte | Qué encuentras | Empieza por |
|---|---|---|
| [Arquitectura](arquitectura/README.md) | Lo que comparten todos los módulos: datos, agentes, plataforma, IA y contratos | [Visión general](arquitectura/README.md) |
| [Módulos](modulos/README.md) | Cada problema de negocio: reglas, evidencia, decisiones, resultados en el kit y límites | [Mapa de módulos](modulos/README.md) |
| Operación | Configurar, desplegar, entrenar, probar y diagnosticar | [Configuración](operacion/configuracion.md) |
| [Guías](guias/agregar-un-modulo.md) | Cómo extender el sistema | [Agregar un módulo](guias/agregar-un-modulo.md) |
| [Reto](reto/README.md) | Material del hackatón, cumplimiento del kit y demo | [Cumplimiento](reto/cumplimiento-kit.md) |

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
| [Plataforma](arquitectura/plataforma.md) | API, estado, persistencia, cola de trabajos, eventos en vivo y bitácora |
| [IA y consumo](arquitectura/ia-y-consumo.md) | Modelos de Claude y JEV, clientes, tarifas y panel de consumo |
| [Roles y autoridad](arquitectura/roles-y-autoridad.md) | Quién decide qué, planes combinados, versiones y límites de la autoridad |
| [Contratos y API](arquitectura/contratos-y-api.md) | Contratos Pydantic, endpoints, estados, errores y eventos |
| [Políticas](../knowledge/README.md) | Catálogo JSONL, vigencias, exportación y búsqueda vectorial |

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
| Asistente | [Guía](modulos/asistente/README.md) |
| Precios (módulo independiente) | [Guía](modulos/precios-independiente/README.md) |

## Operación

| Documento | Contenido |
|---|---|
| [Configuración](operacion/configuracion.md) | Todas las variables de entorno, agrupadas, con su efecto si faltan |
| [Docker](operacion/docker.md) | Servicios de Compose, scripts de base de datos, volúmenes y actualización |
| [Desarrollo local](operacion/configuracion.md#desarrollo-local-con-postgres) | API en la máquina, con base de Compose, base existente o CSV |
| [Modelos y artefactos](operacion/modelos-y-artefactos.md) | Entrenar pricing e inventario y preparar los embeddings de políticas |
| [Corte y replay](arquitectura/datos-y-corte.md) | Fecha de corte, actualización de datos y cómo reproducir fechas pasadas |
| [Pruebas](operacion/configuracion.md#comprobaciones) | Pruebas del backend y evaluaciones con el kit |
| [Diagnóstico](operacion/diagnostico.md) | Síntomas habituales y cómo resolverlos |

## Estado y antecedentes

- [Estado y pendientes](estado-y-pendientes.md): cobertura actual, trabajo pendiente y límites conocidos.
- [Histórico](historico/README.md): diseños y registros de integración anteriores, conservados como antecedente.

## Cómo mantener esta documentación

- Al cambiar un módulo, actualiza su guía en `modulos/` y, si cambia algo compartido, el documento de `arquitectura/` correspondiente.
- Los esquemas completos viven en Pydantic y OpenAPI. Aquí se describe el comportamiento; no copies esquemas a Markdown.
- Los resultados de evaluaciones indican corte, método y origen del informe JSON. Una cifra archivada no se presenta como ejecución nueva.
- Las rutas de código se escriben relativas a la raíz del repositorio.
