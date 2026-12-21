# Escenario: mora creciente

Revisión del 2026-10-03 contra `main` (`908ef09`). Cubre los cuatro tipos financieros: `mora_creciente`, `cartera_vencida`, `sobrecupo` y `concentracion_cartera`; sus decisiones son independientes de churn.

**Propósito.** Mostrar el deterioro del pago de un cliente con saldo y restricciones verificables, y proponer una acción permitida por FIN-POL-004. El caso financiero es independiente del expediente comercial de [churn](../churn/README.md). Una mora puede coincidir con menor actividad, pero su presencia no demuestra que causó la salida.

La [simulación de pedidos y Cartera](simulacion-pedidos.md) permite reproducir el paso a contado, el pago tardío y la observación del comportamiento posterior.

Documentos de esta carpeta: [replay del kit y semillas del generador](evaluacion-kit.json). La [guía de consultas, reglas y evidencia](consultas-y-politica.md) explica las fórmulas y el ejemplo `A-0001`. La [arquitectura general](../../arquitectura/README.md) sitúa este escenario en el flujo de agentes.

## Estado de implementación

Existe una alerta **de ejemplo** `A-0001` para C0496 en `backend/plataforma/datos_ejemplo.json`, producida por `backend/herramientas/generar_datos_ejemplo.py`. Con `DATABASE_URL`, `backend/agentes/consultas.py` calcula evidencia real al corte sobre las vistas PostgreSQL. El registro en `backend/agentes/escenarios.py` conecta esas consultas, la política y las alternativas de `backend/agentes/acciones.py` con el grafo general.

Con `DATABASE_URL`, el Vigía SQL (`backend/vigia/mora.py` y `backend/vigia/cartera.py`) crea alertas `A-…` al avanzar el reloj: tendencia de pago (`mora_creciente`, mediana reciente más de 50% sobre el histórico, sin sesgo de supervivencia), vencido por tramo (`cartera_vencida`), saldo sobre el cupo (`sobrecupo`) y concentración de más del 10% del vencido total (`concentracion_cartera`). Los casos que una alerta de tendencia ya cubre se suprimen o se fusionan en ella.

Triage: la tendencia va a la Bandeja; la concentración y el tramo de más de 60 días también, solo con vencido material (`UmbralesCartera.monto_material_cop`, 5 millones). Ese monto es calibración del equipo, no de FIN-POL-004: sin él, con poca cartera vencida total, clientes con menos de un millón pasaban del 10% como críticos. En el año del kit quedan 23 alertas con `bandeja = bandeja` y 254 en el Digest. Consulta las alertas que piden decisión en `GET /alertas?bandeja=bandeja`. `GET /cartera/control` devuelve el saldo por tramo, la acción de política y los clientes con algún disparador, con referencia a sus expedientes. Las alertas ejecutadas se verifican a 7, 30 y 60 días (`backend/vigia/resultados.py`) y exponen `verificaciones` en el detalle. El [diseño histórico](../../historico/disenos/2026-10-02-mora-vigia-ml-design.md) documenta el origen del monitor.

La evidencia de los agentes sale de SQL (detección por mediana, tendencia mensual, antigüedad, exposición y riesgo ML de `backend/agentes/riesgo_mora.py`). Sin base de datos, `backend/datos/mora.py` aporta tendencia/saldos desde CSV para un expediente ya existente; no calcula la misma mediana SQL ni el modelo de riesgo. `backend/vigia/mora_snapshot.py` conserva el detector OR de vencimiento >15 días, saldo >cupo o deterioro >50% para `herramientas/evaluar_kit.py`; no corre en la API.

`/simulacion/evaluar` no detecta cartera. `/simulacion/avanzar` consulta SQL una vez en su día final, aunque avance varios días; usa pasos de un día para reproducir fechas de primera detección. Sin `DATABASE_URL`, `/cartera/control` devuelve 503 y no hay detección ni verificación financiera. Los cuatro tipos financieros consultan el módulo `mora` en pgvector y conservan las reglas del catálogo.

