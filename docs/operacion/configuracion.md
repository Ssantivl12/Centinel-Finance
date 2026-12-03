# Operación y validación

Los comandos PowerShell parten de la raíz salvo indicación. Usa Docker Compose para Postgres y Python 3.12+ con `uv` para desarrollo local.

## Rutas y variables

El ejemplo común de estas guías sitúa el kit en `data/Kit_Equipos`. El kit no se versiona y no está incluido en este checkout: descomprímelo allí o ajusta las rutas a su ubicación real. Los comandos no presuponen las carpetas usadas en revisiones anteriores.

`KIT_DIR` en Compose es relativo a la raíz del proyecto. En un proceso Python, las rutas relativas son relativas a su directorio de ejecución. Por eso `./data/Kit_Equipos` en el `.env` de Compose no equivale a la misma ruta al ejecutar desde `backend/`. Para procesos locales, una ruta absoluta evita esa diferencia.

| Variable | Uso real |
|---|---|
| `KIT_DIR` | Montaje en Compose; raíz CSV de los snapshots comerciales y pricing; respaldo de `INVENTARIO_KIT_DIR` |
| `CENTINELA_DATOS=csv` | Selecciona CSV para snapshots y pricing; necesita `KIT_DIR`. No desactiva el Vigía SQL si `DATABASE_URL` sigue definida |
| `DATABASE_URL` | Lectura analítica con `centinela_ro`; necesaria para mora SQL |
| `APP_DATABASE_URL` | Persistencia y checkpoints; vacía/ausente deja estado en memoria |
| `MIGRATION_DATABASE_URL` | DDL del esquema de aplicación, vistas recientes y checkpoints |
| `POSTGRES_PASSWORD`, `CENTINELA_RO_PASSWORD`, `CENTINELA_APP_PASSWORD` | Credenciales distintas para administración, lectura y aplicación |
| `DB_PORT` | Puerto del host; ajusta también las tres URL locales si lo cambias |
| `ANTHROPIC_API_KEY` | Habilita agentes y el asistente del chat si hay una fuente; no hace falta para reglas, pricing o inventario |
| `ANTHROPIC_WORKSPACE_ID` | Obligatoria con claves de organización (`sk-ant-usr-…`), que exigen elegir workspace en cada solicitud; se envía como encabezado `anthropic-workspace-id` |
| `TYPESAFE_API_KEY`, `JEV_MODEL` | Decisor JEV opcional; en quiebre de stock también valida el peligro y evalúa éxito/riesgo de cada opción. Sin clave responde el respaldo Claude y el expediente lo indica |
| `PRICING_MODEL_DIR` | Raíz de artefactos por corte o un artefacto concreto; por defecto `backend/artifacts/pricing` |
| `INVENTARIO_KIT_DIR` | Fuente CSV de inventario; prevalece sobre `KIT_DIR` |
| `INVENTARIO_MODELO_DIR` | Artefacto LightGBM o una carpeta por corte (`<AAAA-MM-DD>/`); se usa el último entrenado hasta el corte. Por defecto `backend/artifacts/inventario` |
| `CORS_ORIGINS` | Orígenes permitidos por la API; predeterminado `http://localhost:3000` |
| `MARGEN_SIMULACION_PRICING` | `0` desactiva el anexo CatBoost del análisis de margen; no desactiva el simulador independiente |
| `POLITICAS_DIR` | Catálogo JSONL; vacío usa `knowledge/Vectorizable`. Debe ser válido al importar los agentes |
| `POLITICAS_BUSQUEDA` | `catalogo` por defecto; `pgvector` requiere modelo local, migración e índice preparado |
| `POLITICAS_MODELO_CACHE` | Caché del modelo de embeddings; por defecto `backend/artifacts/politicas/modelo` |
| `POLITICAS_DATABASE_URL` | Lectura del índice; vacío reutiliza `DATABASE_URL` |
| `CENTINELA_ENV_FILE` | Archivo que la API carga al arrancar; por defecto el `.env` de la raíz. Vacío desactiva la carga (las pruebas lo hacen) |
| `POLITICAS_INDEX_DATABASE_URL` | Escritura del índice por CLI; vacío reutiliza `APP_DATABASE_URL` |

Compose configura explícitamente las URL internas, rutas del kit y modelos. No pasa automáticamente todas las variables de `.env` a la API. Para probar CSV usa el proceso local descrito abajo. Usa claves URL-encoded en las URL de conexión locales.

La [guía de políticas](../knowledge/README.md) detalla la preparación vectorial. Mantén `POLITICAS_BUSQUEDA=catalogo` para el recorrido completo de cartera: faltan los mapeos vectoriales de `cartera_vencida`, `sobrecupo` y `concentracion_cartera`.

## Docker Compose

