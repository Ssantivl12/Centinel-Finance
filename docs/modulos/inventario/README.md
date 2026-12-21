# Predicción y planificación de inventario

Revisión del 2026-10-03 contra `main` (`908ef09`). [Arquitectura](../../arquitectura/README.md) · [operación](../../operacion/configuracion.md).

El plan de compras no crea alertas por sí mismo; el [escenario de quiebre de stock](../quiebre/README.md) usa su pronóstico cada día para detectar el peligro y llevar las opciones de proveedor, evaluadas por JEV, a la Bandeja. Entrena un LightGBM global con los CSV del kit,
pronostica por SKU/bodega y convierte la demanda en un plan mensual de compras.
`GET /inventario/plan` admite filtros por corte, horizonte, SKU y bodega para consultar los reajustes.
No emite, modifica ni cancela órdenes en la fuente de datos.

## Ejecutar con el kit local

Desde `backend/`, después de `uv sync --frozen --python 3.12`. Los comandos suponen el kit en `data/Kit_Equipos` desde la raíz; adapta `--kit` a su ubicación real:

```powershell
uv run python -m herramientas.inventario entrenar --kit ../data/Kit_Equipos --corte 2026-09-30 --meses 3 --folds 3 --modelo artifacts/inventario/2026-09-30
uv run python -m herramientas.inventario planificar --kit ../data/Kit_Equipos --corte 2026-09-30 --meses 3 --modelo artifacts/inventario/2026-09-30 --salida artifacts/inventario/2026-09-30/plan.json
```

También puede usar `.venv/Scripts/python.exe` en lugar de `uv run python` en Windows.
`--kit` acepta la raíz del kit, `datos/` o `datos/csv/`. El entrenamiento admite `--objetivo salidas`
como alternativa a `pedidos`, `--iteraciones` y de 1 a 6 meses. Un horizonte mayor exige más historia:
se rechaza el entrenamiento si no hay suficientes cortes completos; no se reduce la validación en silencio.

Con estos comandos los artefactos se guardan en `backend/artifacts/inventario/2026-09-30/` (excluido de Git). `--modelo` es una carpeta de artefacto concreta en el CLI; si se omite usa `artifacts/inventario` directamente:

- `modelo.txt`: árboles LightGBM, sin pickle ni código ejecutable serializado.
- `metadata.json`: variables, categorías de entrenamiento, corte máximo, objetivo, configuración,
  versiones, huellas SHA-256 y validación. La carga comprueba la huella del modelo.
- `validacion.json`: métricas globales, por corte, horizonte y SKU/bodega.
- `backtest.csv`: predicción, baseline y observación de cada caso de validación.
- `plan.json`: resultado del segundo comando.

Para servir la API desde `backend/`:

```powershell
$env:INVENTARIO_KIT_DIR='../data/Kit_Equipos'
$env:INVENTARIO_MODELO_DIR='./artifacts/inventario'
.venv/Scripts/python.exe -m uvicorn plataforma.app:app --port 8000
```

El plan solo necesita `INVENTARIO_KIT_DIR` y sus artefactos. Para que también funcione **Riesgo de quiebre**, configura la fuente de snapshot (`DATABASE_URL` o `CENTINELA_DATOS=csv` más `KIT_DIR`) según [operación](../../operacion/configuracion.md).

Consulta el plan en Swagger con `GET /inventario/plan`. El análisis de un quiebre usa los proveedores de IA configurados.
Con Docker, configure `KIT_DIR=./data/Kit_Equipos` para la ubicación común de estas guías. Compose monta ese kit y
`backend/artifacts/` en la API como solo lectura. El entrenamiento se ejecuta antes de iniciar la API;
un GET nunca entrena. La imagen incluye `libgomp1`, requerido por LightGBM en Linux. Compose monta los artefactos en `/app/artifacts` y configura `INVENTARIO_MODELO_DIR=/app/artifacts/inventario`; convive con los artefactos de pricing en otra subcarpeta.

## Datos y objetivo

Se leen `inventario_diario`, `pedidos`, `pedidos_detalle`, `productos`, `ordenes_compra` y
`proveedores`. La unión de pedidos con detalle utiliza `pedido_id`; la bodega se toma del pedido
si existe o del mapa ciudad/bodega del generador. Una ciudad desconocida falla explícitamente.
Se rechazan claves duplicadas, cantidades negativas/no finitas, huecos en inventario y series sin
inventario en el corte. Días con inventario pero sin pedidos sí tienen demanda cero.

