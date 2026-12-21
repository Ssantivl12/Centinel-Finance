# Escenario: descuentos y precios fuera de lista

Revisión del 2026-10-03 contra `main` (`908ef09`). El control semanal vive en `/descuentos`; los expedientes de precio bajo la lista por SKU también se tratan en [Margen](../margen/README.md), y las pérdidas facturadas en [ventas bajo costo](../ventas-bajo-costo/README.md).

**Propósito.** Revisar cada semana si cada vendedor cumplió la política de descuentos COM-POL-002 y avisar al gerente cuando no la cumplió. El resultado es simple: **PASA** o **NO PASA**. Antes de que el expediente llegue al gerente, el Analista (Claude) evalúa si la práctica trajo un beneficio real al negocio o es solo mala práctica. Esa evaluación es una justificación para decidir: **no cambia el resultado ni las medidas que exige la política**.

## Qué ocurre de principio a fin

1. **Control semanal** (`backend/datos/descuentos.py`). Cada línea vendida de la última semana cerrada (lunes a domingo) se compara con los topes del segmento del cliente. Los topes, la marca de aprobación y la regla de semanas consecutivas se leen del catálogo de políticas vigente, no de constantes en el código. Se usa el **descuento efectivo** contra la lista vigente, `1 − valor neto ÷ (cantidad × lista)`, para detectar también los descuentos escondidos en un precio unitario menor que la lista.
2. **Detector** (`backend/vigia/descuentos.py`). Al barrer cada día del reloj, revisa una vez cada semana cerrada. Por cada vendedor que NO PASA crea una alerta `descuento_fuera_politica` en la Bandeja del gerente, con cinco consultas de evidencia registradas. La revisión queda en la bitácora como `control_descuentos_semanal`, incluidos los vendedores que pasan.
3. **Evaluación de beneficio** (grafo de agentes). La alerta entra al flujo habitual: evidencia, Analista, verificador de cifras, Estratega, decisor y pausa para aprobación. Para este escenario el Analista devuelve además `evaluacion_beneficio`: una clasificación, una justificación y las consultas que la sostienen. El verificador rechaza cualquier cifra de la justificación que no esté en la evidencia.
4. **Medidas** (`backend/agentes/descuentos.py`). Las calcula Python a partir del resultado y la política, no Claude. Todas las alternativas incluyen las medidas obligatorias; el gerente (rol `gerencia`) aprueba, edita la nota y el plazo, o rechaza. El Ejecutor genera los pasos en sandbox.
5. **Consulta directa.** `GET /descuentos/control?semana_fin=AAAA-MM-DD` devuelve la tabla PASA / NO PASA de una semana cerrada y la referencia al expediente de cada vendedor que no pasó.

## Reglas del control

| Situación de la línea | Resultado | Política |
|---|---|---|
| Descuento efectivo dentro del tope del segmento | Cumple | COM-POL-002 Topes |
| Sobre el tope, con aprobación especial `S` y dentro del tope especial | Cumple | COM-POL-002 Aprobación especial |
| Sobre el tope sin la marca `S` | **Fuera de política** | «Un descuento por encima del tope sin esa marca es un incumplimiento» |
| Sobre el tope especial, con o sin marca | **Fuera de política** | Tope máximo con aprobación |
| Fuera de política y además bajo costo | Fuera de política, agravado | Prohibición de vender bajo costo sin aprobación escrita de Gerencia General |
| Bajo costo con descuento permitido | Se informa, **no reprueba al vendedor** | El problema es la lista de precios o el costo, no la práctica del vendedor |

Topes vigentes desde 2026-01-01:

| Segmento | Sin aprobación | Con aprobación especial |
|---|---|---|
| Grandes superficies | 18% | 21% |
| Mayoristas | 15% | 18% |
| Minoristas | 10% | 13% |
| Institucional | 12% | 15% |

Una línea fuera de política hace que el vendedor **NO PASE** la semana. Con **dos semanas consecutivas** que no pasa, la política le quita la facultad de cotizar sin revisión previa. Se tolera una diferencia de 0,05 puntos por el redondeo del valor neto a pesos.

## Medidas que se proponen al gerente

Todas las alternativas incluyen los pasos obligatorios:

- Notificar al vendedor el incumplimiento de la semana.
- Registrar la semana como no conforme en la revisión de Control Comercial.
- Con dos o más semanas seguidas, retirar la facultad de cotizar sin revisión previa.
- Con ventas bajo costo, escalar a Gerencia General para confirmar si hubo aprobación escrita, que el sistema no registra.
- Si otros vendedores usaron el mismo precio fuera de lista, verificar si el precio estaba mal cargado. Esto no suspende las medidas anteriores.

Cuando hay líneas «aprobables» (fuera de política pero dentro del tope especial y sin margen negativo), se ofrece una segunda alternativa. Además de lo anterior, pide al vendedor que esos negocios pasen antes por aprobación especial de Gerencia Comercial. La aprobación no es retroactiva.

## La evaluación de beneficio

La evidencia compara la racha actual de incumplimiento (entre 4 y 13 semanas) con el mismo número de semanas anteriores, frente a los demás vendedores de la misma región:

- ventas, margen y su variación frente a los pares, con diferencia en puntos;
- margen incremental frente a lo que habría ganado creciendo como los pares;
- peso de las ventas fuera de política sobre el total del vendedor, y margen de esas líneas frente al de las que cumplen;
- clientes nuevos, y cuántos entraron con descuento fuera de política;
- clientes con más exceso y cuánto compraban antes;
- patrón común: el mismo precio fuera de lista para el mismo SKU en varios vendedores.

Claude clasifica en `solo_mala_practica`, `beneficio_aparente` o `no_concluyente`. Las instrucciones le exigen:

- no excusar el incumplimiento,
- no sugerir omitir medidas,
- no presentar la comparación con pares como causalidad,
- y advertir un posible precio mal cargado cuando aparece un patrón común.

La garantía de que la política manda no depende del modelo. Las alternativas se calculan sin leer su evaluación, el paquete marca `modifica_resultado: false` y el gerente ve la clasificación junto con el extracto de la política.

## Resultado en el kit

Resultado documentado de un barrido diario del 2026-06-28 al 2026-09-30 en CSV: 14 revisiones semanales y 23 alertas. Las cifras de esta sección proceden de esa evaluación anterior, no de una ejecución nueva durante la actualización de Markdown; no hay un informe JSON específico de descuentos versionado en esta carpeta.

| Vendedor | Semanas | Líneas fuera de política | Exceso sobre el tope | Qué muestra la evidencia |
|---|---|---|---|---|
| V03 (Caribe) | 13 seguidas, del 29/06 al 27/09 | 316, de ellas 41 bajo costo | $ 8.096.836 | Descuentos de 18% a 25% a Minoristas y Mayoristas sin aprobación. Frente a 13 semanas previas, sus ventas subieron 8,0% (pares 3,0%) pero su margen cayó 13,6% (pares −3,6%): $ 7.273.802 menos que creciendo como los pares. Las líneas fuera de política dejan 10,8% de margen frente a 23,2% de las que cumplen, y no trajeron clientes nuevos |
| V06, V07, V11, V15 (Occidente) | 2 o 3 seguidas, del 31/08 al 20/09 | 42 en total | $ 2.827.394 en total | Todas son de P0097 a 3.810 con lista de 6.140 (descuento efectivo 37,9%, margen −18,7%), sin descuento registrado. Lo usaron los cuatro vendedores de la región: posible precio mal cargado que debe verificarse. Sus ventas crecieron más que las de sus pares, pero esas líneas pesan entre 1,7% y 3,9% de sus ventas y pierden dinero |

V03 coincide con el ejemplo `A-0004` del kit (316 líneas sobre el tope sin aprobación). P0097 es un caso que no estaba anunciado.

Hubo además 33 líneas bajo costo con descuento permitido, de P0006 y P0011 desde el 2026-08-19. Vienen del alza de costo de PR08 sin ajuste de lista, el caso del [escenario pricing](../pricing/README.md), y no reprueban a ningún vendedor.

Los resultados en los dos casos ilustran por qué la evaluación de beneficio es solo contexto. V03 crece en ventas comprando volumen con margen. En Occidente el crecimiento no viene de las líneas fuera de política. En ninguno de los dos casos la clasificación altera las medidas.

## Límites

- No hay registro de aprobaciones escritas de Gerencia General; las ventas bajo costo se escalan para verificarlas.
- No se detecta el fraccionamiento de pedidos (COM-POL-002 Prohibiciones): los topes son porcentuales por línea y el kit no permite distinguir un pedido partido de dos compras.
- La región del vendedor se deduce de la ciudad del pedido; en el kit coincide en el 100% de los pedidos.
- La comparación con pares es descriptiva: no prueba que el descuento causara las ventas, ni que sin él se hubieran perdido.
- Cada semana que un vendedor no pasa es un expediente distinto, enlazado con los anteriores. Un vendedor que reincide acumula expedientes, como acumula semanas en el control de la política.
- El análisis de Claude se dispara solo para alertas de Bandeja cuando hay `ANTHROPIC_API_KEY` y fuente de datos. Sin clave, la alerta y el resultado igual llegan al gerente; solo falta la justificación.

## Para reproducir

El [flujo de cotizaciones y revisión previa](simulacion-cotizaciones.md) describe la simulación desde la preparación hasta los compromisos aceptados, con dos roles y flujogramas. Se ejecuta con sus propios datos sintéticos.

### Frontera del descuento efectivo y reincidencia

Este caso parte de ventas a minoristas con precio de lista de 100 COP y 100 unidades. Aunque el campo de descuento quede en cero, un neto de 8.995 COP implica un descuento efectivo de 10,05 %. La semana pasa porque ese valor agota la tolerancia. Con un neto de 8.994 COP y sin aprobación especial, la semana queda fuera de política. Una aprobación especial permite ese segundo descuento, dentro del tope especial.

Si el vendedor ya incumplió la semana anterior, la propuesta incluye la revisión previa de futuras cotizaciones. La prueba recorre la API desde la detección hasta la aprobación de gerencia y comprueba que la medida queda en borrador en el sandbox. Usa datos sintéticos y respuestas de modelo configuradas.

~~~bash
cd backend
uv run --locked pytest tests/test_descuentos.py -q -k limite_y_medidas
~~~

### Barrido con el kit

Desde `backend`, con el kit en `../data/Kit_Equipos`:

```powershell
uv run pytest tests/test_descuentos.py
$env:CENTINELA_DATOS='csv'
$env:KIT_DIR=(Resolve-Path '../data/Kit_Equipos').Path
$env:DATABASE_URL=''
$env:APP_DATABASE_URL=''
$env:ANTHROPIC_API_KEY=''
uv run uvicorn plataforma.app:app --port 8000
# POST /simulacion/reiniciar?dia=2026-06-28, luego POST /simulacion/avanzar?dias=31 tres o cuatro veces
# GET /descuentos/control?semana_fin=2026-09-13
```

Este ejemplo evalúa reglas sin llamadas a Claude; para justificar beneficios con el Analista configura su clave según [operación](../../operacion/configuracion.md). En Postgres, el control usa `v_lineas_cliente` (con `vendedor_id` desde `06_churn_dimensiones.sql`), `v_eventos_pedidos`, `v_catalogo_cliente` y `v_precios_historicos`; el servicio de migraciones mantiene esas vistas.
