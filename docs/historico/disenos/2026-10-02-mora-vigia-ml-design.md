# Mora creciente de punta a punta · diseño

Fecha de diseño: 2026-10-02 · Estado: implementado y ampliado · Revisión documental: 2026-10-03, `main` (`908ef09`).

> Antecedente de diseño, con resultados de su implementación inicial. Los antiguos planes de implementación/orquestación se retiraron; las referencias actuales son [arquitectura](../../arquitectura/README.md), [mora/cartera](../../modulos/cartera/README.md), [consultas](../../modulos/cartera/consultas-y-politica.md) y [estado](../../estado-y-pendientes.md). Las cifras de calibración que siguen no son mediciones nuevas.

Cambios posteriores relevantes: persistencia PostgreSQL y cola opcionales; pantalla Cartera; cuatro tipos financieros registrados; `DetalleAlerta.verificaciones` para resultados y `/seguimientos` para contactos; monitor también para churn; replay SQL con kit y semillas 7/17/29/123. El Vigía financiero corre solo al avanzar y en el día final; `/simulacion/evaluar` ejecuta los otros detectores. Persisten límites de vigencia documental, pagos parciales, `data_version` en cartera y mapeo de los tipos nuevos a pgvector, descritos en las guías actuales.

## 1. Objetivo

Que la mora creciente recorra todo el sistema sin intervención técnica: al avanzar el reloj simulado el Vigía detecta al cliente, crea la alerta, el orquestador la analiza solo y el humano recibe la propuesta. El Analista y el Estratega (el "planificador") ya existen en `backend/agentes/`; esta iteración agrega el disparador, el detector y un modelo de ML cuya salida entra como evidencia.

**Éxito**

- Con el dataset oficial, el replay crea una sola alerta de tipo `mora_creciente`, para C0496; otros disparadores sí crean alertas de cartera de sus respectivos tipos.
- Con fuente y Claude disponibles, la alerta programa su análisis sin pulsar "Analizar"; la propuesta depende del resultado del grafo y su verificador.
- El Decision Package puede citar la probabilidad del modelo, y esa cifra pasa por el verificador como cualquier otra.

## 2. Alcance

**Dentro**: detector de mora en `backend/vigia/`, disparo desde `POST /simulacion/avanzar`, deduplicación por causa, análisis automático de las alertas de Bandeja, modelo de riesgo de mora como evidencia y ajuste del contexto del escenario.

**Fuera de la iteración inicial**: persistencia en Postgres (ya incorporada por la integración posterior), reentrenar con etiquetas de resultado y Kaggle Payment Date Dataset. Las dos últimas ampliaciones siguen fuera del flujo actual.

## 3. Decisiones

- **Detector por mediana sobre facturas maduras.** FIN-POL-004 sección 5 pide alertar si el tiempo de pago sube más de 50% frente al histórico. Comparar promedios mensuales cae en la trampa 3 del plan (sesgo de supervivencia: las facturas recientes de un cliente lento siguen abiertas). El detector compara la mediana de días de pago de las facturas del cliente emitidas entre 365 y 120 días antes del corte (línea base, solo pagadas) con la mediana de las facturas recientes "maduras": emitidas en los 30 días anteriores a `corte − 1,5 × base`. En esas facturas una factura abierta ya lleva al menos 1,5 veces la base, así que se cuenta con sus días transcurridos (cota inferior) y el sesgo desaparece. La mediana evita que una sola factura incobrable dispare la alerta. Se exige línea base de al menos 5 facturas y al menos 4 facturas recientes maduras.
  - Calibración en el dataset oficial, barrido semanal de 2025-12-01 a 2026-09-28: solo C0496, sin otros clientes. Avanzando el reloj día a día desde el 2026-07-01, la alerta aparece el 2026-07-09. Con promedio en vez de mediana y ventana de 45 días aparecían C0125 y C0263 en abril (un solo valor extremo con pocas facturas).
