# Estado del proyecto y pendientes

Revisión de la plataforma del 2026-12-16 sobre `feat/simu` en `477f712` con cambios locales. La [matriz de cumplimiento](reto/cumplimiento-kit.md) conserva la referencia del kit y los resultados históricos. [Autoridades y planes](arquitectura/roles-y-autoridad.md) define el alcance simulado.

## Demo de portafolio

El objetivo es mostrar cómo Centinel pasa de una alerta a una decisión en una distribuidora simulada. La [presentación interactiva](http://127.0.0.1:8010/?vista=evaluacion&seccion=tecnologia) comparte los seis escenarios con el [catálogo](../apps/simulador-web/README.md#cómo-orientarse). La investigación usa reglas locales y lectura de evidencia al corte. La comparación conserva la operación original.

Revisión visual del 2026-12-19 en Windows. El acceso **Cómo funciona** abre un ejemplo interactivo con la señal, la investigación, el responsable de la decisión y el resultado que se compara. El esquema técnico identifica el simulador en Python, el agente local y la interfaz en React y Three.js. El [recorrido de Chrome](../apps/simulador-web/recorrido.mjs) validó los enlaces y el retorno al escenario, la selección de hechos, el foco con teclado, el reintento y 18 comparaciones de planta. Todas las solicitudes HTTP observadas en ese recorrido se dirigieron al servidor local. Se revisaron pantallas de 320 a 1440 px y ampliación al 200 %. [Captura de la arquitectura](reto/arquitectura-demo.png).

El entorno no exponía npm en PATH. Los primeros intentos de compilación terminaron con código 1 por falta del comando y por una ruta incorrecta del ejecutable. Se usó npm 11.6.2 en una carpeta temporal y se mantuvo el lockfile del proyecto. `npm.cmd run build:simulador`, `npm.cmd run test:simulador` (22 de 22) y `npm.cmd run e2e:simulador` finalizaron con código 0. La suite de Python del simulador también finalizó con código 0 y 38 de 38 pruebas. Queda por observar con personas si pueden explicar qué decide Centinel y qué decide el usuario después de la primera visita.

Las capacidades de la API transaccional se documentan aparte. La conexión con proveedores de modelos, las integraciones empresariales y el despliegue en producción quedan fuera del alcance de la demo.

## Cobertura disponible

Churn, mora, descuentos, margen y quiebre de stock tienen detección automática, evidencia al corte, propuestas, decisión humana y ejecución sandbox. Margen vigila las alzas de costo con su plazo hábil de OPE-POL-007, los precios bajo la lista y la caída del margen por línea, y atribuye cada caída a una causa ya detectada con un puente contable para no duplicar expedientes. Churn usa la fórmula oficial por pedidos y conserva deterioro/cohortes como exploración. Hay planes combinados, ofertas con validación determinista, versiones, tareas con dependencias, seguimiento 7/30/60 y cierre explícito. Chat entrega evidencia por SSE y no dispone de herramientas de escritura. Configuración muestra reglas, responsables y autonomía fija en Propone.

Los recorridos activos se consultan por API y Swagger. Ventas bajo costo genera un informe al gerente y registra el acuse de revisión. El monitor de churn y cartera parte de la ejecución, mientras `/seguimientos` conserva contactos y observaciones. El cierre manual de alertas está limitado a churn y mora creciente.

Las políticas admiten catálogo o recuperación vectorial con embeddings locales y pgvector, con mapeo de los cuatro tipos financieros al módulo `mora`. Pricing e inventario conservan sus servicios analíticos; sus resultados también alimentan los escenarios de margen y quiebre.

## Cambios en el recorrido de decisión

- La [API 0.3.0](arquitectura/contratos-y-api.md) exige la versión revisada. Una decisión con `id_solicitud` admite reintentar tras perder la respuesta. El [control de vigencia](../backend/agentes/vigencia.py) relee la evidencia al decidir y al ejecutar. Sin una pausa del grafo no se puede aprobar. Si se agotan los intentos antes del efecto, se vuelve a analizar y se pide otra aprobación.
- El expediente agrupa alertas vinculadas, tareas, contactos y verificaciones. La [prueba de retención](../backend/tests/test_cumplimiento_kit.py) reúne deuda, disponibilidad insuficiente, oferta corregida y tareas de Cartera, Comercial y Compras. La aprobación conserva cada autoridad y los borradores se mantienen en sandbox. La bitácora conserva una copia independiente del estado inicial de cada tarea.
- [Cartera](modulos/cartera/README.md) descuenta abonos por factura y registra el fin de la señal tras un barrido completo. Una recaída abre un episodio relacionado. El detector y el monitor mantienen su propia función. Se actualizó el cálculo de variables de riesgo sin evaluar una mejora predictiva.
- [GPT y Claude](arquitectura/ia-y-consumo.md) comparten un selector explícito. JEV sigue siendo opcional. La investigación sobre la reproducción mantiene su identidad de solicitud y añade una huella del resultado. No hay escritura desde los agentes en la reproducción.

## Pendientes identificados

Los siguientes puntos corresponden al backend independiente y a posibles extensiones. La demostración de portafolio se verifica con el simulador local.

| Área | Pendiente concreto |
|---|---|
| Proveedores reales | Validar los nueve tipos registrados en el grafo, el selector de chat y el informe de bajo costo con sus proveedores; registrar fecha, modelo, resultado y costo |
| Kit y migraciones | Repetir la suite con la plantilla `centinela`, pgvector, datos y modelos locales. El PostgreSQL aislado cubre persistencia y consultas sintéticas |
| Infraestructura | Revalidar Compose completo y pgvector real; se corrigieron migraciones `02`/`03` y ubicación de la extensión `vector` después del merge documentado |
| Política financiera | Los umbrales del Vigía siguen definidos en código. La API exige vigencia de FIN-POL-004 y el replay histórico permite estudiar fechas anteriores |
| Evaluación comercial | Calibrar señales exploratorias y revisar falsos positivos/negativos con expertos; cumplimiento de fórmula no mide precisión |
| Producción | Validar autoridad organizacional, delegaciones, excepciones, separación de funciones, autenticación, integraciones y criterios económicos |
| Ampliaciones | Aprobación del plan mensual de inventario y fraccionamiento de pedidos |
| Quiebre de stock | Validar las probabilidades de JEV con proveedores reales; cotizaciones de proveedores alternos en lugar del costo estimado; lead time, capacidad y flete urgente reales |
| Margen | Validar con Comercial la lectura acumulada de PRECIO-001 y el criterio de explicación por residuo; elasticidad medida con experimentos de precio; vista de proveedor en `v_costos_historicos` |
| Operación a escala | Bus SSE entre procesos, recuperación de eventos perdidos y persistencia por agregados en lugar de instantánea global |

## Evidencia y límites

Revisión del simulador y la plataforma en `feat/simu` tras limpiar los comentarios. Pasaron 38 pruebas de Python del simulador, 22 pruebas web, la compilación y el recorrido de Chrome con 18 comparaciones. El contrato generado por FastAPI coincidió con `backend/openapi.json` y las 51 operaciones figuran en la guía. La suite general del backend terminó con 395 pruebas superadas, 67 omitidas y 138 advertencias. Las 11 pruebas de persistencia se ejecutaron aparte con PostgreSQL 17.12.

Docker Compose validó las configuraciones de la demo sin credenciales y de la plataforma con `.env.example`. En Windows, una copia local con los archivos previstos para la imagen compiló la web y devolvió HTTP 200 en el inicio, la consulta de lotes, el caso guiado y la evaluación de 48 semanas. La comprobación de la imagen con `docker compose -f compose.demo.yml build --check` terminó con código 1 porque el motor Docker no estaba disponible. El flujo de integración del simulador incluye el arranque del contenedor y las comprobaciones HTTP. Queda pendiente comprobarlo en un motor Docker.

Verificación de la demo y recuperación del 2026-12-20 en Windows, sobre `feat/simu` en `477f712` con cambios locales. En una copia limpia de los archivos del simulador, Node 24 y npm 10 completaron la instalación desde el lockfile, la compilación y las 22 pruebas web con código 0. La [comparación de stock](../README.md#un-pedido-dos-decisiones) y la [guía de recuperación](../README.md#recuperación-ante-fallos) se pueden consultar sin instalar servicios.

Con PostgreSQL 17.12 aislado y `TEST_APP_ADMIN_URL`, `uv run --frozen --python 3.12 pytest -q tests/test_persistencia_flujo_db.py` finalizó con código 0 y 11 pruebas superadas. La [prueba de contacto](../backend/tests/test_persistencia_flujo_db.py#L185) comprobó la reversión antes de confirmar, la reconstrucción de la aplicación tras perder una respuesta y una sola creación de la tarea al reintentar. La [prueba del grafo](../backend/tests/test_persistencia_flujo_db.py#L49) recuperó la pausa y la aprobación pendiente con respuestas de modelo simuladas. Se reconstruyeron los componentes de la aplicación con la misma base. La prueba no simula un corte eléctrico ni un fallo del servidor PostgreSQL.

Verificación en Windows con Python 3.12. Los comandos de backend se ejecutaron desde `backend`.

- `uv run --frozen --python 3.12 pytest -q --tb=short --disable-warnings` dio código 0 con 395 pruebas superadas, 67 omitidas y 138 advertencias. Las omisiones incluyen las pruebas de base externa que se detallan a continuación. Las [pruebas de decisión](../backend/tests/test_integridad_decision.py) cubren versiones, pagos antes y después de aprobar, reintentos y agotamiento de trabajos. El [recorrido de retención](../backend/tests/test_cumplimiento_kit.py) también comprueba que un pago o una variación de existencias visibles en origen invalidan la oferta aunque la caché conserve el corte anterior.
- En PostgreSQL 17 aislado, `uv run --frozen --python 3.12 pytest -q tests/test_persistencia_flujo_db.py` dio código 0 y 11 pruebas superadas, incluidas [conciliación de abonos y recaída](../backend/tests/test_persistencia_flujo_db.py) y recuperación de tareas tras reinicio. El entorno temporal se retiró. Al intentar la suite completa con esa conexión, `test_migraciones_db.py` falló con código 1 por `InvalidCatalogName` al faltar la plantilla `centinela`. La integración con el kit requiere esa plantilla y la extensión vectorial.
- Desde la raíz, `uv run --python 3.12 python -m unittest discover -s simulacion_operativa/pruebas -v` dio código 0 con 38 de 38. En una ejecución anterior la lectura del lago agotó el tiempo y la limpieza falló con `WinError 32` y código 1. La prueba ahora cierra los lectores antes de retirar la carpeta y permite hasta 90 segundos para cada lectura HTTP de lotes.
- La [prueba sintética](../backend/herramientas/evaluar_gpt.py) con Codex devolvió el saldo citado de 90.000 COP y la causa desconocida con `gpt-6.2-sol` (9,36 s) y `gpt-6.2-astra` (8,77 s). Es un caso por modelo. El [adaptador de Responses](../backend/tests/test_gpt.py) se probó con el SDK y transporte simulado. No había clave de API para validar el proveedor en vivo.
- El [flujo de integración continua](../.github/workflows/backend.yml) separa pruebas generales, persistencia PostgreSQL y regeneración de OpenAPI. Falta observar una ejecución en GitHub Actions.

Un eventual uso empresarial requeriría identidad verificada, permisos efectivos por acción, validación con el kit y mediciones de espera y latencia. La huella SQL cubre las consultas deterministas del cliente, incluidas sus métricas de concentración. El snapshot general aún invalida una propuesta ante cambios ajenos al expediente. Conviene medir esos conflictos antes de reducir el conjunto de datos incluido en la huella.

La [evaluación multisemilla](reto/evaluacion-kit.json) archiva el contraste de churn con un oráculo independiente en tres cortes y semillas 17/29; su mora es el detector de snapshot. El [replay SQL financiero](modulos/cartera/evaluacion-kit.json) evalúa kit y semillas 7/17/29/123. Los informes anteriores registran comprobaciones PostgreSQL y frontend. Esas evaluaciones históricas no se repitieron en esta revisión. Los comandos y la procedencia están en [cumplimiento](reto/cumplimiento-kit.md).

No existen resultados causales de retención, motivos de abandono ni historial completo de acuerdos/reclamos. Un ciclo anual no certifica estacionalidad. Cupo, cancelaciones y atributos de catálogo son fotos finales. La memoria de rechazos no reentrena modelos. Estas limitaciones deben seguir visibles en la demo y en cualquier ampliación.
