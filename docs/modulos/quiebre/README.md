# Escenario: quiebre de stock

El [simulador operativo](simulacion-operativa.md) permite recorrer en Swagger una OC retrasada con datos sintéticos, decisiones de Compras y Comercial y recuperación de Logística. Esta guía describe el análisis de quiebre con los datos del kit.

Revisión del 2026-10-03 contra `main` (`908ef09`). Incluye detector diario, proyección con LightGBM o promedio histórico, evidencia, agentes, JEV o respaldo, opciones de proveedor, aprobación, sandbox, API y **Riesgo de quiebre** en Inventario. El plan mensual está documentado en [inventario](../inventario/README.md).

**Propósito.** Que el gerente vea a tiempo un quiebre de stock y decida con números qué hacer cuando el proveedor no entrega. El flujo tiene cuatro pasos:

1. El modelo de ML pronostica la demanda y cuánto hay que pedir.
2. Cada día del reloj se revisa si el stock de cada SKU y bodega está en peligro.
3. Si una orden no llegó o el caso es crítico, el expediente llega a la Bandeja con opciones: expeditar al proveedor actual, cambiar de proveedor o cubrir el hueco con un alterno.
4. JEV valida el peligro y estima, para cada opción, la probabilidad de éxito y la de riesgo. Cada opción muestra además si el negocio ganaría menos con otro proveedor.

## Qué dice la política (OPE-POL-007)

| Regla | Cómo se aplica |
|---|---|
| Cobertura = existencia final ÷ demanda promedio diaria de los últimos 30 días, por SKU y bodega | Igual que `v_cobertura_inventario` del kit: salidas promedio de 30 días |
| Clase A: mínimo 10 días. Alertar a Compras y Comercial; expeditar la OC | Si una opción evita o acorta el quiebre, va a Bandeja; si la OC programada llega a tiempo, es un aviso en Digest |
| Clase B: mínimo 7 días. Revisar el punto de reorden | Aviso en Digest |
| Clase C: mínimo 5 días. Sin acción automática | Sin alerta, salvo que haya una orden vencida |
| Menos de 5 días y pedidos pendientes de despacho: caso crítico | Bandeja, severidad crítica |
| Una OC que no llega en su fecha esperada está retrasada; Compras contacta al proveedor el mismo día y evalúa un proveedor alterno o una entrega parcial urgente | Bandeja. Es un paso obligatorio en todas las alternativas y fija las opciones que se ofrecen |

Los umbrales se leen del catálogo de políticas vigente, no de constantes en el código.

## Qué ocurre de principio a fin

1. **Datos al corte** (`backend/inventario/servicio.py`). Los CSV del kit se leen una vez y se filtran al corte de cada día. Se elige el último modelo LightGBM entrenado hasta ese corte (`artifacts/inventario/<AAAA-MM-DD>/`), porque un modelo posterior contiene datos del futuro. Si no hay modelo, la demanda proyectada es el promedio de 30 días y así se declara.
2. **Control diario** (`backend/datos/quiebre.py`). Para cada SKU y bodega bajo su mínimo o con una OC vencida calcula:
   - la cobertura según la política;
   - la demanda diaria del primer periodo del plan LightGBM;
   - la fecha estimada de quiebre;
   - la próxima llegada confiable (una OC vencida no cuenta como suministro hasta confirmarse);
   - los días sin stock dentro de 30 días;
   - las ventas y el margen en riesgo;
   - la cantidad que el plan ML recomienda comprar.

   El estado resultante es `critico`, `en_peligro`, `oc_retrasada` o `bajo_minimo`.
3. **Detector** (`backend/vigia/quiebre.py`). Mantiene una alerta `quiebre_stock` por SKU y bodega mientras dure el episodio. Si el estado cambia (por ejemplo, de orden retrasada a crítico), se actualizan título y severidad y queda `estado_abastecimiento_cambio` en la bitácora. Cuando la cobertura y las entregas se normalizan, el episodio pasa a observación. Llegan a la Bandeja los casos con proveedor incumplido, los críticos y los de clase A que alguna opción puede salvar.
4. **Opciones y riesgo-beneficio** (Python, no Claude). Los candidatos son el proveedor actual y los demás proveedores de la misma línea. Para cada uno se calculan:
   - el lead time y la llegada estimada;
   - el cumplimiento histórico (órdenes a tiempo sobre órdenes ya vencidas al corte);
   - las órdenes vencidas abiertas;
   - si alguna vez suministró este SKU;
   - el costo estimado con su rango.

   El costo de un alterno es una **estimación**: el kit no trae cotizaciones, así que se aplica la relación costo/lista de sus otros productos de la línea a la lista de este SKU. Con eso se arman hasta tres opciones:

   | Opción | Qué hace | Cantidad |
   |---|---|---|
   | `expeditar_proveedor_actual` | Entrega parcial urgente del mismo proveedor | Puente: demanda × (lead time del actual + cobertura mínima) |
   | `cambiar_proveedor` | El mejor alterno reemplaza el abastecimiento | El mayor entre la OC vencida, lo que pide el plan LightGBM para el periodo y el puente |
   | `puente_proveedor_alterno` | El alterno cubre el hueco y se mantiene la OC del actual | Puente |

   Cada opción muestra:
   - la llegada frente al quiebre;
   - los días sin stock con la opción y sin actuar;
   - el margen protegido;
   - el efecto en el costo de la compra (sobrecosto o ahorro), con su peor caso;
   - el margen unitario frente al actual y frente al mínimo de la línea;
   - el beneficio neto estimado y su peor caso.

   Si el costo del alterno deja el margen bajo el mínimo de la línea, se agrega un paso para que Comercial revise el precio. El caso se clasifica como `salvable`, `parcialmente_salvable` o `no_salvable`.
