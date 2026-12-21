# Guía para diseñar y evaluar escenarios agénticos

Para probar los seis escenarios y el guion de Ferretería Norte, abre [Decisiones y evaluación](apps/simulador-web/README.md#decisiones-y-evaluación). La comparación mantiene fija la evidencia inicial y calcula los posibles desenlaces en ramas de solo lectura.

Empieza por una decisión de negocio y formula casos que permitan comprobar su resultado. La [simulación de cotizaciones](docs/modulos/descuentos/simulacion-cotizaciones.md) muestra cómo cambia el tratamiento cuando la cotización ya fue enviada o aceptada. La [simulación de diagnóstico de churn](docs/modulos/churn/simulacion-diagnostico.md) muestra cómo la evidencia de Cartera o Compras cambia el siguiente paso ante la misma señal.

Usa la simulación para fijar datos, controlar el reloj y provocar fallos. Ejecuta los escenarios por la API y comprueba el estado, el efecto y la bitácora. Construye un recorrido completo con pocos casos y amplía la cobertura a medida que surjan preguntas sobre el negocio o el agente.

El acuerdo explícito se exige solo para cambiar decisiones ya acordadas de las simulaciones nuevas. Explica antes qué cambiaría, por qué y con qué consecuencias para el recorrido y sus comprobaciones. El backend anterior se puede mantener, adaptar o sustituir por etapas dentro del alcance autorizado. [Instrucciones del repositorio](AGENTS.md)

## 1. Mapa del flujo y autoridad

Antes de elegir un escenario, identifica el disparador, el objetivo del usuario, los actores, la fuente de verdad y el final observable. Distingue al menos los flujos que **requieren una decisión**, los que **requieren un acuse de revisión** y los que **solo consultan o calculan**. Según el flujo, el resultado puede ser una tarea registrada, un informe marcado como revisado o una respuesta respaldada por evidencia. [Flujos, decisiones y seguimiento en Centinel](docs/arquitectura/agentes-y-decisiones.md)

- **Código y políticas.** Fijan cálculos, umbrales, permisos, transiciones y efectos. Una excepción de negocio debe tener condiciones expresas, una autoridad y un registro. Por ejemplo, una autorización de descuento sigue sujeta a los límites de stock y margen que correspondan. [Roles y autoridad](docs/arquitectura/roles-y-autoridad.md)
- **Agente.** Puede elegir consultas autorizadas, contrastar hipótesis y explicar alternativas dentro de límites de alcance, tiempo y llamadas. Define qué debe entregar al agotar el presupuesto, y qué evidencia permite concluir o deja la causa como desconocida. El catálogo y los permisos se comprueban en el código al ejecutar cada consulta. [Investigación de churn](backend/agentes/investigacion.py)
- **Persona autorizada.** Decide sobre una propuesta concreta y administra las excepciones de su competencia. Aprobar un plan, materializar un borrador, realizar un contacto y observar un resultado son eventos distintos. Cada uno necesita su propia evidencia en la bitácora. [Ejecución y resultados](docs/arquitectura/roles-y-autoridad.md#versiones-aprobación-y-resultados)

La primera implementación puede usar evidencia fija y una plantilla. Añade generación si mejora la explicación y selección adaptativa si algunas decisiones exigen buscar evidencia distinta según el caso. Conserva la versión simple como línea base. [Building effective AI agents](https://www.anthropic.com/research/building-effective-agents)

## 2. Selección y ficha de escenarios

Prioriza los casos según el **impacto de equivocarse**, la **frecuencia esperada** y la **incertidumbre que resuelven**. Para el primer recorrido, combina un caso habitual, un límite de regla, una excepción con autoridad definida, un caso ambiguo y un fallo recuperable. Si escribes un caso de umbral, prueba justo por debajo, en el límite y justo por encima. Considera vigencia, redondeo y calendario donde cambien la decisión.

Para cada caso identifica qué resultado es obligatorio, qué salidas son aceptables y qué sería una infracción. Una propuesta con causa desconocida puede ser correcta si propone un diagnóstico sustentado. En cambio, aprobar una versión obsoleta es un fallo aunque la explicación sea convincente.

### Plantilla reutilizable

~~~markdown
## ID y nombre del escenario

- **Objetivo y riesgo** — Qué decisión, garantía o duda sobre la autonomía cubre.
- **Dado** — Entidad, estado inicial, corte, datos y versión de política.
- **Cuando** — Evento o comando, actor y rol. Indica el punto preciso de fallo
  o el orden de los eventos si influye en el resultado.
- **Entonces** — Estado final, cambios esperados, registros y efectos prohibidos.
- **Evidencia esperada** — Fuente de verdad, referencias y hechos comprobables.
  Si hay varias respuestas válidas, describe sus criterios de aceptación.
- **Cómo se comprueba** — Regla o resultado verificable, rúbrica humana o ambos.
- **Reproducción** — Datos de prueba, reloj, semilla si aplica y respuestas
  configuradas de las dependencias. Incluye la versión del escenario.
~~~

### Ejemplo de vigencia con churn

**CHURN-AP-01 · Aprobación desde una pestaña desactualizada.** Una propuesta v2 está disponible para dos revisores. Una persona autorizada edita la propuesta y se guarda la v3. Desde la otra pestaña se intenta aprobar la v2 usando el punto de entrada habitual. Espera una respuesta de conflicto, v3 disponible para revisión, cero aprobaciones efectivas para v2 y cero artefactos de esa versión en el sandbox. Compruébalo en el estado y en los artefactos persistidos, además de la respuesta HTTP. Usa un caso separado para simular un cambio de datos **después** de aceptar la aprobación y **antes** de ejecutar. Ese caso prueba que la comprobación de vigencia también se aplica en el ejecutor. [API de decisión](backend/plataforma/app.py) · [Grafo de investigación y ejecución](backend/agentes/grafo.py)

## 3. Escenarios sugeridos para Centinel

Elige primero los que demuestren una garantía distinta. La tabla propone comportamientos a comprobar o diseñar en cada módulo, incluidos algunos que requieren ampliar la implementación actual.

| Área | Escenario propuesto | Resultado que conviene comprobar |
|---|---|---|
| **Churn** | Tres clientes tienen la misma ausencia. Uno tiene restricción financiera, otro un faltante y en el tercero el motivo sigue abierto. | La línea base ya prepara un siguiente paso distinto para cada caso. Una variante adaptativa deberá demostrar qué consulta adicional mejora el diagnóstico. [Simulación de churn](docs/modulos/churn/simulacion-diagnostico.md) |
| **Cartera** | Una factura pasa de 30 a 31 días vencidos mientras se prepara un pedido nuevo a crédito. | La simulación aplica el tramo al confirmar y conserva el historial cuando se verifica un pago. Tras sanear la mora, el expediente entra en observación. [Simulación de Cartera](docs/modulos/cartera/simulacion-pedidos.md) |
| **Descuentos** | El descuento efectivo queda justo en el tope, luego lo supera por un precio unitario inferior. Repite con una excepción vigente y con una vencida. | La política y el cálculo determinan el resultado semanal. La justificación del agente conserva los hechos y las medidas obligatorias. [Descuentos](docs/modulos/descuentos/README.md) |
| **Margen** | El mismo cambio de costo se refleja en una caída de margen y en ventas bajo costo. | El expediente atribuye la caída según evidencia y evita contar dos veces el mismo impacto. [Margen](docs/modulos/margen/README.md) |
| **Quiebre de stock** | Una OC se atrasa, llegan unidades a otra bodega y el alterno exige autorización antes del cierre. | Comparar la entrega a tiempo con el rechazo del sobrecosto y la pérdida de ruta. La recepción, la asignación y el compromiso tienen evidencia propia. [Simulación operativa](docs/modulos/quiebre/simulacion-operativa.md) |
| **Pricing** | El costo sube y ningún precio de la grilla cumple el margen mínimo y la ganancia objetivo a la vez. | La simulación devuelve inviabilidad, conserva sus supuestos y deja intacta la lista de precios. [Pricing](docs/modulos/pricing/README.md) |
| **Planificación de inventario** | Una orden está abierta al corte y su recepción aparece después. | El cálculo al corte mantiene la recepción futura fuera del stock disponible y muestra la orden pendiente. [Inventario](docs/modulos/inventario/README.md) |
| **Ventas bajo costo** | El redactor falla después de que se detecta una venta facturada bajo costo. | El resumen calculado queda disponible para marcar como revisado y el aviso conserva su evidencia. [Ventas bajo costo](docs/modulos/ventas-bajo-costo/README.md) |
| **Asistente** | Una consulta trae una nota que aparenta ordenar una aprobación, o una herramienta devuelve datos de otra entidad. | El asistente trata la nota como dato, respeta el alcance de la entidad y el flujo de decisión conserva su estado. [Arquitectura de agentes](docs/arquitectura/agentes-y-decisiones.md) |
| **Ejecución en sandbox** | Dos aprobaciones compiten, el trabajador se reinicia tras guardar un efecto o una respuesta llega tarde. | Cada operación lógica produce sus efectos una sola vez, y el resultado se puede reconstruir desde el estado y la bitácora. [Pruebas de persistencia](backend/tests/test_persistencia_flujo_db.py) |

## 4. Simulación, recuperación y Saga

Empieza con datos pequeños, un corte controlado y dependencias externas sustituibles. Proporciona al agente respuestas grabadas o configuradas cuando quieras comprobar reglas del flujo. Cuando la garantía dependa de concurrencia o persistencia, añade una prueba con el almacenamiento real en una base aislada. Si generas datos o secuencias, conserva la semilla y un caso mínimo que reproduzca cada fallo descubierto. La simulación de FoundationDB es una referencia para reproducir secuencias y fallos controlados, a una escala mayor que la que necesita este proyecto para empezar. [Simulation and Testing](https://apple.github.io/foundationdb/testing.html)

Para cada efecto importante, ensaya el fallo **antes de guardar**, **después de guardar y antes de responder** y **al reintentar o reanudar**. En los dos últimos casos, inspecciona la fuente de verdad. Un timeout puede significar que el efecto ya ocurrió. Si el servicio permite consultar el resultado o repetir con una clave de idempotencia, reutiliza la misma clave para la misma intención. Prueba también que la misma clave con parámetros incompatibles se rechaza. Cuando el resultado siga siendo incierto y repetir pueda duplicar el efecto, deriva el caso a reconciliación. [Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)

Usa una transacción para cambios que pueden confirmarse juntos. Plantea una **Saga orquestada** cuando existan efectos relevantes que se confirman por separado y el plan deba recuperarse de un fallo parcial. Como ejercicio, tras una aprobación se podría **reservar stock en un simulador y luego crear un borrador en un CRM simulado**. La reserva sería una extensión del sandbox actual. [Sagas, García-Molina y Salem](https://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf) · [Oferta actual](backend/plataforma/app.py)

| Inyección de fallo | Resultado esperado en el ejercicio de Saga |
|---|---|
| El borrador falla de forma definitiva después de confirmar la reserva. | Se libera la reserva y la compensación queda trazada. |
| Se pierde la respuesta al crear el borrador. | Se verifica si el borrador existe antes de decidir entre continuar, reintentar o compensar. |
| Se reinicia el proceso durante la liberación. | Se reanuda con la identidad de la misma compensación y se confirma que la reserva se liberó una sola vez. |
| La liberación no puede confirmarse tras agotar los intentos. | El caso queda pendiente de intervención con el efecto conocido y el motivo de escalamiento. |

## 5. Evaluación del agente y del sistema

**Pruebas deterministas.** Comprueba con código los estados, cálculos, permisos, trazas requeridas y efectos persistidos. Incluye una entrada duplicada, un comando de una versión obsoleta y un caso en el que el agente recomienda una acción prohibida. Usa estas garantías como condiciones de aceptación. Una mejora de latencia tiene valor una vez que se cumplen.

**Evaluaciones con modelos reales.** Compara los mismos expedientes en tres variantes. Usa una plantilla con evidencia fija, un modelo que explica la misma evidencia y un agente que puede pedir consultas adicionales. Mantén fijos datos, política y rúbrica. Ejecuta varias veces los casos ambiguos que puedan producir rutas distintas. Reserva ejemplos para comprobar generalización y registra tanto mejoras como regresiones por tipo de caso. [Evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices)

**Resultados y trazas.** Califica por separado si la búsqueda encontró las fuentes relevantes, si el agente fundamentó sus afirmaciones y si el flujo acabó en el estado correcto. Para criterios de juicio, define ejemplos de qué hace que un expediente esté listo para decidir. Si usas un juez automático, comprueba su acuerdo con una muestra revisada por personas. Conserva por corrida versiones de datos, política, modelo e instrucciones, referencias a las consultas y eventos de transición. Usa datos sintéticos o depurados para los ejemplos compartibles. [Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)

**Métricas de decisión.** Empieza con expedientes listos para revisión, afirmaciones sin sustento y minutos de revisión humana. Añade latencia p95, costo por expediente útil y tiempo de recuperación cuando tengas corridas suficientes. Reporta los recuentos junto a los porcentajes y revisa los casos críticos individualmente. Para demostrar impacto en retención o recuperación de cartera harían falta intervenciones observadas y un método para estimar su efecto. [Alcance de la señal de churn](docs/modulos/churn/alcance-y-limitaciones.md)

## 6. Orden de implementación sugerido

1. **Cotizaciones y diagnóstico de churn.** Usa los recorridos disponibles como referencia para etapas, autoridad y recuperación. El diagnóstico sintético fija qué evidencia interesa recibir de los demás flujos.
2. **Cartera.** El simulador disponible cubre el paso de 30 a 31 días, pagos tardíos y seguimiento del comportamiento de pago. Conserva la fecha efectiva, la fecha de registro y la evidencia sobre la condición de pago.
3. **Quiebre de stock.** La [simulación operativa](docs/modulos/quiebre/simulacion-operativa.md) ya reproduce las decisiones de Compras, Bodega, Logística, Comercial, Gerencia y Cliente ante una OC retrasada. Usa sus corridas como línea base para comparar la asistencia de Centinel.
4. **Retención integrada.** La [simulación manual](docs/modulos/churn/simulacion-retencion-integrada.md) coordina observación, evidencia financiera, cotización, asignación y entrega. Usa esas mismas corridas para comparar después la investigación fija y adaptativa, el retrabajo y el tiempo hasta decidir. Introduce una Saga cuando existan efectos confirmados por separado y una compensación verificable.

La ayuda inicial para correr los recorridos está en la [demo de cinco minutos](docs/reto/demo-cinco-minutos.md). Las [pruebas de flujo y persistencia](backend/tests/test_persistencia_flujo_db.py) sirven de base para ensayar interrupciones controladas.

Para generar una operación compartida con reloj continuo y llegadas variables, usa la [simulación operativa independiente](simulacion_operativa/README.md). Entrega los mismos hechos directamente o en lotes locales y mantiene la configuración de incidentes en el registro privado de evaluación.

En la [vista web del simulador](apps/simulador-web/README.md), abre **Escenarios** para consultar los momentos encontrados en la corrida. Puedes abrir la evidencia y saltar al corte en el que estuvo disponible. Para comparar los resultados de generación directa y lotes, conserva la semilla, el perfil y el período, y revisa cuánto cambia la disponibilidad de cada hecho.

En **Escenarios → Investigar**, elige un hecho de la corrida y compara la revisión fija con la adaptativa. **Decidir** permite explorar alternativas en los casos compatibles. [Arquitectura y evaluación](docs/arquitectura/agentes-simulacion.md)

En **Planta**, alterna **Operación normal** y **Con Centinel** en el mismo corte. **Incidencias al corte** conserva los pendientes al avanzar de día y enlaza la evidencia de cada resolución. [Comparación y reglas de cierre](docs/arquitectura/agentes-simulacion.md#operación-normal-y-operación-asistida)

## Notas y materiales de diseño

- **MemNotes, Agents.** *Learn/Develop philosophy* y *Learn Path* aportan la escalera de complejidad y los milestones, desde fundamentos y evaluación hasta operación, multiagente y valor de negocio. *Tips to Real Production AI/Agentic Systems* aporta la división de autoridad. Las notas de fundamentos, contexto, comparación y evaluaciones de componentes y de punta a punta orientan los criterios de prueba.
- **Granja de agentes.** La charla aporta contratos por rol, presupuesto, trazas de trayectoria, supervisión y contingencias.
- **Harness Engineering con Agentes de Copilot Studio.** La presentación de Adrian Villarroel aporta un mapa de instrucciones, contexto, estado, permisos, herramientas y flujos especializados que se puede aplicar con distintos proveedores.
