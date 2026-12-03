# Escenario: margen y precios

Revisión del 2026-10-03 contra `main` (`908ef09`). Incluye detector, evidencia, agentes y medidas de política. El módulo usa el simulador de [pricing](../pricing/README.md) como anexo de evidencia.

**Propósito.** Vigilar cada día que los precios sigan alineados con los costos, como exigen las políticas del kit, y avisar antes de que la erosión del margen cueste dinero. Las reglas vienen de las políticas, no de un modelo:

- **OPE-POL-007 PRECIO-001:** si el costo sube más de 5%, Comercial revisa el precio en 10 días hábiles.
- **OPE-POL-007 MARGEN-\*:** margen mínimo por línea.
- **COM-POL-002 PROH-001:** no se vende bajo costo sin aprobación escrita de Gerencia General.
- **`metricas.yaml`, `margen_pct`:** caída de más de 3 puntos frente a las 8 semanas previas.

Cada causa produce **una sola** alerta. La caída del margen de una línea es un síntoma: si ya hay una causa detectada que la explica, no se abre otro expediente.

Documentos de esta carpeta: [replay del kit](evaluacion-kit.json) del 2026-06-01 al 2026-09-30. Los resultados se conservan de evaluaciones anteriores; no se volvió a ejecutar el replay ni entrenar durante esta revisión documental.

## Qué ocurre de principio a fin

1. **Control diario** (`backend/datos/margen.py`). Sobre el Snapshot al corte (CSV o vistas) calcula cuatro cosas:
   - las alzas de costo entre vigencias;
   - el costo acumulado desde la última lista;
   - las ventas bajo la lista sin descuento registrado;
   - el margen de cada línea en ventanas de 7 días.

   Los umbrales y plazos se leen del catálogo de políticas vigente. El plazo hábil usa el calendario de festivos de Colombia (`backend/datos/calendario.py`).
2. **Detector** (`backend/vigia/margen.py`). Corre en cada avance del reloj, después de Descuentos:

   | Causa o síntoma | Alerta | Bandeja |
   |---|---|---|
   | Alza de costo de más de 5% entre vigencias (PRECIO-001, lectura «salto») | `margen_erosion`, una por **proveedor y fecha**, con plazo hábil | Bandeja, el día del alza |
   | Precio unitario menor que la lista sin descuento registrado (OPE-POL-007 y COM-POL-002) | `precio_fuera_lista`, una por **SKU y precio**, enlazada en ambos sentidos con los expedientes de Descuentos de los vendedores que lo usaron | Bandeja |
   | Caída de más de 3 puntos del margen de 7 días de una línea sin causa detectada que la explique | `margen_erosion` de la línea | Bandeja |
   | Costo acumulado de más de 5% sobre el de la última lista (PRECIO-001, lectura «acumulado») | `margen_erosion` de la línea, una revisión por mes | Digest |
   | Margen de 28 días de la línea bajo su mínimo, sin caída reciente ni causa activa | `margen_erosion` de la línea, una revisión por mes | Digest |

   La alerta de alza sigue viva después de crearse:
   - Si vence el plazo sin una nueva vigencia de lista, sube a severidad crítica y queda `plazo_revision_vencido` en la bitácora.
   - Cuando la lista se revisa, el episodio pasa a observación.
   - Una alerta de precio fuera de lista pasa a observación tras 7 días sin ventas a ese precio.
3. **Evidencia** (`backend/agentes/margen.py`). Toda consulta queda registrada con su corte y su huella:
   - revisión del precio por SKU;
   - margen proyectado de la línea con los costos vigentes;
   - opciones de precio;
   - serie de 13 ventanas de 7 días, que el detalle grafica sola;
   - puente de margen por línea y por SKU;
   - en el alza de costo, un anexo opcional del simulador CatBoost.
