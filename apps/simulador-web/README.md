# Simulador operativo de Centinel

[Inicio rápido](../../README.md#probar-la-demostración) · [Presentar la demo](#decisiones-y-evaluación) · [Leer la planta](#controles-y-representación) · [Desarrollo](#desarrollo-local) · [Verificación](#verificación)

## Cómo orientarse

```text
Cómo funciona             Acceso directo a Tecnología desde cualquier vista
  └─ Escenario            Hecho → Investigación → Decisión → Comparación
Planta                    Reloj, incidencias, bitácoras y nueva corrida
  └─ Comparar en planta   Corrida → Señal → Decisión → Dos evoluciones
Escenarios                Seis problemas de negocio
  └─ En una página        Problema → Hecho → Diagnóstico → Decisión y resultado
     └─ Material de apoyo Ejemplo, otros momentos y escenarios relacionados
Caso guiado               Ferretería Norte → Alternativas y consecuencias
Evaluación                Pruebas del sistema | Tecnología | Mis decisiones
```

Para presentar el proyecto, abre [Cómo funciona Centinel](http://127.0.0.1:8010/?vista=evaluacion&seccion=tecnologia). Cambia el escenario para ver qué investiga Centinel, quién decide y qué resultado se compara. **Explorar este escenario** abre el problema elegido. **Probar el caso guiado** lleva a Ferretería Norte, un ejemplo independiente. Los roles pertenecen a la simulación.

El acceso **Cómo funciona** lleva a la misma página que **Evaluación → Tecnología**. Desde un escenario, **Cómo lo analiza Centinel** conserva el problema en la URL, por ejemplo [Mora y cartera](http://127.0.0.1:8010/?vista=evaluacion&seccion=tecnologia&flujo=mora). El esquema explica el tipo de problema. Para volver al hecho exacto de la investigación, usa Atrás.

## Decisiones y evaluación

Abre [Caso guiado](http://127.0.0.1:8010/?vista=decisiones). El caso guiado de **Ferretería Norte** adapta el [guion de retención](../../docs/modulos/churn/simulacion-retencion-integrada.md) en hasta tres decisiones. Funciona separado de la API transaccional y de la corrida de planta.

1. Pregunta qué necesita el cliente, autoriza la reposición urgente y ofrece el 5 % de contado. Las 20 unidades llegan a tiempo y quedan $20.000 COP de contribución después del sobrecosto.
2. Compara con trasladar las unidades desde B y ofrecer el mismo descuento. Si el cliente admite un día de espera, la contribución sube a $50.000 COP, pero la entrega pierde la fecha original.
3. Usa **Cambiar decisión** para pedir el 11 % con envío urgente. Cambia las condiciones a **Adversas**. La autorización llega tarde, el cliente no admite otra fecha y los $30.000 COP comprometidos siguen siendo un costo.
4. En **Evaluación → Mis decisiones** revisa las metas y vuelve a abrir una ruta. El registro guarda hasta 50 rutas distintas en memoria, filtradas por revisión, hasta recargar la página. Descárgalo para conservarlo.

![Comparación de plazos y contribución en Ferretería Norte](../../docs/reto/decisiones.png)

### De la señal a la consecuencia

Abre [Escenarios](http://127.0.0.1:8010/?vista=escenarios) y elige el problema que quieres explorar.

1. Lee cómo cambia la operación y qué causas podrían explicar el problema. Si ya conoces el flujo, **Ver el hecho seleccionado** salta al punto de investigación en la misma página.
2. Comprueba la entidad, la fecha, el responsable y si el hecho admite decisión. Para usar otra señal, pulsa **Cambiar hecho**. Filtrar la lista conserva la selección hasta que elijas una fila. **Ver en planta** sitúa el reloj en ese instante.
3. Pulsa **Investigar caso**. Debajo del hecho aparecen el diagnóstico y el siguiente paso. En **Fuentes y pasos de Centinel** puedes revisar los datos, comparar con la revisión fija y descargar la investigación.
4. Cuando el hecho admite una decisión, las opciones aparecen a continuación. Lee la meta, el supuesto y la regla del rol antes de elegir. El resultado compara tu ruta con otra. Para probar otro supuesto, cambia de **Base** a **Adversas**. Si el hecho solo admite revisión, puedes buscar otro con el filtro **Con decisión**.
5. En una corrida directa, **Comparar en planta** abre dos evoluciones con el mismo reloj y conserva el hecho elegido. Para probar otra corrida, escenario o señal, elige **Cambiar origen**. La corrida de referencia permanece intacta.

Al final de la página se agrupan el ejemplo ilustrativo, otros momentos de la corrida y los escenarios relacionados. Esos momentos pueden pertenecer a otras entidades u horas. Solo las fuentes del diagnóstico respaldan la investigación del hecho seleccionado.

La semana habitual del 23 de noviembre de 2026, siete días y semilla 7, contiene los seis flujos. Otras corridas pueden tener menos. **Cambiar hecho** permite consultar los hechos del período. La semana predeterminada contiene 104 hechos investigables y 55 admiten decisión. Los filtros separan los que solo admiten revisión, los que permiten decidir y los que alcanzaron prioridad durante el período. Una entidad puede tener varios hechos. La prioridad histórica se muestra con su hora propia. Al investigar se conserva la evidencia de la señal original.

| Flujo | Momento de decisión | Qué se compara |
|---|---|---|
| Fuga | Pausa de solicitudes | Esperar o contactar, necesidad confirmada y tiempo hasta revisar |
| Mora | Vencimiento o cambio de tramo | Momento de verificación, abono parcial y saldo conocido a 8 y 24 h |
| Stock | Orden vencida o recepción parcial | Unidades adelantadas, flete y hora de cierre |
| Descuento | Oferta enviada sin autorización visible | Retiro, reemisión o revisión especial, aceptación y valor unitario |
| Margen | Venta con costo actualizado | Neto de prueba, volumen y resultado de la próxima venta |
| Bajo costo | Pérdida facturada | Acuse inmediato o al cierre, con pérdida inalterada |

Cada caso usa la evidencia conocida al corte. La investigación selecciona consultas locales y verifica la entidad. La persona elige entre opciones del rol indicado. El [motor de proyecciones](../../simulacion_operativa/decisiones.py) calcula la cronología y los importes con reglas explícitas. Cambia **Base** por **Adversas** para comprobar la sensibilidad a un supuesto. Las comparaciones de cada pantalla conservan el mismo contexto y corte. Ninguna escribe en la planta o en un ERP. Las metas son criterios didácticos de cada escenario. No se suman importes de casos distintos ni se atribuye causalidad a una recompra.

### Comparar en planta

![Orden de campaña tras doce horas. La operación habitual espera 91 unidades y la segunda planta ya las recibió.](../../docs/reto/comparacion-planta.png)

En [Campaña](http://127.0.0.1:8010/?vista=comparar&ejemplo=campana&flujo=stock), elige **Autorizar envío urgente** y **Siguiente hito**. En la orden OC-001448 quedan 91 unidades tras la primera recepción. A las 12 horas, con el adelanto llegan 91 unidades por $54.600. Cambia a **Adversas** y vuelve a avanzar. Llegan 45 unidades por $27.000 y faltan 46. Avanza al final para comparar la hora de cierre. El gráfico conserva la trayectoria aunque ambos saldos lleguen a cero.

La corrida habitual, Campaña (semilla 11, intensidad 1,4) y [Alta intensidad](http://127.0.0.1:8010/?vista=comparar&ejemplo=presion&flujo=fuga) (semilla 23, intensidad 2) permiten seguir los seis problemas. Los dos ejemplos adicionales duran 14 días e incluyen todas las señales compatibles en el comparador. Cambiar de ejemplo conserva la corrida de la pantalla principal. Los lotes publicados se mantienen en modo de lectura. Para comparar se necesita el generador directo.

| Escenario | Qué seguir con el reloj |
|---|---|
| Fuga | Contacto, respuesta y solicitud. El pedido pasa por cotización, crédito, existencias y entrega. También puede haber solicitudes espontáneas. |
| Mora | El banco avisa según la corrida. Cartera puede revisar a los 15 minutos o a las 2 horas bajo carga. Vale la primera verificación y se conserva la autoridad de Dirección Financiera. |
| Stock | Se adelanta únicamente el saldo aún pendiente a las 12 horas. Si el proveedor llegó antes, se cancela el adelanto. |
| Descuentos | Suspensión de la versión inicial, rechazo o aceptación de la nueva oferta y facturación si avanza el pedido. |
| Margen | Neto mínimo en nuevas ofertas hasta revisar la lista. El gráfico suma el margen bruto de las ventas posteriores del producto, incluidas las ofertas anteriores que se facturan después. |
| Venta bajo costo | Tiempo al acuse de Gerencia. Se mantiene la pérdida registrada. |

Las proyecciones del escenario aíslan una hipótesis con plazos fijos. **Comparar en planta** mantiene la agenda operativa, incluida la llegada efectiva de pagos y mercancía. En cada comparación solo se interviene sobre una decisión. Los casos abiertos al terminar el período permanecen pendientes. El [motor de ramas](../../simulacion_operativa/intervencion.py) reutiliza el azar y los identificadores de las tareas equivalentes para evitar que una cancelación cambie la demanda de días posteriores. Las tareas adicionales usan una secuencia independiente.

### Qué mide la evaluación

[Desarrollo](http://127.0.0.1:8010/?vista=evaluacion) conserva las 24 semanas originales, incluidas seis de control. [Validación](http://127.0.0.1:8010/?vista=evaluacion&muestra=reserva) ejecuta otras 48 semanas con semillas 2001 a 2048, fechas de inicio de abril y mayo de 2027, dos perfiles, tres intensidades y doce controles. La primera consulta genera los hechos y el servidor reutiliza la muestra en memoria. En **Inspeccionar coincidencias** elige una semana y pulsa **Abrir señal en planta**. El enlace recupera la configuración de esa semana, la primera señal y su hora. Permite simular decisiones incluso para una alerta sin incidente en una semana de control. Si solo existe la perturbación y nunca hubo alerta, el registro conserva la omisión sin inventar un caso. Puedes descargar la evaluación completa.

| Muestra y método | Coincidencias | Sin coincidencia | Omisiones | Precisión | Sensibilidad |
|---|---:|---:|---:|---:|---:|
| Desarrollo · Primera señal | 73 | 401 | 19 | 15,4 % | 79,3 % |
| Desarrollo · Prioridad | 79 | 80 | 13 | 49,7 % | 85,9 % |
| Validación · Primera señal | 142 | 800 | 45 | 15,1 % | 75,9 % |
| Validación · Prioridad | 155 | 189 | 32 | 45,1 % | 82,9 % |

La [priorización](../../agentes_simulacion/prioridad.py) se ejecuta con hechos públicos. Las pausas requieren cuatro días y al menos 1,5 veces el intervalo máximo reciente. En el corte diario se revisan órdenes y facturas pendientes desde hace al menos un día. Un aviso de pago detiene el escalado de esa factura. Las recepciones parciales, los cambios de tramo y las señales de precios pasan de inmediato. Para mora se eligieron 24 h en desarrollo porque con 48 h se reconocían 2 de 12 perturbaciones y con 24 h se reconocían 8 de 12. En validación la precisión de mora queda en 8,0 % y la sensibilidad en 45,8 %.

La [evaluación](../../agentes_simulacion/validacion.py) cuenta el primer aviso de cada método por entidad, escenario y semana. Se compara con la primera aplicación de la perturbación. Un aviso previo suma una alerta sin coincidencia y una omisión. Al esperar se pueden reconocer incidentes más tarde. En validación hubo 169 avisos diferidos con mediana de 36,5 h desde la primera señal de esa entidad. El retraso puede incluir otros pedidos o facturas. Un vencimiento ordinario puede ser auténtico y quedar fuera de la referencia. Estos resultados pertenecen al mismo generador sintético y no permiten inferir precisión comercial.

Hay dos comprobaciones adicionales. Las 6.583 investigaciones automáticas de validación incluyen seguimientos de las mismas entidades. Se revisan fuentes, hora de corte, consultas y efectos. SQLite contrasta 1.028 resultados de margen y venta bajo costo contra precio, descuento, cantidad y costo. La calidad del diagnóstico se comprueba por separado en 42 casos con criterios explícitos, los 16 [originales](../../agentes_simulacion/casos_evaluacion_v1.json) y 26 [adicionales](../../agentes_simulacion/casos_revision_v2.json). El resultado de 42 sobre 42 en la vía adaptativa es una prueba de regresión con ejemplos conocidos. La vía fija cumple 26 sobre 42.

### Qué usa cada capacidad

[Cómo funciona](http://127.0.0.1:8010/?vista=evaluacion&seccion=tecnologia) presenta el simulador, el agente local y la interfaz. Expande **Ver los componentes y probar ejemplos** para seguir los siete componentes desde la generación de datos hasta la evaluación. La demo funciona sin claves y sin llamadas a modelos de lenguaje. La planta usa Python, reglas, [consultas acotadas](../../agentes_simulacion/servicio.py), plantillas y roles simulados. SQLite interviene solo en la evaluación. El [pronóstico mensual de inventario](../../backend/inventario/modelo.py), la [recuperación documental](../../backend/herramientas/politicas.py) y la [redacción con modelos](../../backend/agentes/roles.py) pertenecen al backend separado. El [backtest de inventario](../../docs/modulos/inventario/README.md) usa una referencia de 30 días. Sus métricas no son las de la planta.

[Mis decisiones](http://127.0.0.1:8010/?vista=evaluacion&seccion=rutas) agrupa las rutas que completaste en el caso guiado y en la corrida actual. Los indicadores de las pruebas del sistema proceden de secuencias etiquetadas distintas.

## Controles y representación

La planta ocupa toda el área inicial bajo la barra de navegación. El reloj, la cámara, las zonas y **Nueva corrida** están al pie del visor. El panel lateral **Actividad** muestra el estado al corte y las incidencias. Se puede ocultar y en pantallas estrechas empieza cerrado. Desplázate hacia abajo o elige **Ver bitácoras** para consultar los hechos por frente. Los enlaces del estado al corte llevan a la bitácora correspondiente.

- **Nueva corrida** cambia la fuente, el perfil, la fecha inicial y los días a reproducir. Para generación directa, la barra de intensidad escala las afectaciones habilitadas y la demanda de campaña. La duración de la campaña y las afectaciones usa el multiplicador estándar del simulador (`1×`).
- **Reloj** pausa, cambia la velocidad y permite retroceder o avanzar por hora y día. En lotes utiliza la hora de disponibilidad y el detalle conserva las tres fechas del hecho.
- **Vista de planta** enfoca bodegas, clasificación, recepción, patio de camiones o calle. **Recepción** abre un ángulo hacia las puertas traseras y retira la cubierta de la vista para mostrar la descarga. Arrastra para girar la cámara y usa los botones del visor para acercarla, alejarla o restablecerla.
- **Incidencias al corte** acumula los casos que siguen pendientes, incluidos los que empezaron antes del período, y separa las resoluciones de los impactos registrados y los cierres sin solución. Abre una fila para ver su historial y la evidencia. **Estado al corte** resume los cuatro frentes. **Bitácoras** conserva la actividad del día seleccionado.
- **Bitácoras por frente** separan Comercial, Bodega, Despacho y Cartera. Cada lista muestra los hechos más recientes del día y se puede expandir. Abre un hecho para ver sus datos y sus tres horas, o usa **Ver en planta** para enfocar su zona.
- **Operación normal / Con Centinel** cambia el modo en Planta. Con Centinel activo, el indicador verde aparece junto al título y al abrir una incidencia compatible se investiga con las fuentes disponibles a esa hora. Los dos modos comparten reloj y hechos. En **¿Qué cambia con Centinel?** puedes consultar la diferencia.
Si falla la carga, **Reintentar carga** aparece bajo la navegación. Puedes repetir la solicitud con la misma configuración o editarla desde **Nueva corrida**. Si había una corrida cargada, puedes seguir consultándola mientras reintentas.

### Cómo leer las maniobras

La iluminación y las maniobras se reconstruyen con el reloj, incluso al saltar a otro corte. Los camiones de recepción y despacho llegan desde la calle, retroceden hasta el muelle y regresan a la calle. La maniobra puede empezar cuando el hecho está disponible y el patio queda libre. El tráfico de calle circula por el carril contrario. En recepción, el camión espera la descarga antes de cerrar las puertas y avanzar. La luz ámbar indica que quedaron unidades pendientes.

Las maniobras representan parte de la carga de cada hecho. Los operarios esperan en sus puestos y los encargados manipulan una caja visible entre el camión, la mesa o la cinta durante las transferencias. Los montacargas levantan la paleta desde un apoyo, la dejan en el siguiente y retroceden con las horquillas libres. Las incidencias nuevas resaltan en la lista y provocan una sacudida breve. Con movimiento reducido, las posiciones se reconstruyen al corte y la cámara cambia de foco directamente. La bitácora sigue disponible sin WebGL.

El motor 3D se carga al entrar en Planta y encuadra la escena en el espacio visible entre la barra de controles y el panel lateral. La resolución se ajusta a la carga durante la reproducción y recupera el nivel de detalle al pausar. En pausa se redibuja al cambiar el corte, la cámara o el tamaño del visor. Fuera de pantalla, el reloj sigue avanzando y la planta retoma el corte actual al volver. Con un renderizador por software, la planta reutiliza la imagen y la profundidad de la arquitectura entre cambios de cámara o de luz y usa sombras de contacto.

### Probar una pausa o un bloqueo prolongado

La señal de fuga se estima por cliente al corte diario con al menos cuatro solicitudes. Señala una pausa de dos días o más que alcanza el doble del intervalo mediano reciente. Sirve para investigar la causa de la ausencia. La API entrega hasta seis fechas anteriores al inicio por cliente a partir de solicitudes ya disponibles. En una semana habitual pueden aparecer hitos iniciales como una factura vencida. Para observar un bloqueo prolongado, publica esta corrida y elige **28 de enero de 2027** como primer día con **12 días** de reproducción.

```bash
python3 -m simulacion_operativa generar \
  --inicio 2026-11-23 --corrida mora-prolongada --semilla 19 --dias 100 \
  --duracion 3 --intensidad 3 --via lago --lago data/simulacion/lago \
  --minutos-lote 15 --retraso-minutos 5
```

## Desarrollo local

Para ejecutar la web compilada y la API juntas, usa [Docker](../../README.md#con-docker) o [Python y npm](../../README.md#sin-docker). Para editar la interfaz con recarga automática, abre PowerShell en la raíz con Node 22.12 o posterior, npm, uv y Python 3.12.

```powershell
npm.cmd ci
uv run --python 3.12 python -m simulacion_operativa.servidor
```

En otra terminal:

```powershell
npm.cmd run dev:simulador
```

Abre la URL que indique Vite, normalmente http://127.0.0.1:5173. Vite envía las solicitudes de `/api` a `http://127.0.0.1:8010`. Si la API escucha en otra dirección, define `SIMULADOR_API` antes de iniciar Vite.

## Usar en el homelab

```bash
npm ci
npm run build:simulador
python3 -m simulacion_operativa.servidor --web apps/simulador-web/dist
```

La aplicación y la API quedan en http://127.0.0.1:8010. Para habilitar la fuente de lotes, agrega `--lago data/simulacion/lago` y publica una corrida con el [enrutador de la simulación](../../simulacion_operativa/README.md#entrada-directa-y-data-lake-local). Los recursos del frontend se sirven localmente.

## Rutas y API

Se mantienen los enlaces anteriores. `/` abre Planta, `?vista=escenarios#caso-fuga` muestra la explicación, `?vista=agentes&flujo=fuga` lleva al hecho y `?vista=decisiones&flujo=fuga` presenta el diagnóstico con las opciones en esa misma página. La ruta `?vista=decisiones` sin escenario corresponde a Ferretería Norte. La URL conserva el hecho y su revisión al investigar. Para cambiar de problema, usa **Todos los escenarios**. El nuevo escenario empieza con su propia selección. Un enlace a un hecho de otra revisión ofrece volver a los casos actuales.

La [guía de las rutas de solo lectura](../../docs/arquitectura/agentes-simulacion.md#3-implementación-y-contratos) detalla cómo obtener la corrida y su catálogo, investigar una incidencia y consultar las evaluaciones. La proyección de una corrida requiere sus parámetros, `revision` y `caso` del catálogo. Las dos proyecciones admiten `contexto=base|tension` y `pasos` separados por comas. La comparación recibe una acción válida del caso y devuelve la alternativa junto a la revisión original. El servidor reconstruye las decisiones en orden. Una ruta inválida devuelve 400, un caso ajeno 404, una revisión desactualizada 409 y los agentes desactivados 503.

## Verificación

Con el servicio activo en el puerto 8010 y Chrome instalado, ejecuta en otra terminal:

```powershell
uv run --python 3.12 python -m unittest discover -s simulacion_operativa/pruebas -v
npm.cmd run test:simulador
npm.cmd run e2e:simulador
```

El recorrido de navegador admite `CHROME_BIN` para elegir otro ejecutable compatible y `SIMULADOR_URL` para cambiar la dirección local. Comprueba los seis ejemplos de arquitectura, los enlaces directos y que las solicitudes HTTP del navegador permanezcan en el origen local. Recorre los seis problemas en tres corridas (18 recorridos), teclado, pantallas de 320 a 1440 px, registro y descarga, cambio de condiciones, retroceso, reintento y revisión obsoleta. La prueba automatizada verifica navegación y acciones. Queda por medir con personas si eligen el destino correcto en el primer intento, comprenden los resultados y completan el recorrido sin ayuda.
