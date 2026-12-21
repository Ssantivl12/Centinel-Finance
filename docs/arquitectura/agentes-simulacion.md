# Agentes sobre la simulación operativa

En **Escenarios**, elige un problema, comprueba la entidad y la hora del hecho y pulsa **Investigar caso**. Centinel explica qué se sabía entonces y señala el rol responsable. **Ver en planta** lleva al momento de la señal. **Fuentes y pasos de Centinel** permite abrir la evidencia, comparar con la revisión fija y descargar el registro. Si el hecho admite una decisión, las opciones para [comparar alternativas](../../apps/simulador-web/README.md#de-la-señal-a-la-consecuencia) aparecen debajo del diagnóstico.

## Operación normal y operación asistida

**Comparar en planta** abre dos evoluciones sincronizadas. La persona decide tras consultar la evidencia. El [motor operativo](../../simulacion_operativa/intervencion.py) ejecuta la acción en una copia al llegar al hecho de origen, conserva el orden de las tareas simultáneas y vuelve a calcular sus consecuencias. La investigación y la corrida original siguen siendo de solo lectura. Consulta el [recorrido de las seis decisiones](../../apps/simulador-web/README.md#comparar-en-planta) y la [validación con nuevas semillas](../../apps/simulador-web/README.md#qué-mide-la-evaluación).

En **Planta**, selecciona **Operación normal** para seguir los hechos, o **Con Centinel** para sumar un diagnóstico al abrir una incidencia compatible. El selector conserva el reloj y el historial de la corrida. Los dos modos muestran las mismas resoluciones observadas. El diagnóstico distingue quién toma el relevo y cuándo estuvo disponible la evidencia. La comparación mide el apoyo a la revisión del operador, sin estimar un efecto sobre la operación.

[El seguimiento](../../simulacion_operativa/seguimiento.py) reconstruye cada caso con una identidad y los hechos que lo abren, actualizan o cierran. Arrastra pendientes de antes del período y conserva su historial. En la API, `seguimiento` acompaña a los eventos del replay. La vista se queda con los hitos que ya estaban disponibles a la hora del reloj. La bitácora por frente sigue mostrando los hechos del día.

| Situación | Qué deja en el seguimiento |
|---|---|
| Se informa un pago o Cartera verifica un pago con saldo | La factura sigue pendiente. Cuando Cartera verifica saldo cero, se resuelve la factura. |
| Un cliente paga con el despacho bloqueado | El bloqueo sigue pendiente hasta que Dirección Financiera registre el levantamiento. |
| Bodega recibe una parte de la orden | La orden sigue pendiente hasta recibir el saldo. Los reintentos de un pedido actualizan su mismo caso. |
| Comercial confirma el pedido o Logística registra la entrega | Se resuelve el pendiente correspondiente. Si la entrega fue tardía, el historial conserva la demora. |
| Vence una ventana sin confirmar o se factura una venta bajo costo | **Otros cierres** distingue el fin sin solución del impacto registrado. |

`GET /api/agentes/incidencia` recibe `incidencia`, `corte`, `revision` y los parámetros de la corrida. El servidor filtra los hitos disponibles en ese momento y busca un diagnóstico compatible con el tipo de caso. Para casos heredados incorpora sus propios hitos previos al período. La investigación cubre facturas, bloqueos, órdenes de reposición, pedidos pendientes de confirmación, ofertas y ventas bajo costo cuando tienen una señal compatible. La entrega y la posición de stock tienen seguimiento operativo.

## 1. Problema y criterios de éxito

Comercial, Cartera, Compras y Gerencia necesitan distinguir una señal de su posible causa y saber quién puede actuar. Por ejemplo, que un cliente deje de pedir abre una investigación. Si hay un pedido pendiente por stock, Comercial sigue teniendo que confirmar por qué ocurrió la pausa.

| Flujo | Cuándo se puede investigar | Qué entrega y quién toma el relevo |
|---|---|---|
| Cotizaciones | Una oferta sale por el canal externo sin autorización visible. Se muestran por separado su envío, aceptación, vencimiento o facturación. | Etapa observada y seguimiento correspondiente. Decide Supervisión Comercial. |
| Clientes que dejaron de pedir | Un corte diario muestra al menos cuatro solicitudes y una pausa de al menos dos días y el doble de su intervalo habitual. | Indicios financieros, de stock, de ambos o causa abierta. Decide Comercial. |
| Cartera | Vencimiento, cambio de tramo, pedido pendiente, bloqueo, pago verificado de una factura vencida o levantamiento. | Evento específico y siguiente paso. Cartera verifica y Dirección Financiera registra los levantamientos. |
| Faltantes de stock | Orden vencida, recepción parcial, llegada del saldo de una orden atrasada o pedido pendiente por stock. | Diferencia entre recibir, tener pendiente y confirmar un pedido. Intervienen Compras, Bodega y Logística. |
| Presión sobre el margen | Una factura usa un costo actualizado visible y todavía no se observa una actualización de lista para ese SKU. | Resultado de la venta luego de restar el costo. Comercial y Gerencia revisan la lista y el margen. |
| Ventas bajo costo | El neto de una factura es menor al costo unitario por la cantidad. | Pérdida calculada y acuse de revisión a cargo de Gerencia. |

El catálogo incluye todos los hechos detectados y permite filtrarlos por decisión, revisión o prioridad histórica. La [regla de prioridad](../../agentes_simulacion/prioridad.py) procesa los hechos en orden de disponibilidad. El seguimiento diario puede ser posterior a la primera señal. La investigación permanece anclada a la evidencia original y la prioridad se guarda aparte con su propio hecho y corte. Un flujo sin ejemplos sigue visible para que se pueda consultar su cobertura. El diagnóstico de clientes junta señales de Comercial, Cartera y Bodega. El recorrido manual de retención integrada conserva su [API y sus propias decisiones](../modulos/churn/simulacion-retencion-integrada.md). Pricing e inventario siguen como [servicios analíticos a petición](README.md#tres-patrones-de-módulo).

## 2. Diseño y autoridad

```mermaid
flowchart LR
    S["Simulador · directa o lotes"] --> R["Reproducción y corte"]
    R --> A["Adaptador de evidencia"]
    A --> D["Detectar caso"]
    D --> O["Elegir consulta de solo lectura"]
    O --> V["Validar entidad, corte y origen"]
    V -->|Hechos verificados| C["Recomendación y traza"]
    V -->|Fuente no verificable| F["Revisión fija"]
    F --> C
    C --> H["Rol responsable · decisión o acuse en su flujo"]
```

| Decisión | Motivo y consecuencia |
|---|---|
| Un adaptador `Evidencia` entre el simulador y el arnés | El adaptador normaliza exactamente la reproducción disponible para la planta. La lógica de investigación depende del contrato `Evidencia` y se puede probar con datos en memoria. |
| Una política de consulta acotada, con una variante fija de referencia | La política elige según la señal y lo que devuelve cada consulta. En fuga empieza por Cartera. Si hay un bloqueo vigente, entrega primero ese hallazgo. Si no lo hay, cruza con Bodega y distingue si hay uno o dos indicios. La pausa sigue siendo un indicio. Una factura bajo costo se calcula directamente. |
| Herramientas locales por capacidad | Las consultas `pedido`, `finanzas`, `abastecimiento` y `costo_y_lista` tienen alcance por pedido, factura, cliente, orden o SKU. Se usan claves exactas y evidencia estructurada. MCP aporta distribución y descubrimiento si varios clientes necesitan el catálogo. RAG aporta recuperación cuando la pregunta requiere buscar políticas o texto. Este recorrido usa llamadas locales y hechos por clave. |
| Cálculo, conclusión y verificación en código | La evidencia es estructurada y las recomendaciones forman un vocabulario cerrado. El código calcula cifras y comprueba cada referencia contra el corte. Un modelo de lenguaje, instrucciones de generación o un juez automático se justifican cuando mejoran una tarea medible, como explicar evidencia ambigua. La versión actual funciona sin credenciales ni llamadas a modelos. |
| Un único arnés, con verificación independiente de la selección | La política decide qué preguntar. El verificador comprueba identidad, tipo de registro, entidad, orden y disponibilidad. Un solo proceso facilita reproducir el caso y medir cuándo el paso adicional ayuda. |
| Estado de investigación efímero | La entrada y su revisión bastan para reconstruir una investigación. Cálculos y consultas son de solo lectura y acotados. Una decisión de negocio requiere su flujo propietario, con su autoridad, estado y evidencia. La vista registra a quién corresponde y el arreglo `efectos` queda vacío. |

**Tiempo observable.** Se conservan la hora en que ocurrió el hecho, la hora en que la fuente lo conoció y la hora en que llegó al consumidor. El corte usa disponibilidad y, dentro de un mismo lote, el orden de sus eventos. El explorador de casos puede mostrar momentos de toda la corrida. Al investigar uno, el arnés fija su instante histórico. La versión pública solo incluye hechos del período y el historial reciente de solicitudes de apertura. Cualquier vínculo previo al período que no figure en esa evidencia queda indeterminado.

## 3. Implementación y contratos

- [`casos.py`](../../agentes_simulacion/casos.py) detecta señales de lectura sobre los hechos. [`adaptador.py`](../../agentes_simulacion/adaptador.py) indexa sus relaciones por entidad. [`politica.py`](../../agentes_simulacion/politica.py) elige las consultas y formula el siguiente paso. [`servicio.py`](../../agentes_simulacion/servicio.py) controla presupuesto, verifica fuentes y arma el resultado.
- Hay hasta dos consultas locales por caso y hasta ocho hechos por consulta. Una herramienta que falla o devuelve evidencia fuera de alcance activa el respaldo con los hechos iniciales. En fuga, una búsqueda válida sin registros conserva la causa abierta.
- Los estados de la investigación son `requiere_decision`, `requiere_revision`, `causa_abierta` y `respaldo`. Indican cómo leer el resultado. El estado del negocio lo representan los hechos de la reproducción, como el levantamiento de Dirección Financiera.
- `huella_informe` distingue dos resultados de la misma investigación, por ejemplo el diagnóstico y una respuesta de respaldo. Excluye los tiempos de ejecución.
- La identidad del informe combina revisión de la corrida, caso, variante y versiones del contrato y la política. Repetir una consulta produce la misma identidad y evidencia, con sus propios tiempos medidos. La traza registra señal, consultas efectivas, verificación y dueño del siguiente paso. El servidor informa estado, duración, cantidad de consultas y prefijo de correlación en el log. El registro descargable incluye las referencias a los hechos utilizados.

| Petición GET | Datos que requiere o devuelve |
|---|---|
| `/api/lago` | Indica si hay una carpeta de lotes configurada y enumera las corridas disponibles. |
| `/api/simulacion` | Reproducción con `revision_agentes`, una huella SHA-256 del contenido. |
| `/api/agentes/casos` | Parámetros de la reproducción y `revision`. Devuelve flujos, hechos, criterio, prioridad cuando se alcanzó y modo habilitado. |
| `/api/agentes/evaluacion` | `muestra=base` para desarrollo y `muestra=reserva` para validación. Incluye revisiones, diagnósticos, controles de importes y señales por semana. |
| `/api/agentes/guia` | Caso independiente de Ferretería Norte. Admite `contexto` y una secuencia de `pasos` separados por comas. |
| `/api/agentes/decision` | Proyección de un `caso` de la corrida con su `revision`, `contexto` y `pasos`. |
| `/api/agentes/incidencia` | Requiere la revisión, la identidad `incidencia` y un `corte` con zona horaria dentro del período. Solo incluye hechos visibles a esa hora. |
| `/api/agentes/comparacion` | Generación directa, revisión, caso, contexto y una acción en `pasos`. Valida la elección al corte y devuelve la evolución alternativa sin escribir en el control. |
| `/api/agentes/investigacion` | Los mismos parámetros, `revision` y `caso` obtenido del catálogo. Usa `variante=fijo` para obtener la referencia. Devuelve resultado, estado de revisión y evidencia verificable. |

Si cambian los lotes después de cargar la corrida, el servicio responde `409` y la vista permite actualizarla. Un caso ajeno o inexistente responde `404`. Un entorno con investigaciones deshabilitadas responde `503` en los endpoints de agentes. La reproducción sigue disponible en ese modo.

## 4. Evaluación y mejora

```bash
python3 -m agentes_simulacion.evaluacion --repeticiones 3
python3 -m unittest discover -s simulacion_operativa/pruebas -v
npm run test:simulador
npm run build:simulador
```

La [evaluación del simulador](../../apps/simulador-web/README.md#qué-mide-la-evaluación) separa las 24 corridas de desarrollo de las 48 de validación. Compara la primera alerta y la primera prioridad por escenario, entidad y semana. Los controles de alcance y de importes se calculan sobre todas las investigaciones de cada muestra. Las [26 comprobaciones nuevas](../../agentes_simulacion/casos_revision_v2.json) amplían la rúbrica original a 42 casos de diagnóstico y evidencia. El campo `diagnosticos` incluye la ampliación. Los campos `fijo` y `adaptativo` de primer nivel conservan el conjunto inicial.

El [dataset v1](../../agentes_simulacion/casos_evaluacion_v1.json) fija 10 secuencias sintéticas y 16 resultados esperados. Compara las variantes con el mismo corte y exige resultado y fuentes esperadas. Los criterios de paso son cero efectos, cero evidencia fuera del alcance, respeto del presupuesto y todos los resultados y fuentes esperados en la variante adaptativa. Las pruebas reservadas con semillas 31 y 44 añaden variación de operación, comprueban los seis flujos y verifican que la reproducción queda idéntica. La API se prueba también con lotes reales del simulador, revisiones desactualizadas y desactivación.

Con tres repeticiones, la variante adaptativa acertó en **48 de 48** y la fija en **39 de 48**. La diferencia procede de tres escenarios de fuga que requieren Cartera, Bodega o ambas. La ejecución hizo 57 consultas locales en la variante adaptativa y cero en la fija. Ambas hicieron cero llamadas a modelos. Las repeticiones comprueban estabilidad y permiten medir p95 local del arnés, con el índice de herramientas en frío en la primera consulta. Quedan por medir la latencia HTTP bajo carga, el tiempo de revisión y la utilidad en operación real.

Para registrar una mejora, descarga la traza del caso, describe qué esperaba el revisor y reproduce el fallo con los hechos mínimos. La revisión humana clasifica si faltó un dato, se buscó en la entidad equivocada o se eligió un siguiente paso inadecuado. Añade el ejemplo y su criterio comprobable al corpus o usa `--dataset` para probar una variante. Tras corregirlo se repiten ambas rutas y la prueba con la fuente correspondiente. Los resultados exportados sirven para revisión manual. Si se incorporan respuestas generadas, calibra cualquier juez automático con casos revisados por personas antes de usar su puntuación como criterio.

## 5. Despliegue, observación y reversión

[La integración continua](../../.github/workflows/simulador.yml) ejecuta las pruebas, comprueba el arranque de la imagen de Docker y la guía por HTTP, publica el informe de evaluación y empaqueta el servidor y la web de la misma revisión para staging. También se puede ejecutar manualmente. El paquete se sirve desde su directorio raíz.

```bash
python3 -m simulacion_operativa.servidor --web apps/simulador-web/dist --agentes adaptativo
```

En staging, valida los seis flujos con datos sintéticos y compara fija y adaptativa. Si se abre un piloto, dirige una cohorte acotada a una instancia adaptativa y mantén otra en modo fijo. Revisa cuántas investigaciones llegan a respaldo, conflicto de revisión o causa abierta. Muestrea la evidencia y el siguiente paso por flujo y mide latencia HTTP p95 y tiempo hasta una revisión útil. Una infracción de alcance detiene el piloto. Si la consulta adaptativa falla repetidamente, reinicia con `--agentes fijo`. Si necesitas retirar la capacidad, usa `--agentes desactivado` y verifica que Planta y Escenarios siguen cargando.

El servicio se ejecuta localmente por defecto con datos sintéticos. Quedan por operar un staging persistente, un piloto canario y el monitoreo continuo. Para tráfico empresarial se requiere una identidad autenticada, autorización sobre la corrida y una política acordada de retención de registros. Las aprobaciones corresponden al flujo propietario. [Roles y autoridad de la plataforma](roles-y-autoridad.md)
