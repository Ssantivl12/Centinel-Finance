# Contratos y API actuales

Fuente de verdad: [modelos Pydantic](../../backend/contratos) y [OpenAPI exportado](../../backend/openapi.json). API 0.3.0. La tabla cubre las 51 operaciones del esquema. Esta guía resume el comportamiento; los campos, valores por defecto y validaciones completos viven en el esquema.

## Contratos

| Archivo | Función |
|---|---|
| `alerta.py` | Tipos, estados, entidad, impacto, métricas, detector y episodio; Alerta 2.2 con `fin_senal`, `InformeGerente` opcional y tipo de impacto `perdida_realizada` |
| `consulta.py` | Evidencia registrada: consulta, corte, parámetros y resultados |
| `paquete.py` | Causa, afirmaciones, alternativas, recomendación, verificación, trazas, evaluación de beneficio opcional y decisión humana |
| `seguimiento.py` | Registro comercial, cierre, resultado de tareas y revisión de notificaciones |
| `cartera.py` | Control financiero al corte: tramos, clientes, disparadores y expedientes |
| `consumo.py` | Consumo desglosado por modelo y llamadas sin tarifa conocida |
| `chat.py` | Solicitud/respuesta de chat y configuración de demo |
| `oferta.py`, `ejecucion.py` | Oferta comercial validada y artefactos/ejecuciones sandbox |
| `pricing.py` | Solicitud de costo, curva, escenarios, confianza y resultado de simulación |
| `inventario.py` | Plan mensual de compras y `ControlAbastecimiento` (riesgo de quiebre del día) |
| `margen.py` | Control de margen: líneas con serie y explicación, revisiones de precio con plazo hábil, deriva y precios bajo la lista |
| `descuentos.py` | Control semanal PASA/NO PASA por vendedor según COM-POL-002 |
| `cotizaciones.py` | Versiones, autoridad y restricciones del flujo simulado de cotizaciones |
| `quiebre_simulado.py` | Reloj por corrida, recepciones, órdenes, asignaciones y compromisos del quiebre sintético |
| `api.py` | Simulación, detalle, lista, bitácora, error y `VerificacionResultado` desde la ejecución |

Fechas de negocio en ISO; horas de eventos con zona horaria. Moneda COP. Los contratos de alertas usan importes enteros donde lo declaran; pricing conserva decimales. No impongas una representación única a campos con semánticas diferentes.

## Endpoints de negocio