Copia `.env.example` a `.env` una sola vez y edítalo antes de arrancar:

```powershell
docker compose up --build
```

Compose levanta `db`, `migraciones` y `api`. La API escucha en el puerto 8000 y publica Swagger en `/docs`. Un volumen nuevo ejecuta los siguientes scripts.

| Script | Resultado |
|---|---|
| `01_cargar_kit.sh` | Carga tablas/vistas del kit, instala vector en `public` y crea el rol de lectura |
| `02_vistas_agentes.sql` | Proyecciones para consultas de mora |
| `03_vistas_clientes.sql` | Proyecciones para Snapshot comercial |
| `04_plataforma.sql` | Estado, auditoría y archivo de simulaciones |
| `05_rol_aplicacion.sh` | Rol de escritura de aplicación separado |
| `06_churn_dimensiones.sql` | Canal y proveedor en vistas comerciales |
| `07_vistas_pricing.sql` | Ocho proyecciones de pricing |
| `08_politicas_vector.sql` | Esquema `centinela_conocimiento` para políticas con pgvector |

El servicio `migraciones` reaplica `02`, `03`, `04`, `06`, `07` y `08` y prepara checkpoints. Los scripts son idempotentes y el orden no importa entre `03` y `06` (definen las mismas vistas), así que `docker compose run --rm migraciones` pone al día un volumen creado antes de cualquiera de ellos. `08` mueve pgvector a `public` si un volumen antiguo lo tenía en `centinela`. Solo `01` y `05` corren únicamente al crear el volumen: el rol `centinela_app` de un volumen antiguo se crea a mano, y solo hace falta con `APP_DATABASE_URL`.

Si una vista falta, la API responde 503 `datos_no_disponibles` con la causa y la indicación de migrar, en vez de un 500.

Los pesos se entrenan fuera de las peticiones y se montan desde `backend/artifacts` en `/app/artifacts`, solo lectura. Inventario lee `/kit`; pricing usa PostgreSQL en este Compose. Cambiar una contraseña del `.env` no altera un rol ya creado en el volumen.

`docker compose down` conserva datos. `docker compose down -v` borra la base local y su estado de aplicación; Úsalo únicamente si quieres recrearlos desde cero.

## Desarrollo local con Postgres

Desde la raíz, con `.env` configurado:

```powershell
docker compose up -d db
docker compose run --rm migraciones
Set-Location backend
uv sync --locked
uv run --env-file ../.env uvicorn plataforma.app:app --reload --port 8000
```

Si ya tienes `backend/.venv` y no usas `uv`, arranca desde `backend/` con:

```powershell
.\.venv\Scripts\python.exe -m uvicorn plataforma.app:app --env-file ..\.env --host 127.0.0.1 --port 8000
```

La API carga el `.env` de la raíz al importarse, sin pisar variables ya definidas en el proceso, así que `--env-file` es opcional; guardar cambios en `.env` requiere reiniciar la API. Con una base remota ya cargada, usa sus URLs del `.env` y omite el arranque de la base local de Compose.

Abre Swagger en <http://127.0.0.1:8000/docs> o consulta el reloj con `GET /simulacion`.

Ajusta `INVENTARIO_KIT_DIR` del `.env`: el valor de ejemplo `../Kit_Equipos` solo sirve si esa carpeta existe desde `backend/`. La configuración PostgreSQL no proporciona a inventario sus CSV.

## Replay CSV sin base ni llamadas de modelos

Desde `backend/`, para un kit en la ubicación común:

```powershell
uv sync --locked
$env:CENTINELA_DATOS='csv'
$env:KIT_DIR=(Resolve-Path '../data/Kit_Equipos').Path
$env:INVENTARIO_KIT_DIR=$env:KIT_DIR
$env:DATABASE_URL=''
$env:APP_DATABASE_URL=''
$env:ANTHROPIC_API_KEY=''
$env:TYPESAFE_API_KEY=''
$env:POLITICAS_BUSQUEDA='catalogo'
uv run uvicorn plataforma.app:app --reload --port 8000
```

Este comando no carga `.env` y limpia las conexiones/claves que podrían heredarse del proceso. Cambia `Resolve-Path` si el kit está en otra carpeta. Los detectores de snapshot funcionan sin LLM; `analizar` responde 503 sin clave. Cartera no se detecta en este modo y `/cartera/control` devuelve 503 `sin_base`. Pricing y el plan de inventario necesitan artefactos; el control de quiebre puede usar un promedio histórico cuando no tiene modelo compatible.

## Recorrido y modelos