- **Umbrales en un solo lugar.** Factor de aumento, ventanas y mínimos de facturas viven en una configuración del módulo del Vigía, no repetidos dentro del SQL; el SQL los recibe como parámetros.
- **La alerta se arma con plantilla y consultas registradas.** Título, métricas e impacto salen de la consulta de detección y de `exposicion_cliente`, nunca del modelo. Impacto: saldo vencido del cliente (`en_riesgo`). Severidad por regla fija: crítica si la factura más atrasada supera 60 días o el cliente concentra más del 10% del vencido total; alta en otro caso.
- **Disparo en el reloj, de forma atómica.** El avance calcula el nuevo día, corre los detectores y solo entonces mueve el reloj y guarda las alertas. Si la base de datos falla, el reloj no avanza y la API responde 503 `datos_no_disponibles`. Con varios días de avance se detecta una vez, en el día final.
- **Una alerta por causa en cada simulación.** Si ya existe una alerta del mismo tipo y `clave_causa` (`cliente:C0496`), la detección no crea otra, aunque la anterior se haya rechazado: así un rechazo no se convierte en un aviso diario. El reinicio de la simulación limpia esta memoria.
- **Análisis automático solo para la Bandeja.** Las alertas nuevas de Bandeja cuyo tipo tiene agentes pasan a `en_analisis` y corren en segundo plano, igual que con el botón. Sin clave de Claude la alerta queda en `nueva` y el botón responde 503 como hoy.
- **Datos de ejemplo frente a datos vivos.** En la versión integrada, una fuente configurada inicia sin ejemplos; sin fuente, el almacén carga siete casos al corte final. Reiniciar con día descarta ejemplos posteriores. Un estado persistido puede restaurar otro corte. Los IDs `A-…` son secuenciales y no identifican siempre al mismo caso.
- **ML: regresión logística sobre los datos del kit, con etiqueta débil de política.** Pregunta que responde: probabilidad de que la próxima factura del cliente termine con más de 15 días de vencida (umbral desde el que FIN-POL-004 escala de recordatorio a llamada). Cada factura cuya etiqueta ya es observable al corte es un ejemplo de entrenamiento; sus variables se calculan solo con lo que se sabía el día de la factura (retraso promedio de los pagos de los últimos 90 días, retraso de los 90 a 365 días previos y su diferencia, vencido y abierto sobre cupo, días de la factura más atrasada, plazo). El modelo se entrena en cada análisis con datos hasta el corte, así respeta el reloj y no hay archivo de modelo que versionar. Se mide el AUC con validación temporal (últimos 60 días de ejemplos) y se reporta junto a la probabilidad.
  - Por qué logística y no un modelo más potente: los coeficientes dan el aporte de cada variable para este cliente, y eso es lo que el Analista puede explicar con cifras verificables.
  - Por qué los datos del kit y no Kaggle: no hay que descargar nada ni revisar licencias, y no hay desajuste de dominio que validar. Límite: con un solo dataset sintético, el modelo aprende el patrón del generador. Queda declarado en los supuestos.
  - Calibración en el dataset oficial: AUC de validación entre 0,80 y 0,91 según el corte; C0496 ocupa el puesto 212 de 500 al 2026-06-30 (todavía no hay deterioro visible), el 10 al 2026-07-31 y el 1 al 2026-09-30.
- **El ML es evidencia, no detector.** Su salida se registra como dos consultas (`riesgo_mora_ml` con probabilidad, puesto entre clientes, AUC y tamaño de entrenamiento; `factores_riesgo_ml` con valor y aporte de cada variable). La huella identifica la consulta de datos y la versión de las variables. No cambia el orden de la Bandeja ni crea alertas (plan, sección 13 y ADR-08).
- **El Estratega no cambia de estructura.** Sigue eligiendo dentro de las acciones que Python permite por tramo; recibe el análisis, que ahora puede citar el riesgo del modelo. Sube la versión del prompt porque cambia el contexto del escenario.

## 3b. Verificación de resultado (Outcome Monitor)

Agregada después del primer corte, a pedido del responsable del escenario.

- **Cuándo.** En cada avance del reloj, antes de moverlo, se revisa cada alerta `ejecutada` a los 7, 30 y 60 días simulados desde su ejecución (el Ejecutor registra el día simulado). Cada horizonte se revisa con los datos de su fecha exacta, aunque un solo avance cruce varios. Si la base falla, nada cambia y el avance responde 503, igual que el Vigía.
- **Criterio de mora: pagó y se normalizó.** Resuelta si el cliente pagó al menos el 90% de lo que tenía vencido el día de la ejecución y el detector ya no dispara. A los 60 días sin cumplirlo queda sin resolver; a los 7 y 30 queda en curso. Por qué no basta con pagar: con el dataset oficial, si la acción se ejecuta el 2026-07-09, C0496 paga el 100% de esas facturas a los 30 días pero su vencido sube de $ 24,5 M a $ 48,4 M y su mediana de pago de 46 a 58 días. Contarlo como resuelto premiaría una acción que no cambió el comportamiento.
- **Etiquetas de resultado.** Cada revisión guarda "pagó" o "no pagó" y si el problema sigue activo: son las etiquetas de resultado del diagrama general para entrenar más adelante. Hoy solo se guardan.
- **Trazabilidad.** Cada revisión cita `recuperacion_mora` y la detección a esa fecha; su frase se arma con plantilla. El campo inicial `seguimiento` pasó a llamarse `verificaciones` en `GET /alertas/{id}`. El Detalle lo muestra en "Qué pasó después", con pendientes y horizontes fuera del dataset visibles.
- **Límite conocido.** Los datos terminan el 2026-09-30: lo que se ejecute después del 2026-08-01 no llega al horizonte de 60 días y queda en curso.

## 3c. Los demás disparadores de cartera (FIN-POL-004)

Agregados después, a pedido del responsable: la tendencia no es el único caso de mora que define la política.