| Método | Ruta | Comportamiento |
|---|---|---|
| GET | `/simulacion` | Fecha actual y límites |
| POST | `/simulacion/avanzar` | `dias` entre 1 y 31; barridos de snapshot por día y Vigía SQL de cartera en el día final. El monitor revisa cada horizonte cruzado en su fecha exacta. Programa análisis de nuevas alertas de Bandeja. 503 `datos_no_disponibles` si el Vigía o la base fallan, con reversión del avance |
| POST | `/corte/actualizar` | Lleva el estado al último día con datos o, si ya está ahí, repite la detección: Vigía SQL de cartera, verificaciones vencidas y barridos de snapshot; analiza las alertas nuevas de Bandeja. 503 sin fuente. La API lo ejecuta también al arrancar si el estado está atrasado |
| POST | `/simulacion/evaluar` | Barrido de churn, descuentos, margen, quiebre y ventas bajo costo al corte actual; 503 sin fuente. La mora la detecta el Vigía SQL al avanzar |
| POST | `/ventas/evaluar` | Evalúa solo ventas bajo costo en la fuente al reloj actual; emite notificaciones y programa informes sin esperar al proveedor de IA. Idempotente si no cambian las ventas |
| POST | `/alertas/{alert_id}/revisada` | Gerencia da por recibida una notificación de venta bajo costo; usuario, rol, nota opcional y `informe_generado_en` obligatorio (409 si la versión cambió) |
| POST | `/simulacion/reiniciar` | `dia` opcional; reinicia estado de demo, no ejecuta barrido; con día inicial descarta las alertas de ejemplo posteriores |
| GET | `/alertas` | Filtros `estado`, `bandeja`, `tipo`, `severidad`; orden por importe e importe agregado con deduplicación de exposición |
| GET | `/alertas/{alert_id}` | Alerta, paquete si existe, consultas referenciadas, `ejecuciones` y `verificaciones` (resultado a 7, 30 y 60 días de la ejecución, para cartera y churn) |
| GET | `/alertas/{alert_id}/expediente` | Alerta de origen y relaciones directas en ambos sentidos, con detalle, pasos disponibles, seguimientos y eventos desde el último reinicio. La integridad se comprueba sobre toda la bitácora |
| POST | `/alertas/{alert_id}/analizar` | Respuesta 202 y análisis en segundo plano; solo escenarios registrados |
| POST | `/alertas/{alert_id}/decision` | Aprobar, editar o rechazar con `version_paquete` obligatoria e `id_solicitud` opcional |
| GET | `/alertas/{alert_id}/seguimientos` | Registros comerciales (contactos y observaciones); el resultado a 7, 30 y 60 días está en `verificaciones` del detalle |
| POST | `/alertas/{alert_id}/seguimientos` | Registro comercial de churn; respuesta 201 |
| GET | `/bitacora` | Filtro opcional `alert_id`, eventos y verificación de integridad |
| GET | `/eventos` | SSE del proceso de la API |
| POST | `/chat` | Asistente de solo lectura con historial de la conversación y respuesta SSE con evidencia. Un clasificador responde con un mensaje fijo los temas ajenos al negocio y los intentos de manipulación; El asistente elige entre buscar en las políticas (pgvector, o texto si no hay índice), el catálogo fijo de consultas, el resumen de alertas y los controles; toda cifra de la respuesta debe estar en lo consultado. Sin modelo disponible responde con el catálogo local (`modo: catalogo`) |
| GET | `/config` | Reglas, autoridades simuladas y autonomía Propone |
| GET | `/consumo-ia` | Llamadas, tokens y costo estimado por modelo. Consulta [qué incluye el cálculo](ia-y-consumo.md) |
| POST | `/alertas/{alert_id}/oferta` | Oferta validada y nueva versión de propuesta |
| POST | `/alertas/{alert_id}/tareas/{paso_id}` | Registrar realización o fallo con dependencias |
| POST | `/alertas/{alert_id}/cierre` | Cierra `estado_episodio` de `cliente_en_fuga` o `mora_creciente` con motivo y evidencia actual; no cambia por sí solo `estado` del flujo |
| GET | `/descuentos/control` | `semana_fin` opcional; PASA/NO PASA por vendedor en una semana cerrada al reloj, con enlace al expediente |
| POST | `/simulacion/cotizaciones/{cotizacion_id}/eventos` | Preparación, revisión, emisión, registro comercial, rectificación y tratamiento de compromisos en el simulador |
| GET | `/simulacion/cotizaciones/{cotizacion_id}` | Estado comercial, versión, evidencia, incidencias y restricción del vendedor |
| GET | `/simulacion/cotizaciones/vendedores/{vendedor_id}` | Semanas con incidencia confirmada y estado de la restricción |
| POST | `/simulacion/cotizaciones/vendedores/{vendedor_id}/levantar-restriccion` | El Supervisor registra el levantamiento de una restricción en reevaluación |
| POST | `/simulacion/churn/{escenario}/abrir` | Abre A, B o C al corte del reloj si la señal de cadencia se cumple. Admite una variante sintética por caso |
| GET | `/simulacion/churn/{escenario}` | Estado del episodio, evidencia fechada, versiones del plan y tareas |
| POST | `/simulacion/churn/{escenario}/eventos` | Investiga, aplica tareas y registra contactos o la decisión explícita de observar, retomar o cerrar el seguimiento. [Recorrido de diagnóstico](../modulos/churn/simulacion-diagnostico.md) |
| POST | `/simulacion/cartera/{caso_id}/abrir` | Abre un caso con factura, cupo e historial de pagos sintéticos |
| GET | `/simulacion/cartera/{caso_id}` | Devuelve el pedido, los intentos, la condición al reloj, el bloqueo aplicado y los episodios con sus avisos |
| GET | `/simulacion/cartera/{caso_id}/condicion` | Calcula la condición por `corte` y `conocido_en`. Usa el reloj como fecha de conocimiento por defecto |
| POST | `/simulacion/cartera/{caso_id}/eventos` | Prepara y confirma pedidos, registra evidencia financiera y tramita observación y levantamiento de bloqueo. [Recorrido de Cartera](../modulos/cartera/simulacion-pedidos.md) |
| POST | `/simulacion/quiebre/{caso_id}/abrir` | Abre una corrida al retrasarse la OC. Permite incluir una pérdida de ruta |
| GET | `/simulacion/quiebre/{caso_id}` | Devuelve evidencia, saldos por bodega, pedidos y compromisos al reloj de la corrida |
| POST | `/simulacion/quiebre/{caso_id}/avanzar` | Avanza el reloj local de la corrida y materializa los hechos operativos hasta ese instante |
| POST | `/simulacion/quiebre/{caso_id}/eventos` | Registra actuaciones por rol, incluidos escalamientos, decisiones de sobrecosto, asignaciones y acuerdos de entrega. [Recorrido operativo](../modulos/quiebre/simulacion-operativa.md) |
| POST | `/simulacion/retencion/{caso_id}/abrir` | Abre la corrida manual con una variante de ausencia, evidencia y plazos |
| GET | `/simulacion/retencion/{caso_id}` | Devuelve seguimiento, constancias, ofertas versionadas y estado operativo |
| POST | `/simulacion/retencion/{caso_id}/avanzar` | Avanza el reloj local e incorpora los hechos del guion conocidos hasta el corte |
| POST | `/simulacion/retencion/{caso_id}/eventos` | Registra observación, escalamiento, cotización, aceptación, confirmación y recompra |
| POST | `/simulacion/retencion/{caso_id}/abastecimiento/eventos` | Registra decisiones de sobrecosto, ruta, reprogramación, despacho y entrega. [Recorrido manual](../modulos/churn/simulacion-retencion-integrada.md) |
| GET | `/inventario/riesgo` | Control de abastecimiento al día simulado: cobertura, órdenes vencidas, quiebre proyectado y enlace al expediente; 503 sin kit de inventario |
| GET | `/cartera/control` | Control de cartera al día simulado: antigüedad por tramo, cupo, concentración, tendencia de pago y expedientes de cada cliente; 503 `sin_base` sin `DATABASE_URL` |
| GET | `/margen/control` | Control de margen al día simulado con enlace a los expedientes; 422 antes de la vigencia de OPE-POL-007, 503 sin fuente |
| POST | `/pricing/simular` | Costo nuevo, SKU y corte igual al reloj; registra evidencia y bitácora |
| GET | `/politicas` | `modulo` y `corte` obligatorios; fragmentos vigentes con metadatos, huella y texto para embeddings |
| GET | `/politicas/buscar` | Búsqueda vectorial por `modulo`, `corte` y `consulta`; `limite` 1–20 (8 por defecto), `similitud_minima` 0–1. Requiere modelo local e índice pgvector; 503 si no están disponibles |
| GET | `/inventario/modelo` | Metadatos del artefacto LightGBM |
| GET | `/inventario/plan` | `corte`, `meses` 1–6, `sku` y `bodega_id` opcionales; límite efectivo según modelo entrenado |

