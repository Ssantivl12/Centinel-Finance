# Módulo de precios y descuentos

Responsable: Lucas Espinoza (Val). Rama: `precios/control-descuentos`. Código: `backend/precios/`.

Vigila el margen y los descuentos, propone un precio nuevo y el descuento máximo por segmento cuando el costo del proveedor sube, y deja la decisión al humano. Produce los contratos de `backend/contratos/` (Alerta, ConsultaRegistrada, DecisionPackage) sin cambiarlos.

## Qué detecta al 2026-09-30

| Alerta | Tipo | Severidad | Impacto | Desde cuándo la ve el reloj |
|---|---|---|---|---|
| PR08 subió 25% el costo de P0001, P0006, P0011 y P0021; P0006 se vende bajo el costo | `alza_costo_sin_ajuste` (`proveedor:PR08`) | crítica | $44,7 M de margen perdido | 2026-08-17, primer día hábil después del alza |
| V03 lleva 14 semanas con 316 líneas sobre el tope sin aprobación | `descuento_fuera_politica` (`vendedor:V03`) | crítica | $8,1 M de descuento en exceso | 2026-07-08, al cumplir 2 semanas |
| P0097 vendido 37,95% bajo la lista en 42 líneas, todas bajo el costo (candidato a oculto) | `precio_fuera_lista` (`sku:P0097:precio`) | crítica | $4,8 M de diferencia | desde 2026-09-01 |

Solo esas tres van a la Bandeja. La deriva mensual de costos de otros 20 proveedores (más de 5% acumulado desde la lista de enero, sin un salto) va al Digest: incumple OPE-POL-007 §4, pero no es urgente. Las ventas bajo costo se atribuyen a su causa y se fusionan por `clave_causa` con la alerta de esa causa.

## Cómo encaja con el plan

| Capa del plan | En este módulo | Archivo |
|---|---|---|
| 1. Datos | 6 vistas nuevas de solo lectura para `centinela_ro`, sin nombres de personas | `infra/db/02_vistas_precios.sql` |
| Consultas con nombre | 17 consultas del catálogo + el cálculo del modelo, todas como `ConsultaRegistrada` con `query_id` y `sql_hash`; filtran por la fecha de corte que reciben (sin fuga de futuro) | `precios/consultas.py` |
| 3. Vigía | 4 detectores determinísticos y fusión por `clave_causa` | `precios/detectores.py` |
| 4. Orquestador | Grafo LangGraph: evidencia → analista ⇄ verificador (1 reintento) → estrategia → paquete | `precios/grafo.py`, `precios/agentes.py` |
| Motor de impacto | Elasticidad por línea (log-log con efectos fijos + a priori) y opciones de precio A/B/C/D; descuento máximo por segmento | `precios/modelo.py`, `precios/acciones.py` |
| 5. Decisión y ejecución | Catálogo de acciones, guardrails de `editar`, efectos en borrador con clave de idempotencia | `precios/acciones.py`, `precios/ejecutor.py` |
| Chat | Disparador 2: «¿la ganancia está en peligro?» con cifras y `query_id` (forma de `chat_fin`) | `precios/chat.py` |
| Fachada | Lo que llaman plataforma y agentes | `precios/servicio.py` |

El módulo usa el [selector de proveedor](../../../backend/agentes/modelos.py) de `CENTINELA_IA`. El código calcula los importes y comprueba las cifras del análisis. Si falta la clave del proveedor seleccionado, se usan plantillas locales.

## Decisión del gerente

| Lo que quiere el gerente | Contrato actual | Función |
|---|---|---|
| Sí | `aprobar` + `accion_id` | `ModuloPrecios.efectos()` da las filas para el sandbox |
| No | `rechazar` + motivo | sin efecto |
| Ajustar el precio o los topes | `editar` + `parametros` (`precios`, `alza_maxima_pct`, `margen_objetivo_pct`) | `ModuloPrecios.editar()` recalcula y aplica guardrails |
| Volver al paso de estrategia | falta una ruta en la API (por ejemplo `POST /alertas/{id}/regenerar`) | `ModuloPrecios.regenerar()` sube `version_paquete` |

## Probar

Requisitos: `uv`, y el kit descomprimido en `data/Kit_Equipos/` (como dice el README).

En una sesión nueva de PowerShell 7.5 o posterior, ejecuta el recorrido con CSV y plantillas locales. Las pruebas de este módulo se omiten si falta el kit.