4. **Agentes.** Siguen el flujo habitual: Analista, verificador de cifras, Estratega, decisor y pausa para aprobación. El verificador acepta `proveedor_id` como entidad y la unidad «puntos» en las columnas `_pp`.
5. **Medidas** (Python, no Claude). Todas las alternativas incluyen los pasos que exige la política, y ningún precio propuesto queda bajo `costo ÷ (1 − margen mínimo de la línea)`. El gerente (rol `gerencia`) aprueba, edita la nota y el plazo, o rechaza. Proveedor, SKU y precios no se pueden editar. El Ejecutor genera los pasos en sandbox.
6. **Consulta directa.** `GET /margen/control` devuelve los siguientes datos.
   - el margen por línea con el mínimo y el estado «explicada por…»;
   - las revisiones de precio con su plazo;
   - las ventas bajo la lista;
   - la deriva de costos;
   - el simulador de pricing al corte del reloj.

## El puente de margen

La variación del margen entre la base (8 ventanas previas) y la ventana actual se reparte por SKU en seis componentes. La suma es exacta, salvo el redondeo:

| Componente | Qué mide |
|---|---|
| Costo | `−(c1 − c0) / p1`, ponderado por la participación del SKU en las ventas netas |
| Lista | Cambio de la lista vigente |
| Precio fuera de lista | Precio unitario facturado frente a la lista |
| Descuento | Descuento registrado hasta el tope de COM-POL-002 (o el especial con aprobación) |
| Descuento sobre el tope | Exceso del descuento registrado sobre ese tope |
| Mezcla | Cambio de participación de SKU con márgenes distintos al de la línea |

El componente de precio se reparte entre lista, precio fuera de lista y descuentos según su peso en `ln(p1/p0)`.

**Atribución.** Una causa de SKU (alza o precio fuera de lista) aporta todo el puente de sus SKU. El alza baja el margen del SKU y, con él, el efecto de mezcla de venderlo más. La causa de Descuentos aporta solo el exceso sobre el tope, y un par SKU-componente no se cuenta dos veces. La caída queda **explicada** si lo que queda sin causa ya no supera los 3 puntos de la regla, porque una alerta nueva no tendría una caída propia que mostrar. Un alza ya revisada sigue contando mientras esté dentro de la ventana de comparación: la lista cumple la política, pero el alza sigue explicando el margen más bajo.

## Estadística o ML

| Tarea | Método | Por qué |
|---|---|---|
| Detectar | Reglas de política y estadística robusta | Umbrales de costo, margen y plazo con un solo ciclo anual; no hay etiquetas comerciales para medir precisión. El replay muestra las alertas creadas y las caídas explicadas, sin certificar ausencia de falsos positivos. El z frente a las 8 ventanas informa fuerza de señal, no probabilidad. |
| Explicar | Puente contable | Es una identidad: señala SKU, proveedor y componente sin modelo y sin residuo. No prueba causalidad. |
| Estimar | Aritmética determinista | Margen proyectado con los costos vigentes, piso de margen, precio que restaura el margen previo y costo objetivo para negociar. La recuperación se da a volumen constante, que es una cota superior, con una banda de elasticidad 1 y 2 como supuesto declarado. |
| Contrastar la demanda | CatBoost existente, como anexo | La elasticidad no está identificada en el kit: la lista cambia una sola vez y el generador no usa el precio para decidir cantidades. Por eso no se entrena ML nuevo. |

## Medidas que se proponen

| Causa | Pasos obligatorios en todas las alternativas | Alternativas |
|---|---|---|
| Alza de costo | Revisar el precio antes de la fecha límite; si el plazo venció, registrar el incumplimiento. Si hubo ventas bajo costo desde el alza, escalar a Gerencia General. | `ajustar_lista_piso_margen` (lista mínima que cumple el margen de la línea), `restaurar_margen_previo` (solo si es mayor que el piso) y `piso_y_renegociar` (piso más borrador a Compras con el costo objetivo) |
| Precio fuera de lista | Verificar con Control Comercial el precio cargado. Si hubo ventas bajo costo, escalar a Gerencia General. | `corregir_precio_lista` y `corregir_y_revisar_facturacion`; las medidas por vendedor siguen en Descuentos |
| Deriva acumulada | Revisar el precio de los SKU; preparar la lista de los que ya quedaron bajo el mínimo | `revisar_precios_por_deriva` |
| Caída sin causa única | Diagnóstico con los factores del puente | `diagnostico_margen_linea`, sin beneficio cuantificado |