Swagger está en `/docs`; el esquema vivo en `/openapi.json`. `/chat` y `/config` los registra `plataforma/soporte.py`. No hay endpoint para modificar precios u órdenes reales. Inventario admite un corte explícito distinto del reloj; pricing no.

## Estados y decisiones

El flujo habitual es `nueva → en_analisis → propuesta → aprobada → ejecutada`. Un análisis puede terminar en `evidencia_insuficiente`; una propuesta puede rechazarse. `error → en_analisis` permite reintentar. Churn y los cuatro tipos de cartera tienen monitor automático hacia `resuelta` o `sin_resolver`; los demás escenarios no. Ventas bajo costo sigue su circuito de informe/revisión y cierra `estado_episodio`, sin recorrer el grafo.

Churn permite solicitar reanálisis desde propuesta, impide aprobar contexto obsoleto y registra cierre del episodio de ausencia por recompra. Editar una propuesta de churn aumenta `version_paquete` y conserva el estado de propuesta para aprobar después. Una compra aislada no cierra deterioro parcial.

La petición contiene usuario/rol declarados; no hay autenticación que los certifique. Un dictamen de muestra sin grafo pausado no demuestra una ejecución real del Ejecutor.

## Evidencia, errores y eventos

`DetalleAlerta.consultas` reúne evidencia de la alerta y del paquete. Pricing devuelve escenarios y `consulta_id`; no existe un endpoint genérico para consultar cualquier ID. Inventario expone validación y supuestos en su propio contrato.

