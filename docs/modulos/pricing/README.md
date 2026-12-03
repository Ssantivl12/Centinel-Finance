# Escenario: pricing ante alza de costo del proveedor

Revisión del 2026-10-03 contra `main` (`908ef09`). Acceso por CLI y por `POST /pricing/simular`. La detección de erosión y las propuestas aprobables están en el [escenario de margen](../margen/README.md), que usa la simulación como anexo. [Arquitectura](../../arquitectura-actual.md).

**Propósito.** Cuando un proveedor sube el costo de un SKU, medir cuánto margen se pierde al precio actual y simular precios de venta para saber si alguno, sin violar el margen mínimo de la línea, mantiene al menos la ganancia histórica normalizada definida abajo. El resultado es **VIABLE** (hay precio recomendado) o **INVIABLE** (ningún precio razonable lo logra). Es una simulación: no publica precios ni crea alertas, y su confianza se declara baja cuando la historia de precios no permite medir la reacción de la demanda.

Documentos de esta carpeta: evaluación de los modelos entrenados al [2026-08-14](evaluacion-2026-08-14.json) y al [2026-09-30](evaluacion-2026-09-30.json), y dos simulaciones completas: [P0001 INVIABLE](simulacion-p0001-2026-08-14.json) y [P0050 VIABLE](simulacion-p0050-2026-08-14.json). Son resultados archivados; no se reentrenó ni simuló de nuevo durante esta revisión documental. Los pesos no están incluidos en el checkout.

## Qué ocurre de principio a fin

1. `backend/pricing/datos.py` lee al corte `costos_proveedor`, `lista_precios`, `pedidos`, `pedidos_detalle`, `productos`, `clientes`, `inventario_diario` y `ref_margen_minimo_linea`, desde CSV o desde las vistas `v_pricing_*` (`infra/db/07_vistas_pricing.sql`). Los hechos fechados posteriores al corte se excluyen del panel y de su huella; los atributos de catálogo y el estado final de los pedidos conservan las limitaciones históricas indicadas abajo.
2. Arma un panel diario SKU × bodega × día (la bodega se infiere por la ciudad del pedido). Un día con existencia 0 o sin dato de inventario queda **censurado**: no se usa para entrenar ni cuenta como demanda baja.
3. `backend/pricing/modelo.py` entrena **un solo CatBoost global** (pérdida Poisson) para los 200 SKU. No hay un modelo por SKU: cada SKU tiene poca variación histórica de precios, y el modelo global aprende de todos a la vez.
4. `backend/pricing/optimizador.py` recibe el nuevo costo y evalúa una grilla de precios, desde el precio actual hasta `aumento_max_pct` (30% por defecto). Para cada precio calcula `ganancia_esperada = (precio − nuevo_costo) × demanda_estimada` y descarta los que no cumplen el margen mínimo de la línea.
5. `POST /pricing/simular` devuelve el resultado, registra la consulta con su huella y anota `pricing_simulado` en la bitácora. Solo acepta el corte del reloj simulado y usa el último modelo entrenado hasta ese corte. La CLI usa su `--corte` explícito y devuelve/guarda JSON sin escribir en el almacén ni en la bitácora de la API.

## Variables del modelo

| Grupo | Variables | Nota |
|---|---|---|
| Precio | `precio_indice` = lista vigente × (1 − descuento de los 28 días previos) ÷ primera lista del SKU | Restricción monótona: la demanda no sube con el precio |
| Descuento y mezcla comercial | descuento efectivo, participación de cada segmento de cliente y cada canal en los 28 días previos | Siempre con datos anteriores al día que se predice |
| Producto | SKU, línea, clase ABC, proveedor, nivel de precio de lista | Permiten compartir aprendizaje entre SKU |
| Temporalidad | día de semana, mes, día del mes, tendencia | El kit tiene un solo ciclo anual |
| Demanda reciente | promedio de 7 y 28 días, solo con días con stock | Un quiebre no arrastra el promedio hacia abajo |