El objetivo predeterminado es **demanda solicitada bruta**: suma de unidades de pedidos por fecha
de pedido. El kit no tiene fecha de cancelación; filtrar por el estado final `Cancelado` introduciría
información futura. Este objetivo incluye pedidos que acabaron cancelados y puede sobreestimar
consumo neto. `--objetivo salidas` estima demanda atendida, que puede subestimar demanda bajo
quiebres. Ninguno estima ventas perdidas no observadas. Inventario/entradas/salidas son covariables,
no se suman a los pedidos para formar el objetivo.

Los proveedores se cargan como contexto posterior. No entran su identificador, país, lead time,
riesgo ni JEV en el entrenamiento o la predicción. Los identificadores de SKU y bodega sí son categorías.

## Modelo y prevención de data leakage

- Un modelo global directo predice demanda diaria media de cada periodo futuro; se multiplica
  por los días del periodo. No se inventan existencias, entradas ni salidas futuras como features.
- Variables: demanda, ventas monetarias, entradas y salidas acumuladas en 7/14/30/60/90 días;
  tendencias 7 contra 30 y 30 contra 90; inventario al origen; días de historia; mes, día y día de
  semana del origen; mes objetivo, horizonte, días del periodo, SKU, bodega y ABC histórica.
- Features incluyen únicamente eventos hasta el cierre del origen. Las etiquetas empiezan al día
  siguiente. El primer periodo puede ser el resto del mes; los siguientes son meses naturales.
- ABC del kit fue calculada sobre todo el año. Las features reconstruyen ABC con ventas monetarias
  de los 90 días anteriores, agrupadas por SKU y umbrales acumulados 80/95%. La política usa la ABC
  del catálogo en su fecha de foto (última fecha del CSV de inventario); antes usa la ABC reconstruida.
- Se entrenan orígenes semanales y de fin de mes con al menos 90 días de historia. Solo se incluyen
  etiquetas cuyo periodo está completamente observado. El backtest usa orígenes de fin de mes.
- En cada fold, **fin de etiqueta de entrenamiento ≤ origen de validación < inicio del objetivo**.
  La purga considera todos los horizontes. No hay split aleatorio ni aprendizaje de categorías con test.
- Los hiperparámetros son fijos; no se elige configuración usando estos folds. Los horizontes de
  folds sucesivos pueden solaparse: las métricas describen decisiones por origen/horizonte.
- La predicción rechaza un corte anterior a `entrenado_hasta`; para replay se entrena un artefacto
  truncando los datos a ese corte. `INVENTARIO_MODELO_DIR` puede contener un artefacto o una carpeta por
  corte (`<AAAA-MM-DD>/`); el servicio usa el último entrenado hasta el corte pedido. Series con menos de 90 días usan un promedio reciente explícito.
- Una categoría nueva se codifica como desconocida. Los ceros no generan divisiones por cero:
  WAPE/sesgo porcentual son `null` cuando toda la demanda observada es cero.