## Resultado en el kit

Replay diario del 2026-06-01 al 2026-09-30, en modo CSV y con el control de descuentos activo ([informe](evaluacion-kit.json)):

| Fecha | Alerta | Qué muestra la evidencia |
|---|---|---|
| 2026-08-15 | `margen_erosion` PR08 (P0001, P0006, P0011, P0021), plazo al 31-ago | Alza de 25,0% sin ajuste de lista: **$ 23.501.208 al mes** de margen en riesgo a volumen constante. El margen proyectado de Hogar con los costos vigentes cae a **23,0%** frente al mínimo de 25%, cuando el observado todavía era 27,1%. |
| 2026-08-20 | Sin alerta nueva | Hogar cae 3,34 puntos; los SKU de PR08 explican 99% (`margen_linea_explicada`). |
| 2026-09-01 | La alerta PR08 sube a crítica | Vence el plazo de 10 días hábiles sin una nueva lista. |
| 2026-09-01 | `precio_fuera_lista` P0097 a $ 3.810 con lista de $ 6.140 | Sin descuento registrado y bajo costo ($ 4.521), usado por V06, V07, V11 y V15. Posible precio mal cargado; queda enlazada con 10 expedientes semanales de Descuentos. |
| 2026-09-10 | Sin alerta nueva | Alimentos cae 3,53 puntos: P0097 explica 71% y los descuentos sobre el tope 4%. Lo que queda no supera los 3 puntos de la regla. |

Con la lista llevada al piso del 25%, la alternativa principal recuperaría **$ 26.074.624 al mes** a volumen constante, o $ 14.244.566 con elasticidad 2. El anexo CatBoost marca los cuatro SKU como INVIABLE con confianza baja: ningún precio recupera la ganancia histórica si la elasticidad es 2. No hay contradicción. La política exige el piso de margen para cumplir, aunque la ganancia no se recupere del todo.

El Digest contiene 18 revisiones mensuales de deriva acumulada por línea y 2 de mínimo estructural (Aseo y Alimentos, cuyo margen normal ronda su mínimo).

**Otra semilla del generador.** Con `SEMILLA=123` y el mismo replay, el detector encuentra el alza de PR08 en sus SKU sembrados (P0001, P0006, P0016, P0026) y explica todas las caídas de Hogar, sin otras alertas en Bandeja. El caso P0097 no existe en el generador público. Ningún detector usa los ID del kit.

## Límites

- El puente es contable: atribuye la variación, pero no prueba que la causa la produjo. La recuperación supone volumen constante, y la banda de elasticidad es un supuesto.
- PRECIO-001 no aclara si el 5% es un salto o un acumulado. Se aplican las dos lecturas, con prioridad distinta.
- El proveedor de cada SKU sale de las ventas porque `v_costos_historicos` no lo trae. Un SKU sin ventas no entra en el control de alzas, y tampoco tiene margen que perder.
- La aprobación escrita de Gerencia General para vender bajo costo no está en los datos; las medidas piden confirmarla.
- El calendario hábil usa los festivos nacionales calculados por la Ley 51 de 1983. No incluye festivos regionales ni días compensatorios de la empresa.
- `POST /pricing/simular` simula al corte del reloj. Para un alza ya vigente, compara contra el margen ya erosionado; el anexo del agente la ve desde el día anterior al alza.

## Para reproducir

Desde `backend`, con el kit descomprimido:

```powershell
uv run python -m herramientas.evaluar_margen --kit ../data/Kit_Equipos --desde 2026-06-01 --hasta 2026-09-30 --salida ../docs/escenarios/margen/evaluacion-kit.json
uv run pytest tests/test_margen.py
```

En la API, reinicie el reloj al 2026-08-14 y avance un día: `POST /simulacion/reiniciar?dia=2026-08-14` y luego `POST /simulacion/avanzar?dias=1`. La alerta de PR08 aparece en la Bandeja, y `GET /margen/control` devuelve sus datos. El análisis con agentes necesita `ANTHROPIC_API_KEY`. El anexo CatBoost se apaga con `MARGEN_SIMULACION_PRICING=0`.