El precio usado para entrenar es un proxy del precio disponible **antes** de comprar, estimado con lista y descuentos previos, igual en días con y sin venta. No se observa la expectativa real del cliente. Usar el precio de la transacción del mismo día dejaría que el modelo adivinara la venta por el precio. El entrenamiento limita la complejidad de combinaciones categóricas y restringe `precio_indice` a una relación decreciente. El optimizador aplica además una envolvente inferior si encuentra oscilaciones, informa `ajuste_monotonia` y limita la confianza. La monotonicidad es una restricción económica de la simulación, no evidencia de elasticidad causal.

**Validación.** Las iteraciones se eligen con los 28 días anteriores al origen de prueba. Desde ese origen el modelo pronostica 28 días por SKU con el contexto congelado, igual que en la simulación. Ese pronóstico se compara con lo vendido en los días con stock y con una referencia ingenua: repetir el promedio de los últimos 28 días.

| Modelo | Prueba | Error (WAPE) modelo / referencia | Sesgo modelo / referencia |
|---|---|---|---|
| 2026-08-14 | 2026-07-18 a 2026-08-14, 200 SKU | 0,251 / 0,335 | +8,6% / +2,5% |
| 2026-09-30 | 2026-09-03 a 2026-09-30, 198 SKU | 0,268 / 0,304 | −14,0% / −14,1% |

Esto evalúa el **nivel** de demanda con contexto/precio fijados al origen, no la reacción a precios nuevos. Los informes JSON conservan el método, cortes y limitaciones.

## La curva de demanda y la poca variación de precios

En el kit la lista cambia una sola vez (+4,5% el 2026-01-15) y los descuentos dependen del segmento del cliente. El precio esperado de cada SKU varió entre 4,6% y 21% (mediana 6,8%), y la importancia de `precio_indice` en el modelo es menor al 0,3%. El generador del kit decide las cantidades por segmento, sin mirar el precio, así que una curva casi plana es la lectura correcta de estos datos. Fuera de los rangos aprendidos, las predicciones de árboles pueden permanecer constantes; una curva plana allí no demuestra que los clientes sean insensibles al precio.

Por eso la curva tiene dos tramos:

- **Dentro del rango observado** del SKU (percentiles 5 a 95 de su precio esperado) manda CatBoost.
- **Por encima** se prolonga desde el máximo observado con una elasticidad constante:
  `elasticidad_usada = peso_datos × elasticidad_modelo + (1 − peso_datos) × elasticidad_referencia`, con `peso_datos = min(1, variación histórica / 30%)`.