Implementación con [LightGBM](https://lightgbm.readthedocs.io/en/stable/Python-Intro.html).

## Compras y reajustes

Para cada periodo, la demanda diaria prevista es `demanda_pronosticada / dias_periodo`.

```text
stock_seguridad = ceil(demanda_diaria * cobertura_ABC)
necesidad_neta = demanda_pronosticada + stock_seguridad - inventario_inicial - ordenes_del_periodo
cantidad_recomendada_a_comprar = max(0, ceil(necesidad_neta))
```

Cobertura mínima: A = 10 días, B = 7, C = 5. Las compras y la demanda para el balance se redondean
hacia arriba a unidades enteras. Se expone también la demanda continua del modelo.
El primer periodo usa inventario actual; cada periodo posterior usa el stock final proyectado anterior.
Este saldo supone aplicar las recomendaciones, sin reutilizar el inventario inicial en todos los meses.

La necesidad total antes de descontar OC se distribuye por fecha esperada y `oc_id`:

- **Mantener** cuando la cantidad existente coincide con la asignada (diferencia 0).
- **Aumentar** la última orden del periodo si falta suministro (diferencia positiva).
- **Reducir** el excedente de las últimas órdenes (diferencia negativa).
- **Cancelar** cuando la cantidad recomendada queda en cero (diferencia = −cantidad actual).
- Si no hay OC en ese periodo, se propone `cantidad_orden_nueva`.

`cantidad_recomendada_a_comprar` es compra **adicional**: si se asignó al aumento de una OC,
`cantidad_orden_nueva` vale cero. No deben ejecutarse ambos campos como dos compras separadas.
La suma de OC reajustadas más la nueva orden coincide con `cantidad_total_a_recibir_recomendada`.

Solo se cuentan OC creadas al corte y no recibidas en él. Se deriva el estado de las fechas, no del
campo `estado` final. Una recepción futura no altera la disponibilidad histórica ni adelanta su ETA.
Las OC del kit se reciben completas; no hay eventos de recepción parcial. Para datos con parciales
se necesita extender el adaptador con eventos fechados, antes de utilizar este cálculo de saldos.

Las OC de meses futuros no cubren un mes anterior. Las vencidas se muestran aparte para confirmar
llegada y se excluyen del suministro; comprar sin resolverlas puede duplicar abastecimiento. Las
posteriores al horizonte se conservan, no se cancelan por falta de demanda fuera del plan.
Se advierte de posible quiebre antes de la primera llegada usando demanda diaria uniforme.
El balance es mensual, no un optimizador diario de entregas: no considera lotes mínimos, costes,
caducidad, capacidad ni restricciones contractuales. Las recomendaciones requieren revisión humana. La cobertura ABC se carga del [catálogo de políticas](../../../knowledge/README.md) al corte. Sin una regla vigente para A, B y C, el plan se rechaza; con los documentos actuales esto incluye cortes anteriores al 2026-01-01.

## Contratos y API

- `GET /inventario/modelo`: metadatos del artefacto más reciente, sin filtrar por reloj. `/inventario/plan` elige el compatible con su corte.
- `GET /inventario/plan?corte=2026-09-30&meses=3&sku=P0119&bodega_id=BOD-MDE`:
  plan de la combinación seleccionada. Sin filtros devuelve todas.
- 503 si falta modelo/configuración; 422 si los datos, corte u horizonte no son válidos; 404 si
  la combinación no existe. No se devuelven predicciones ficticias como sustitución del modelo.

`/inventario/modelo` responde 409 si la carga detecta incompatibilidad. Usa un único esquema de carpetas: la raíz de `INVENTARIO_MODELO_DIR` puede contener un artefacto directo o subcarpetas por fecha. Si hay `metadata.json` en la raíz, el cargador la trata como artefacto directo y no busca además en sus subcarpetas. La estructura por fecha de estos comandos permite compartir modelos con el replay de quiebre.

El contrato `backend/contratos/inventario.py` expone inventario actual, OC pendientes totales y
retrasadas, demanda de cada mes, stock inicial/final proyectado, seguridad, compra adicional,
cantidad de orden nueva, total a recibir, reajustes por OC con diferencia exacta y advertencias.
El contrato se exporta según [contratos y API](../../arquitectura/contratos-y-api.md). El corte del endpoint es independiente del reloj. Estos GET no crean alertas, decisiones ni registros de bitácora. La revisión de compras es humana, fuera del flujo de aprobación implementado para alertas.

## Integración posterior con JEV

`planificar(..., dias_adicionales={(sku, bodega): dias})` es el punto de extensión posterior para
incrementar cobertura tras una evaluación externa. Cambiarlo no altera ninguna predicción ni
reentrena el modelo. El plan incluye `contexto_proveedores` y marca si se aplicó ese ajuste.
La API actual usa solo la política ABC; no solicita evaluaciones a JEV.
Dividir una orden entre proveedores o elegir alternativas pertenece a otra capa: este módulo
no inventa proveedores alternativos ni permisos para cancelar órdenes.

## Referencia de validación del kit

El siguiente resultado fue documentado al incorporar inventario (`7ea24b9`); no se volvió a entrenar durante la actualización documental. Los pesos y `validacion.json` no se versionan, por lo que un clon nuevo debe generar y revisar su propio informe.

Entrenamiento de referencia al 2026-09-30: 146.000 registros diarios, 200 SKU, 2 bodegas, 400 series.
Pronósticos disponibles para octubre, noviembre y diciembre de 2026. LightGBM 4.7.0,
semilla 42, 160 iteraciones; parámetros y huella del dataset en el artefacto.

Tres cortes: 2026-04-30, 2026-05-31 y 2026-06-30; 3.600 pronósticos evaluados.

| Métrica por periodo y SKU/bodega | LightGBM | Promedio últimos 30 días |
|---|---:|---:|
| MAE (unidades) | 94,84 | 122,99 |
| RMSE (unidades) | 135,57 | 173,69 |
| WAPE | 32,85% | 42,60% |
| sMAPE | 47,90% | 59,57% |
| Sesgo medio (unidades) | −11,87 | +0,90 |

El modelo mejora el baseline en este backtest; no garantiza esos errores en datos nuevos. El sesgo
negativo indica subestimación media. Un solo año no valida estacionalidad anual recurrente.
Las pruebas cubren mutación de datos futuros, purga temporal, carga/guardado del modelo, cero
demanda, cortes inválidos, cuatro acciones de OC, OC tardías/futuras, arrastre mensual y API.

```powershell
uv run pytest tests/test_inventario.py -q
```