```powershell
Set-Location backend
uv sync --frozen --python 3.12
$env:CENTINELA_ENV_FILE=''
$env:DATABASE_URL=''
$env:APP_DATABASE_URL=''
$env:ANTHROPIC_API_KEY=''
$env:OPENAI_API_KEY=''
$env:TYPESAFE_API_KEY=''
$env:KIT_DIR=(Resolve-Path '../data/Kit_Equipos').Path
uv run --frozen --python 3.12 pytest -q tests/test_precios.py
uv run --frozen --python 3.12 python -m evaluacion.arnes_precios
uv run --frozen --python 3.12 python herramientas/generar_datos_precios.py --combinar
$env:CENTINELA_DATOS_EJEMPLO='plataforma/datos_precios.json'
uv run --frozen --python 3.12 uvicorn plataforma.app:app --reload --port 8000
```

Consulta los expedientes en Swagger, en <http://localhost:8000/docs>.

Para usar PostgreSQL, define `DATABASE_URL` con el rol `centinela_ro` antes de generar los ejemplos. La inicialización de un volumen nuevo instala [las vistas de precios](../../../infra/db/02_vistas_precios.sql). En un volumen existente, comprueba que estén instaladas y aplica ese script con el rol de migraciones si faltan. Conserva el volumen y su historial.

## Pendientes para otros roles

- **Plataforma:** llamar a `ModuloPrecios.detectar(fecha)` desde `/simulacion/avanzar` y `proponer()` en segundo plano; ruta para `regenerar`; tablas sandbox `precio_lista_borrador`, `descuento_maximo_borrador`, `revision_vendedor`, `regla_cotizador`, `tarea`.
- **Agentes:** montar los nodos de `precios/grafo.py` como subgrafo con el checkpointer; reemplazar `politicas.para_alerta` por el RAG en pgvector; decisor Jev (`recomendacion.decisor` queda vacío).
- **Datos:** revisar si el motor de riesgo global puede reutilizar `detectores.fusionar`.
- **Negocio/PM:** revisar el catálogo de acciones y los umbrales de `precios/config.py` (alza máxima de una vez 20%, colchón de margen 1 punto).

## Refuerzos contra alucinación, sobreajuste y subajuste

**Alucinación (el modelo de lenguaje):**

- El modelo nunca calcula: recibe evidencia ya calculada, delimitada como datos, con `temperature=0`.
- El verificador rechaza el texto que:
  - cite un número que no está en la consulta, con la tolerancia que implica cómo está escrito ("44,7 millones" admite ±50.000; "44,8 millones" para 44.697.849 falla);
  - declare un valor que no escribe, o deje una afirmación sin valores;
  - mencione un SKU, proveedor, vendedor, cliente o fecha que no esté en la evidencia;
  - cite una política o sección que no se le entregó;
  - pase de 90 palabras.
- Analista y estratega se verifican por separado. Tras un reintento fallido se usa la plantilla y queda escrito en los riesgos.

**Sobreajuste y subajuste (el modelo de precio):**

- La elasticidad usa error estándar robusto (HC1).
- Solo se usa si el término de precio mejora el error fuera de muestra en los últimos 2 meses frente al mismo modelo sin precio, si hay al menos 200 observaciones y si el precio varía dentro de cada producto. Si no, manda el a priori.
- Las pruebas con datos sintéticos comprueban las dos caras:
  - con elasticidad real −1,8 el modelo la recupera (no hay subajuste);
  - sin relación precio-demanda la descarta (no hay sobreajuste).
- Cada alternativa de precio trae una prueba de sensibilidad: la utilidad con la elasticidad ±2 desvíos. Si con el extremo pierde frente a mantener, lo dice en sus riesgos.
- La demanda base amplía su ventana hasta tener al menos 8 líneas de venta.

**Sobreajuste de los detectores al dataset oficial:**

- Los umbrales salen de las políticas (5%, 10 días hábiles, 2 semanas), no se ajustaron a los datos.
- El arnés `evaluacion/arnes_precios.py` genera datasets con otras semillas del generador del kit e inyecta un precio mal cargado al azar. Luego mide precisión, recall, falsas alarmas en un periodo tranquilo y días hasta detectar.
- Resultado con las semillas 7, 11, 23, 42 y 101: precisión 100%, recall 100%, cero falsas alarmas, detección el mismo día o al siguiente.

## Límites conocidos

- El dataset es sintético y la demanda no reacciona al precio. La validación fuera de muestra lo detecta (el precio no mejora la predicción), así que se usa el a priori de −1,0 y el rango de sensibilidad va de −2,0 a −0,2. Con datos reales, el modelo aprenderá la elasticidad si de verdad la hay.
- `pedidos.estado` es una foto del último día (plan 5.1): se excluyen los cancelados igual que `v_ventas`.