`elasticidad_referencia` vale 2,0 por defecto y se puede cambiar en la solicitud (0 a 6). Es un supuesto para explorar escenarios, no una estimación del kit. Como contexto, el metaanálisis de [Bijmolt, van Heerde y Pieters (2005)](https://journals.sagepub.com/doi/10.1509/jmkr.42.2.141.62296) encontró una elasticidad media de −2,62 en otros mercados; ese promedio no valida el valor de un SKU de esta distribuidora. En el kit `peso_datos` ronda 0,2, así que **la caída de demanda por encima del precio máximo observado viene sobre todo de esa referencia**. El resultado expone `elasticidad_modelo`, `elasticidad_usada` y `peso_datos`, y marca cada escenario extrapolado. El umbral de variación de 30% para asignar el peso es también una regla heurística, no un parámetro aprendido.

## Reglas de decisión

| Concepto | Regla |
|---|---|
| Precio actual | Lista vigente con la mezcla de descuentos de los últimos 28 días (precio neto) |
| Demanda actual | Promedio diario de los días con stock de los últimos 28, por bodega, llevado al horizonte |
| Ganancia actual | (precio actual − costo anterior) × demanda actual |
| Precio admisible | precio ≥ nuevo costo ÷ (1 − margen mínimo de la línea), redondeado hacia arriba |
| VIABLE | El precio admisible de mayor ganancia esperada iguala o supera la ganancia actual. Ese es el `precio_recomendado`; `precio_minimo_viable` es el menor aumento que también lo logra |
| INVIABLE | Ningún precio admisible hasta el aumento máximo alcanza la ganancia actual. El motivo distingue tres casos: el margen exige un aumento mayor al permitido; el aumento compensaría el costo pero la caída estimada de demanda lo impide; o ni sin caída de demanda alcanza |

En un resultado INVIABLE no hay precio recomendado. `precio_mejor_evaluado`, `porcentaje_aumento`, `demanda_estimada` y `ganancia_estimada` describen el precio admisible menos malo, como referencia.

`ganancia_actual` es una base histórica normalizada al precio y costo vigentes, y al ritmo de venta de los días con stock. No es la suma contable de los márgenes de las facturas de los últimos 28 días; puede diferir si cambiaron los costos, los descuentos o la disponibilidad. `unidades_vendidas_28d` permite distinguir las ventas registradas del ritmo de demanda usado para comparar.

**Inventario.** El stock solo marca días censurados; nunca se usa para predecir demanda. Si el stock al corte no cubre la demanda estimada del horizonte, se agrega una advertencia de abastecimiento, sin cambiar el estado. La ganancia es potencial condicionada a poder atender esa demanda; no está limitada por el stock actual ni incorpora el plan de reposición del módulo de inventario.

**Confianza.** Indicador heurístico de 0 a 1, no calibrado: no es la probabilidad de que el precio funcione. Parte de `0,25 + 0,6 × peso_datos`, de modo que la poca variación de precios lo mantiene bajo. Luego se limita si:

- el precio evaluado está fuera del rango observado,
- el modelo no superó a la referencia en validación,
- el error del SKU en validación superó 40%,
- hay muchos días censurados o pocos días con venta,
- el pronóstico a precio actual se aleja más de 30% de la demanda reciente,
- el estado cambiaría al anclar la curva a la demanda reciente en vez del pronóstico.

Los niveles son «alta» desde 0,7, «media» desde 0,4 y «baja» por debajo.

## Resultado en el kit

El escenario de margen del kit es el alza de 25% del proveedor PR08 el 2026-08-15 en P0001, P0006, P0011 y P0021, sin ajuste del precio de venta. La tabla simula al 2026-08-14 con el costo que llegó al día siguiente. Para comparar, incluye tres SKU de otros proveedores con un alza hipotética de 5%, y P0001 al 2026-09-30, cuando el alza ya estaba aplicada. Valores en COP; ganancias en millones para 28 días; aumento máximo 30% y elasticidad de referencia 2,0.

| Corte | SKU | Costo | Margen al precio actual (mínimo) | Precio actual | Mejor precio admisible | Menor precio viable | Demanda actual → estimada | Ganancia actual → estimada | Estado | Confianza |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-08-14 | P0001 | 30 838 → 38 548 | 23,4% → 4,2% (25%) | 40 237 | 52 308 (+30%) | — | 823 → 398 | 7,74 → 5,48 | **INVIABLE** | baja 0,36 |
| 2026-08-14 | P0006 | 10 178 → 12 722 | 16,7% → −4,1% (25%) | 12 224 | — | — | 305 → — | 0,62 → — | **INVIABLE** | baja 0,35 |
| 2026-08-14 | P0011 | 15 647 → 19 559 | 23,0% → 3,8% (25%) | 20 328 | 26 426 (+30%) | — | 1 154 → 697 | 5,40 → 4,78 | **INVIABLE** | baja 0,37 |
| 2026-08-14 | P0021 | 16 896 → 21 120 | 32,5% → 15,6% (25%) | 25 023 | 32 530 (+30%) | — | 2 544 → 1 403 | 20,68 → 16,01 | **INVIABLE** | baja 0,36 |
| 2026-08-14 | P0050 | 18 384 → 19 303 | 25,7% → 22,0% (22%) | 24 740 | 32 162 (+30%) | 28 946 (+17%) | 221 → 122 | 1,40 → 1,57 | **VIABLE** | baja 0,40 |
| 2026-08-14 | P0120 | 5 324 → 5 590 | 19,8% → 15,8% (18%) | 6 639 | 8 631 (+30%) | — | 277 → 91 | 0,36 → 0,28 | **INVIABLE** | baja 0,35 |
| 2026-08-14 | P0150 | 4 965 → 5 213 | 27,0% → 23,4% (25%) | 6 804 | 8 845 (+30%) | 6 951 (+2%) | 101 → 112 | 0,19 → 0,41 | **VIABLE** | baja 0,35 |
| 2026-09-30 | P0001 | 38 663 → 38 663 | 6,2% → 6,2% (25%) | 41 200 | 53 560 (+30%) | 51 551 (+25%) | 560 → 471 | 1,42 → 7,01 | **VIABLE** | baja 0,36 |

Lectura:

- **P0001, P0011 y P0021** son INVIABLES por demanda: subir el precio compensaría el costo si la demanda se mantuviera, pero la caída estimada (−34% a −37% en el mejor precio) lo impide.
- **P0006** es INVIABLE por margen: el mínimo de Hogar exige un precio de 16 963, más de lo que permite un aumento de 30%.
- **P0120** se marca como sensible: con la demanda reciente en lugar del pronóstico, el estado sería VIABLE.
- **P0001 al 2026-09-30** muestra la erosión ya ocurrida: el margen de 6,2% está muy bajo el mínimo y el piso de margen obliga a subir al menos 25%.

En todos los casos la confianza es baja por la poca variación de precios.

En los ejemplos de la tabla con precio admisible y elasticidad de referencia de 2,0, el mejor precio coincide con el tope del 30%. No es una propiedad garantizada para otro SKU o supuesto. `precio_minimo_viable` es la cifra útil para negociar un aumento menor.

## Límites

- Sin experimentos de precio, la elasticidad no está identificada causalmente. El estado VIABLE/INVIABLE es condicional a la elasticidad de referencia, y la confianza lo declara.
- No hay demanda perdida registrada: la demanda son unidades de pedidos no cancelados. Los días con quiebre se excluyen en vez de corregirse.
- La bodega se infiere por ciudad; estado de pedido, segmento y atributos de catálogo son foto final del kit.
- Se excluyen impuestos, costos fijos, logística, canibalización y respuesta de la competencia. El contexto comercial queda congelado al corte durante el horizonte.
- La política de margen mínimo se carga del [catálogo JSONL](../../../knowledge/README.md) vigente al corte. Se aplica el mayor mínimo entre OPE-POL-007 y `ref_margen_minimo_linea`, informando diferencias. La primera vigencia disponible es 2026-01-01; antes de esa fecha la simulación se rechaza.

## Para reproducir

Desde `backend`, con el kit en `../data/Kit_Equipos`:

```powershell
uv run python -m herramientas.pricing entrenar --kit ../data/Kit_Equipos --corte 2026-08-14 --salida ../docs/escenarios/pricing/evaluacion-2026-08-14.json
uv run python -m herramientas.pricing entrenar --kit ../data/Kit_Equipos --corte 2026-09-30 --salida ../docs/escenarios/pricing/evaluacion-2026-09-30.json
uv run python -m herramientas.pricing simular --kit ../data/Kit_Equipos --corte 2026-08-14 --sku P0001 --nuevo-costo 38548
uv run pytest tests/test_pricing.py
```

Cada entrenamiento guarda `modelo.cbm` y `metadata.json` en `artifacts/pricing/<corte>/`, que no se versiona. El manifiesto incluye la huella del modelo y de los datos, el soporte de precios por SKU y la evaluación. La API lee `PRICING_MODEL_DIR` (por defecto `artifacts/pricing`) y elige el último modelo entrenado hasta el corte del reloj. Si no hay ninguno responde 503; si el modelo tiene más de 30 días, la confianza lo refleja.

Para simular desde la API, consulte primero `GET /simulacion` y use su fecha actual en `fecha_corte`. Ejemplo de cuerpo para `POST /pricing/simular` cuando el reloj está en el corte indicado:

```json
{
  "sku": "P0001",
  "nuevo_costo": 38548,
  "fecha_corte": "2026-08-14",
  "horizonte_dias": 28,
  "aumento_max_pct": 30,
  "elasticidad_referencia": 2.0
}
```

Un corte distinto al reloj devuelve 409; datos insuficientes para sustentar la simulación devuelven 422. Esos errores no se convierten en `INVIABLE`, que representa una conclusión económica bajo los supuestos declarados. Compose monta los artefactos entrenados como un volumen de solo lectura; no entrena durante una petición ni incluye los pesos en la imagen.