5. **Agentes y JEV.** Siguen el flujo habitual: Analista, verificador de cifras, Estratega y luego el evaluador:
   - JEV recibe la evidencia calculada y responde la probabilidad de quiebre si no se actúa y, por cada opción, la probabilidad de éxito y la de riesgo material.
   - Si JEV no está disponible (`TYPESAFE_API_KEY` vacía o error), responde el evaluador de respaldo y el expediente lo indica.
   - Si el evaluador no confirma el peligro (menos de 50%), el paquete lo marca como discrepancia.
   - Las probabilidades no están calibradas con resultados de la empresa; acompañan a las cifras, no las reemplazan.
6. **Decisión y ejecución.** El gerente (rol `gerencia`) ve en el dictamen las cifras de riesgo-beneficio y el juicio del evaluador de cada opción. Puede aprobar, editar la nota y el plazo, o rechazar. Proveedor, SKU, bodega y cantidad no se pueden editar. El Ejecutor genera en sandbox el contacto con el proveedor, la orden en borrador y las tareas; ninguna orden real se emite.
7. **Consulta directa.** `GET /inventario/riesgo` devuelve el control del día y la referencia al expediente.

## Resultado en el kit

Replay archivado del 2026-06-01 al 2026-09-30 en CSV, con el modelo disponible en cada corte ([informe](evaluacion-kit.json)): **una alerta en Bandeja**, P0119 (Bebidas, PR23, Medellín), y 26 avisos en Digest (15 A y 11 B) por mínimos que la siguiente OC resolvía a tiempo. No se reejecutó durante esta revisión ni valida respuestas reales de JEV; el informe conserva evidencia calculada y opciones.

| Fecha | Estado | Qué muestra la evidencia |
|---|---|---|
| 2026-08-27 | En peligro (Bandeja) | La OC-003421 de PR23 (1.518 unidades) no llegó. Con 711 unidades y 40,6 diarias según LightGBM, el stock alcanza hasta el 13-sep y no hay otra entrega programada: 13 días sin stock y $ 7.788.096 en ventas en riesgo. **Salvable.** |
| 2026-09-01 | Orden retrasada | La entrega urgente del 3-sep llega antes del quiebre; la OC sigue vencida. |
| 2026-09-07 | En peligro | Vuelve a faltar suministro programado. |
| 2026-09-29 | Crítico | Menos de 5 días de cobertura con pedidos pendientes de despacho. |

Opciones el 27-ago:

| Opción | Proveedor | Cantidad | Llega | Días sin stock | Margen protegido | Efecto en el costo | Margen unitario | Beneficio neto (peor caso) |
|---|---|---|---|---|---|---|---|---|
| Expeditar | PR23 | 730 | 04-sep | 0 | $ 1.538.888 | sin cambio | 19,8% | $ 1.538.888 |
| Cambiar de proveedor | PR16 | 1.518 | 04-sep | 0 | $ 1.538.888 | −$ 830.346 (ahorro estimado) | 23,5% | $ 2.369.234 ($ 1.523.708) |
| Puente con alterno | PR16 | 730 | 04-sep | 0 | $ 1.538.888 | −$ 399.310 | 23,5% | $ 1.938.198 ($ 1.531.588) |

PR16 nunca ha suministrado P0119, y su costo es una estimación con un rango que el peor caso ya incluye. El margen protegido sin actuar se refiere a los 13 días en que no habría stock. Que el proveedor alterno resulte más barato o más caro sale de los datos de la línea; en otro caso puede salir un sobrecosto y el expediente lo mostrará igual.

**Modelos.** LightGBM entrenado al 2026-07-31 (WAPE 35,2% frente a 41,4% del promedio de 30 días) y al 2026-09-30 (32,8% frente a 42,6%). Del 1-jun al 30-jul el control usó el promedio de 30 días, porque no había un modelo entrenado hasta esas fechas.

## Límites

- La probabilidad de éxito es un juicio del evaluador sobre la evidencia, no una frecuencia observada. En el kit todas las órdenes recibidas llegaron a tiempo, así que el historial casi no discrimina entre proveedores.
- El costo de un proveedor alterno no es una cotización: hay que confirmarlo antes de emitir la orden.
- El lead time del proveedor se toma como cierto, y no se modelan capacidad, lotes mínimos ni costo de flete urgente.
- La clase ABC y el estado «pendiente de despacho» son la foto final del kit. Los pedidos pendientes solo existen en los últimos días.
- La demanda perdida durante un quiebre no está registrada: las ventas en riesgo usan la demanda proyectada.
- El control requiere los CSV del kit (`INVENTARIO_KIT_DIR` o `KIT_DIR`), igual que el resto de inventario.

## Para reproducir

Desde `backend`, con el kit descomprimido:

```powershell
uv run python -m herramientas.inventario entrenar --kit ../data/Kit_Equipos --corte 2026-07-31 --meses 2 --folds 3 --modelo artifacts/inventario/2026-07-31
uv run python -m herramientas.inventario entrenar --kit ../data/Kit_Equipos --corte 2026-09-30 --meses 3 --folds 3 --modelo artifacts/inventario/2026-09-30
uv run python -m herramientas.evaluar_quiebre --kit ../data/Kit_Equipos --salida ../docs/escenarios/quiebre/evaluacion-kit.json
uv run pytest tests/test_quiebre.py
```

En la API: `POST /simulacion/reiniciar?dia=2026-08-26` y luego `POST /simulacion/avanzar?dias=1`; la alerta de P0119 aparece en la Bandeja. El análisis necesita `ANTHROPIC_API_KEY`, y la evaluación con JEV, `TYPESAFE_API_KEY`.