## Recorrido

1. SQL reúne `deteccion_mora`, `tendencia_dias_pago`, `antiguedad_cartera`, `exposicion_cliente`, `riesgo_mora_ml` y, si hay modelo suficiente, `factores_riesgo_ml`. Las alertas de tramo/cupo/concentración añaden `estado_cartera`. Cada consulta conserva ID, corte y huella. La regresión logística se entrena durante el análisis con etiquetas observables y validación temporal; es evidencia, no disparador.
2. El Analista explica los hechos y etiqueta la causa según la evidencia. Un retraso creciente puede estar demostrado como patrón de pago; la razón comercial o financiera del retraso requiere investigación.
3. Python elige alternativas que encajan con el tramo actual: recordatorio, llamada/acuerdo, pedidos de contado, bloqueo con escalamiento o revisión de cupo. El Estratega redacta sobre ese catálogo y el verificador revisa sus cifras.
4. El paquete se detiene para decisión humana. El Ejecutor genera borrador de correo, tarea o condición comercial en sandbox; no modifica un ERP real.

## Qué, consecuencias y decisión

| Hecho | Consecuencia posible | Acción según evidencia y política | Riesgo de la acción |
|---|---|---|---|
| Más días de pago | Más caja inmovilizada y mayor exposición mientras persista | Revisar tendencia y facturas abiertas; contactar según tramo | Un contacto sin contexto puede tensar la relación; registrar respuesta |
| 1 a 15 días vencido | Saldo aún recuperable con gestión temprana | Recordatorio escrito, con copia al vendedor | Mensaje prematuro o saldo desactualizado; verificar al corte |
| 16 a 30 días | Exposición más antigua | Llamada y acuerdo de pago registrado | Acuerdo sin seguimiento puede no cobrarse |
| 31 a 60 días | Riesgo mayor al seguir vendiendo a crédito | Pedidos nuevos solo de contado | Puede reducir ventas; coordinar Comercial y Cartera |
| Más de 60 días | Riesgo de seguir despachando | Bloquear despachos y escalar a Dirección Financiera | Interrumpe suministro; requiere gestión responsable |
| Saldo abierto por encima del cupo | Puede aumentar la exposición sin autorización | Revisión independiente por Dirección Financiera | No se concede cupo nuevo por aprobar una alerta |

Los montos de las alternativas son saldos del tramo o exceso sobre cupo. No son cobros asegurados ni beneficios atribuibles. Los tramos aplican a **facturas abiertas**; se restan pagos parciales conocidos hasta el corte.

## Validación con el kit y el generador

`backend/herramientas/evaluar_mora.py` carga cada dataset en una base PostgreSQL desechable y evalúa el reloj día a día del 2025-10-01 al 2026-09-30 ([informe archivado](evaluacion-kit.json)). No llama modelos ni necesita sus claves; sí requiere conexión administrativa a PostgreSQL para crear las bases. En las semillas lee la etiqueta sembrada solo después de detectar. No se volvió a ejecutar durante esta revisión documental.

| Dataset | Cliente sembrado | Alerta de tendencia | Otras tendencias | Bandeja | Digest | Saldos frente al kit |
|---|---|---|---|---|---|---|
| Kit oficial | C0496 | 2026-07-09 | 0 | 23 | 254 | 0 diferencias en 414 clientes |
| Semilla 7 | C0083 | 2026-07-13 | 0 | 33 | 297 | 0 en 427 |
| Semilla 17 | C0351 | 2026-07-07 | 0 | 36 | 254 | 0 en 416 |
| Semilla 29 | C0073 | 2026-07-14 | 0 | 43 | 334 | 0 en 414 |
| Semilla 123 | C0423 | 2026-07-14 | 0 | 33 | 291 | 0 en 421 |

Lectura:

- **Tendencia.** En los cinco datasets el detector de tendencia marca solo al cliente sembrado, y siempre en la Bandeja. El generador sube sus días de pago de unos 30 a 38 (facturas de abril), 46 (mayo) y 56 (junio); mayo es el primer mes sobre el umbral de 50%. La alerta llega en julio porque el detector espera a que esas facturas maduren (1,5 veces su plazo habitual) para no premiar las recientes que aún no se pagan. Detectar antes exigiría contar facturas que todavía no pueden mostrar el retraso.
- **Saldos.** Saldo abierto, vencido y días de la factura más atrasada coinciden exactamente con `v_cartera_cliente`, la vista del propio kit, al 2026-09-30. Esa vista es un cálculo independiente del nuestro.
- **Concentración temprana.** En cuatro de los cinco datasets el cliente sembrado también recibe una alerta de concentración en noviembre de 2025, antes de la rampa: es el mayorista más grande y el vencido total de la empresa todavía es pequeño. Cumple FIN-POL-004 sección 5, pero no anticipa la mora sembrada.
- **Vencido, sobrecupo y escalamiento.** Son incumplimientos de política sobre datos sintéticos con impagos aleatorios del generador; no hay etiqueta para medir si son casos comercialmente relevantes. El replay informa su volumen, no su precisión.
- **Kit oficial y semilla 7.** El generador público con su semilla por defecto siembra a C0083, no a C0496: el dataset oficial no es esa salida del generador. Las semillas prueban que el detector no depende de los ID del kit.
- La evaluación multisemilla anterior de [la matriz del kit](../../reto/evaluacion-kit.json) midió el detector de snapshot (`vigia/mora_snapshot.py`), que marcaba entre 83 y 109 clientes por corte; no describe el Vigía que corre en la API.

Para repetirlo, con la base de Docker en marcha y un usuario que pueda crear bases:

```powershell
Set-Location backend
uv run python -m herramientas.evaluar_mora --kit ../data/Kit_Equipos --admin-url postgresql://centinela:<clave>@localhost:5432/postgres --semillas 7 17 29 123 --salida ../docs/modulos/cartera/evaluacion-kit.json
```

## Verificación y límites

El caso C0496 ilustra el kit al 2026-09-30: saldo vencido de **$48.647.744 COP**, **14,1%** del vencido total; saldo abierto **$89.461.493** frente a cupo **$79.000.000**. La tendencia de facturas ya pagadas sube de **29,9 días** (octubre de 2025) a **65,9 días** (julio de 2026). El máximo atraso de una factura abierta es **34 días**. Son referencias de la prueba SQL `backend/tests/test_consultas_db.py`, que requiere Postgres y se omite si no está disponible. El JSON de ejemplo está conciliado con 29,9 para octubre; no se presenta como una consulta nueva.

La tendencia mensual cuenta una vez cada factura liquidada al corte. El detector usa la mediana e incluye las facturas maduras aún abiertas como cota inferior. El riesgo descuenta los abonos conocidos en cada fecha. El monitor compara los cobros con el saldo pendiente de cada factura vencida al ejecutar. Una reversión puede reabrir deuda y un sobrepago no compensa otra factura.

El monitor exige ≥90% de recuperación y desaparición del disparador; a los 60 días sin cumplirlo queda `sin_resolver`. Las fechas posteriores al fin del kit no se revisan. La API permite cierre manual de `mora_creciente`, pero no de los otros tres tipos financieros.

El Vigía de la API comprueba la vigencia de FIN-POL-004. Tras un barrido completo sin la señal se conserva `fin_senal`. Su reaparición abre un episodio vinculado al anterior. La propuesta SQL lleva una huella de tendencia, detección, antigüedad y exposición del cliente. Se vuelve a leer al decidir y antes de ejecutar. El kit no aporta motivos del atraso, historial completo de acuerdos ni efecto causal de las intervenciones. Consulta los [pendientes actuales](../../estado-y-pendientes.md).