| Disparador | Regla | Tipo y destino |
|---|---|---|
| Vencido por tramo | Factura más atrasada con más de 15 días (umbral de `metricas.yaml`); sección 4 | `cartera_vencida`, Digest. Una alerta por cliente y tramo (16 a 30, 31 a 60, más de 60): entrar a un tramo más alto crea otra. Más de 60 días con vencido material (5 millones) va a la Bandeja con su propia clave: la política manda bloquear despachos y escalar, es una decisión |
| Sobre cupo | Saldo abierto mayor al cupo y más de 15 días vencido; sección 3 | `sobrecupo` (tipo nuevo, cambio compatible del contrato), Digest. Impacto: exceso sobre el cupo |
| Concentración | Más del 10% del vencido total y vencido material (5 millones); sección 5 | `concentracion_cartera`. Se suma a la alerta de tendencia abierta del cliente (sube a crítica, agrega la métrica y su consulta); si no hay, va a la Bandeja |

- **Por qué el tramo de 1 a 15 días no alerta.** Al 2026-07-09 hay 91 clientes ahí; es el recordatorio rutinario de la política y `metricas.yaml` fija el umbral en más de 15.
- **Por qué sobrecupo exige vencido.** Solo, marca entre 51 y 70 clientes: el cupo equivale a dos meses de compras y superarlo es común. Con vencido de más de 15 días quedan entre 12 y 17.
- **Supresión.** Si el cliente tiene una alerta de tendencia abierta, el vencido y el sobrecupo no van además al Digest (plan, sección 8). Lo que ya estaba en el Digest antes de la tendencia se queda: C0496 aparece el 2026-07-02 por vencido y sobrecupo y el 2026-07-09 por tendencia.
- **Un barrido por día.** Una consulta para todos los clientes; la fila de cada uno se registra como evidencia con su `cliente_id`, que da el mismo resultado que ejecutarla para ese cliente porque el filtro solo actúa en el SELECT final. Máximo 0,23 s por avance en el dataset oficial.
- **Análisis.** Los cuatro tipos comparten evidencia (tendencia, antigüedad, exposición y modelo), extractos y acciones por tramo; cambia el contexto del escenario. Bandeja se analiza sola; Digest solo con el botón Analizar, para no gastar tokens en casos rutinarios.
- **Verificación de resultado.** Mismo criterio para los cuatro: pagó al menos el 90% de lo vencido al ejecutar y el problema que disparó la alerta ya no está (tendencia, tramo de más de 15 días, sobrecupo o concentración).
- **Volumen en el dataset oficial**, del 2026-07-01 al 2026-09-30: 97 alertas de vencido y 43 de sobrecupo en el Digest (60 en el primer avance, por el atraso acumulado), una de tendencia en la Bandeja y la concentración de C0496 fusionada en ella el 2026-07-20.

## 4. Componentes

| Pieza | Ruta | Responsabilidad |
|---|---|---|
| Detector de mora | `backend/vigia/mora.py` | Consulta de detección con nombre, umbrales, construcción de la alerta |
| Vigía | `backend/vigia/__init__.py` | Corre los detectores para un corte y devuelve alertas con sus consultas |
| Riesgo de mora | `backend/agentes/riesgo_mora.py` | Historial de facturas al corte, variables, entrenamiento, validación y puntaje |
| Consultas de mora | `backend/agentes/consultas.py` | Suma las dos consultas del modelo a la evidencia |
| Escenario | `backend/agentes/escenarios.py` | Contexto que explica cómo leer la evidencia del modelo |
| Almacén | `backend/plataforma/almacen.py` | Avance atómico con alertas nuevas, deduplicación, reinicio que descarta ejemplos posteriores al día |
| API | `backend/plataforma/app.py` | Avance que dispara al Vigía, verifica resultados y lanza los análisis |
| Detectores de cartera | `backend/vigia/cartera.py` | Vencido por tramo, sobrecupo y concentración con un solo barrido diario |
| Outcome Monitor | `backend/vigia/resultados.py` | Revisiones a 7, 30 y 60 días, criterio por tipo y etiquetas de resultado |
| Detalle | `frontend/src/componentes/seguimiento.tsx` | Sección "Qué pasó después" con revisiones hechas y pendientes |

## 5. Errores

| Situación | Comportamiento |
|---|---|
| Base caída al avanzar | 503 `datos_no_disponibles`, reloj sin cambios, nada creado |
| Sin `DATABASE_URL` | No hay Vigía ni monitor financiero; con fuente CSV sí corren los otros barridos y el monitor de churn |
| Sin clave de Claude | Alertas creadas en `nueva`; el análisis se pide después |
| Muy pocos ejemplos o una sola clase para entrenar | El modelo no se entrena; la evidencia dice "sin modelo" con el motivo y el análisis sigue con el resto |

## 6. Pruebas

- Unitarias sin base: variables y entrenamiento con un historial sintético donde un cliente se deteriora (queda primero); sin ejemplos suficientes devuelve "sin modelo"; avance con Vigía falso crea la alerta, deduplica, lanza el análisis con el Claude falso y no mueve el reloj si el Vigía falla.
- Con base (marcador `db`): al 2026-09-30 y al 2026-07-13 el detector devuelve solo C0496; al 2026-06-30 no devuelve nada; el modelo ubica a C0496 primero al 2026-09-30 con AUC de validación mayor a 0,8.