1. Consulta `GET /simulacion`. Con fuente, la API opera al último día con datos (2026-09-30): al arrancar, un estado anterior (una instalación nueva empieza en 2025-10-01) se lleva a ese día con una sola detección, Vigía SQL de cartera incluido, y las alertas nuevas de Bandeja pasan a análisis. `POST /corte/actualizar` repite la revisión sin duplicar causas.
2. Para replay en otra fecha, `POST /simulacion/reiniciar?dia=2026-09-30` reinicia el estado; después `POST /simulacion/evaluar` barre churn, descuentos, margen, quiebre y ventas bajo costo al corte. Reiniciar no barre por sí solo. Para incluir cartera al cierre, reinicia en 2026-09-29 y avanza un día con PostgreSQL disponible.
3. `POST /simulacion/avanzar?dias=1` avanza y barre; `GET /alertas` muestra Bandeja/Digest. Con orquestador, las nuevas alertas de Bandeja pueden generar llamadas de modelos automáticamente.
4. El detalle permite analizar, decidir y consultar evidencia. Churn y cartera verifican resultados a 7/30/60 días desde la ejecución; los contactos comerciales se registran aparte. Revisa [contratos y API](contratos-y-api.md).
5. Entrena y simula [pricing](escenarios/pricing/README.md), y entrena/consulta [inventario](escenarios/inventario/README.md), siguiendo los cortes de sus artefactos.

El Vigía SQL crea IDs `A-…` al avanzar; no asumas un número fijo: consulta tipo y cliente en la respuesta. `M-…` corresponde al detector de mora por snapshot usado fuera de línea. Al avanzar varios días, cartera se evalúa solo en el último, mientras los snapshots se barren día a día. Para reproducir la fecha exacta de la primera alerta financiera avanza de a un día. Sigue la [demo integrada](demo-cinco-minutos.md).

## Comprobaciones

Desde `backend/`:

```powershell
uv run pytest -q
uv lock --check
uv run python -m herramientas.evaluar_churn --kit ../data/Kit_Equipos --corte 2026-09-30
```

Para ejecutar las pruebas de PostgreSQL, carga kit/vistas en una instancia de pruebas y configura su `DATABASE_URL`. El comando `uv run --env-file ../.env pytest -q -m db` solo corresponde si ese `.env` apunta al entorno de pruebas: `conftest.py` reinicia el almacén y no debe tomar `APP_DATABASE_URL` del estado que quieras conservar. Las pruebas de persistencia usan además `TEST_APP_ADMIN_URL` con bases desechables; las vectoriales, `POLITICAS_TEST_DATABASE_URL` en una base dedicada. La falta de esas conexiones produce omisiones, no validación de integración.

La [matriz de cumplimiento](../reto/cumplimiento-kit.md) conserva resultados históricos y sus exclusiones. Las [simulaciones por API](../README.md#simulaciones-por-api) tienen pruebas específicas para sus datos sintéticos.

## Diagnóstico habitual

| Síntoma | Revisión |
|---|---|
| `configure DATABASE_URL` aunque está en `.env` | La API lee el `.env` de la raíz al arrancar. Reiníciala tras editarlo. Si persiste, comprueba si el proceso define la variable como vacía o si `CENTINELA_ENV_FILE` apunta a otro archivo |
| `UndefinedTable` después de conectar PostgreSQL | Faltan vistas o tablas de la versión actual. Desde `backend/`, ejecuta `uv run --env-file ../.env python -m herramientas.migrar_plataforma` contra la base indicada en `MIGRATION_DATABASE_URL`; no vuelve a cargar los datos del kit |
| Expedientes de Bandeja en «Error» con `La API de Claude respondió 401` | `ANTHROPIC_API_KEY` inválida o revocada. Corrígela en `.env`, reinicia la API y llama a `POST /corte/actualizar` para reintentar |
| Bandeja vacía al arrancar con fuente | Revisa el log de detección y la conexión a la base. Usa `POST /corte/actualizar` para reintentar |
| Pricing/inventario responde 503 | Entrenar modelo y comprobar rutas/montajes; no basta con tener los CSV |
| Pricing responde 409 | `fecha_corte` debe coincidir con el reloj |
| Inventario rechaza un corte anterior | Entrenar un modelo para ese replay; no usar etiquetas del futuro |
| No aparecen alertas de cartera al evaluar CSV | La detección financiera en vivo requiere `DATABASE_URL` y avanzar el reloj; CSV solo aporta evidencia de respaldo y evaluación fuera de línea |
| La API no arranca con un catálogo alternativo | Valida `POLITICAS_DIR` antes del arranque; los agentes cargan políticas durante la importación |
| Error al analizar cartera con pgvector | Usa `POLITICAS_BUSQUEDA=catalogo`; los tres tipos adicionales de cartera aún no tienen mapeo vectorial |
| Modelo incompatible | El esquema de features o la huella no coincide; reentrenar con la versión actual |
| API local no encuentra kit/modelo | Las rutas se resuelven desde el proceso, no desde el archivo `.env` |
