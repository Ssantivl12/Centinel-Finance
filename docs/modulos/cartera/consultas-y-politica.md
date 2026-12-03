# Consultas, política y trazabilidad de mora

Revisión del 2026-10-03. Véase también [datos y políticas generales](../../datos-y-politicas.md).

## Fuente de verdad

El kit aporta `facturas`, `pagos` y `clientes`. `infra/db/02_vistas_agentes.sql` publica `v_facturas`, `v_pagos` y `v_clientes_credito` sin nombres personales. Los módulos de consultas/Vigía ejecutan SQL fijo con `cliente_id` y `corte`; el modelo no construye SQL. FIN-POL-004 se consume desde el [catálogo JSONL](../../../knowledge/README.md), con PDF en `knowledge/Originals/`, y `agentes/politicas.py` la adapta al grafo.

| Consulta | Cómo calcula y para qué sirve | Precaución |
|---|---|---|
| `deteccion_mora` | Mediana histórica de facturas pagadas emitidas de 365 a 120 días antes del corte; compara con 30 días de facturas recientes maduras, emitidas hasta `corte − ceil(1,5 × mediana histórica)` | Mínimo 5 facturas base y 4 recientes; abiertas sin pago cuentan con días transcurridos. Detecta si mediana reciente >1,5 veces base, no por promedio mensual. |
| `tendencia_dias_pago` | Media por mes de factura de días entre factura y pagos observados hasta el corte, con conteo de facturas pagadas | `JOIN` con pagos; facturas aún abiertas no entran y varios pagos de una factura pueden generar varias filas. No es un modelo de predicción. |
| `antiguedad_cartera` | Resta pagos acumulados por factura al corte, conserva saldos positivos y agrupa en al día, 1–15, 16–30, 31–60 y más de 60 días | Un saldo pertenece a un tramo según su vencimiento al corte, no según una fecha futura. |
| `exposicion_cliente` | Suma saldo abierto y vencido, compara con cupo, calcula días de la factura abierta más atrasada y porcentaje del vencido total | El porcentaje usa el vencido total de la cartera visible al corte. El cupo es atributo del catálogo, sin historial de revisiones. |
| `estado_cartera` | Disparadores de vencido por tramo, exceso de cupo y concentración para todos los clientes | Sobrecupo exige además >15 días vencido; concentración y escalamiento material usan 5 millones como calibración del equipo. |
| `riesgo_mora_ml`, `factores_riesgo_ml` | Regresión logística: próxima factura con >15 días vencida; probabilidad, puesto, AUC temporal, tamaño de entrenamiento y aportes de variables | Se entrena al analizar, no dispara alertas. Con evidencia insuficiente devuelve `sin_modelo`; no existe un artefacto previo obligatorio. |

FIN-POL-004 sección 5 describe aumento >50% frente al histórico **o** concentración >10% del vencido. El Vigía de `vigia/mora.py` y `vigia/cartera.py` ya aplica disparadores al avanzar y crea IDs `A-…`. Su triage distingue Bandeja/Digest y fusiona o suprime casos cubiertos por una tendencia. `/cartera/control` los presenta al reloj actual. `A-0001` solo identifica de forma estable al ejemplo cuando se arranca sin fuente.

Los umbrales SQL están en las dataclasses del Vigía y no se cargan por vigencia desde JSONL. Por eso el detector opera también antes del 2026-01-01, aunque no hay política documental anterior. La media mensual es contexto descriptivo y no la regla de detección vigente. `mora_snapshot.py` implementa otra regla para evaluaciones fuera de línea y no crea alertas en la API.

## Acciones permitidas

`backend/agentes/acciones.py` selecciona el tramo más alto con saldo, puede agregar revisión de cupo cuando el abierto lo supera y ofrece como máximo tres alternativas. FIN-POL-004 define:

| Antigüedad / condición | Acción | Responsable |
|---|---|---|
| 1–15 días vencido | Recordatorio por escrito con copia al vendedor | Analista de cartera |
| 16–30 días | Llamada y acuerdo de pago registrado; avisar al vendedor | Analista de cartera y vendedor |
| 31–60 días | Pedidos nuevos solo de contado | Jefe de cartera |
| Más de 60 días | Bloqueo de despachos y escalamiento | Dirección Financiera |
| Saldo abierto sobre cupo | Revisar cupo; ningún pedido debe rebasarlo sin aprobación financiera | Dirección Financiera |

El `impacto_esperado.monto_cop` que produce el catálogo representa el **saldo del tramo** o el **exceso de cupo**. Es importe expuesto, no estimación de cuánto cobrará la acción. La aprobación humana crea artefactos de sandbox; una revisión de cupo no otorga por sí misma una excepción.

## Diseño del simulador de pedidos y Cartera

La [simulación de pedidos y Cartera](simulacion-pedidos.md) implementa la confirmación de pedidos sintéticos al cambiar el tramo de mora. Documenta el cálculo con pagos tardíos, el bloqueo aplicado y el seguimiento de pagos después del saneamiento.

## Ejemplo verificable: C0496

Al corte 2026-09-30, `backend/tests/test_consultas_db.py` fija los siguientes valores de referencia. Requiere Postgres con el kit cargado para ejecutarse; el mismo expediente precargado se encuentra en `backend/plataforma/datos_ejemplo.json`.

| Medida | Valor |
|---|---:|
| Días de pago del mes de octubre 2025 | 29,9 |
| Días de pago del mes de julio 2026 | 65,9 |
| Saldo vencido | $48.647.744 COP |
| Porcentaje del vencido total | 14,1% |
| Saldo abierto | $89.461.493 COP |
| Cupo | $79.000.000 COP |
| Saldo abierto en tramo 31–60 días | $13.929.947 COP |
| Días de atraso máximo en factura abierta | 34 |

La referencia SQL y el JSON de muestra coinciden en 29,9 días para octubre de 2025. Las pruebas con PostgreSQL 18 están registradas en una revisión anterior; no se repitieron durante esta actualización documental. Una prueba omitida por falta de conexión no verifica el valor en esa ejecución.

En el paquete de ejemplo se propone pasar nuevos pedidos a contado, junto con alternativas de gestión. El hecho medido es el deterioro del pago y su saldo; los motivos del cliente permanecen desconocidos. Si el mismo cliente figura en churn, cada expediente conserva su propio estado, responsables y aprobación.

## Cómo probar

```powershell
cd backend
uv run pytest tests/test_consultas.py tests/test_acciones.py tests/test_grafo.py tests/test_riesgo_mora.py
uv run --env-file ../.env pytest tests/test_consultas_db.py tests/test_vigia_db.py -q
```

Usa un `.env` de pruebas, sin la `APP_DATABASE_URL` del estado de demo que quieras conservar; las fixtures reinician el almacén. Las pruebas `db` se omiten si falta conexión. Para reproducir tendencia en vivo, reinicia el reloj en 2026-07-01, avanza de a un día hasta 2026-07-09 con PostgreSQL y busca `mora_creciente` de C0496 en los IDs `A-…`. `/simulacion/evaluar` no ejecuta el Vigía SQL. La [demo integrada](../../demo-cinco-minutos.md) distingue modelos simulados y proveedores reales.

`DetalleAlerta.verificaciones` conserva el monitor 7/30/60 desde ejecución: ≥90% recuperado y disparador apagado para resolver. La consulta `recuperacion_mora` trata una factura con cualquier pago como pagada, conforme al kit de pagos completos; no sirve sin adaptación para un ERP con abonos parciales. El verificador de agentes comprueba cifras frente a consultas; esa comprobación no valida causalidad ni corrige esas limitaciones de origen.