La envoltura de error incluye `codigo`, `mensaje` y `detalle`. Se usan 404 para entidades ausentes, 409 para conflictos de estado/corte/modelo y 422 para validación o falta de evidencia utilizable. Falta de credenciales, configuración o artefactos tiene respuestas 503 explícitas; esto no garantiza que toda falla de infraestructura se convierta en 503.

SSE transmite creación/estado de alertas, pasos de agentes y registros de actividad según lo que emite el almacén. `POST /chat` tiene su propio flujo SSE (estado, respuesta, error y fin), con evidencia y sin operaciones de escritura. No hay recuperación de eventos perdidos ni difusión entre procesos.

Ventas bajo costo emite `notificacion` con `alert_id`, vendedor, fecha, pérdida del día, acumulado y gravedad; `informe_actualizado` al terminar la redacción y `notificacion_revisada` al acusar recibo. El informe permanece en el detalle aunque se pierda el aviso SSE. `total_en_riesgo_cop` excluye `perdida_realizada`: es pérdida facturada, no exposición futura. Los consumidores de Alerta 2.1 deben reconocer ese nuevo valor del enum.

Para migrar a la API 0.3.0, lee el detalle antes de decidir. Envía la `version_paquete` revisada para toda decisión y el instante `informe_generado_en` para el acuse de bajo costo. Omitirlos devuelve 422 y una versión distinta devuelve 409. Al editar o aprobar debe existir una pausa del orquestador. La aprobación conserva los parámetros guardados. Antes de la ejecución se vuelven a comprobar episodio, corte, política y huella de evidencia, incluida Cartera SQL. Ante un bloqueo, consulta el expediente y solicita otro análisis.

Si se pierde la respuesta a una decisión, repite el cuerpo original con el mismo `id_solicitud` enviado inicialmente. El servidor devuelve el estado actual de la alerta sin duplicar la orden. Reutilizar la clave con otro contenido para la misma alerta devuelve 409. `DetalleAlerta.ejecuciones` conserva los artefactos. El expediente agrupa las relaciones directas sin sumar exposiciones ni delegar la autoridad de un área a otra.

`GET /alertas/{alert_id}/seguimientos` devuelve `registros`. Las mediciones a 7/30/60 días desde la ejecución están en `verificaciones`, con resultados `en_curso`, `resuelta` o `sin_resolver`. El monitor genera revisiones hasta el fin del dataset, el 2026-09-30.

## Actualizar un contrato

1. Cambia el modelo Pydantic, considera su compatibilidad y comunica el cambio a consumidores. Versiona los contratos que exponen `version_schema`.
2. Desde `backend/`: `uv run --frozen --python 3.12 python -m plataforma.exportar_openapi`.
3. Ejecuta las pruebas de los endpoints y comprueba el contrato generado en `backend/openapi.json`.

Los modelos Pydantic definen el esquema que exporta OpenAPI.
