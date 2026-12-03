# Centinela

Centinela vigila la operación comercial y financiera de Distribuidora Andina, una distribuidora mayorista colombiana cuyos datos vienen en el kit del Hackatón By Paseo. Detecta los problemas que piden una decisión, los investiga con evidencia y prepara una propuesta que una persona de la gerencia aprueba, edita o rechaza.

Nada se ejecuta sin aprobación. Lo que se ejecuta son tareas y borradores: Centinela no escribe en el ERP, no cambia precios ni emite órdenes de compra.

## Qué resuelve

| Módulo | Qué detecta o calcula | Qué entrega | Guía |
|---|---|---|---|
| Fuga de clientes | Clientes que dejaron de comprar a su ritmo habitual o compran cada vez menos | Investigación, plan comercial y seguimiento a 7, 30 y 60 días | [churn](docs/modulos/churn/README.md) |
| Mora y cartera | Días de pago al alza, vencido por tramo, sobrecupo y concentración (FIN-POL-004) | Acción de cobro según el tramo y verificación del recaudo | [cartera](docs/modulos/cartera/README.md) |
| Descuentos | Vendedores que superan cada semana los topes de COM-POL-002 | PASA / NO PASA, medidas de la política y evaluación del beneficio | [descuentos](docs/modulos/descuentos/README.md) |
| Ventas bajo costo | Líneas facturadas por debajo del costo | Aviso inmediato e informe al gerente | [ventas bajo costo](docs/modulos/ventas-bajo-costo/README.md) |
| Erosión del margen | Alzas de costo sin revisión de precio, precios bajo la lista y caídas de margen por línea (OPE-POL-007) | Precio propuesto con piso de margen y puente contable de la caída | [margen](docs/modulos/margen/README.md) |
| Quiebre de stock | SKU y bodegas bajo la cobertura mínima u órdenes de compra vencidas | Opciones de proveedor con riesgo y beneficio | [quiebre](docs/modulos/quiebre/README.md) |
| Pricing | Simulación a petición ante un costo nuevo (CatBoost) | Precio recomendado o razón por la que no hay uno viable | [pricing](docs/modulos/pricing/README.md) |
| Inventario | Pronóstico mensual de demanda (LightGBM) | Plan de compras y reajuste de órdenes abiertas | [inventario](docs/modulos/inventario/README.md) |
| Asistente | Preguntas sobre políticas, datos y alertas | Respuestas con cifras verificadas y consultas de solo lectura | [asistente](docs/modulos/asistente/README.md) |

La API expone los expedientes de Bandeja y Digest, la bitácora con cadena de huellas, la configuración de reglas y el consumo de IA. Explora sus operaciones en Swagger (`/docs`).

## Cómo funciona

```mermaid
flowchart LR
    D[(Datos al corte<br/>PostgreSQL o CSV)] --> V[Detectores con<br/>reglas de política]
    V --> B[Bandeja y Digest]
    B --> A[Agentes: evidencia, Analista,<br/>Estratega y verificador]
    A --> J[Decisor JEV<br/>o respaldo Claude]
    J --> H{Gerencia}
    H -->|aprueba| E[Ejecutor: tareas<br/>y borradores]
    H -->|edita o rechaza| M[Memoria de decisiones]
    M --> A
    E --> S[Seguimiento a 7, 30 y 60 días]
```

1. **Corte.** Al arrancar, la API lleva el estado al último día con datos (2026-09-30) y corre todos los detectores. `POST /corte/actualizar` repite la revisión sin duplicar alertas.
2. **Detección.** Reglas en Python y SQL aplican las políticas del kit. Un modelo de lenguaje nunca decide si hay alerta. Los casos que piden decisión van a la Bandeja; los avisos rutinarios, al Digest.
3. **Investigación.** Cada alerta de Bandeja se analiza sola. Las consultas son fijas y quedan registradas con su corte y su huella. El Analista (Claude) explica qué pasó. El Estratega elige entre las acciones que la política permite y cuyos importes calcula Python. Un verificador rechaza cualquier cifra que no esté en la evidencia. JEV, de TypeSafe, evalúa la propuesta; si no responde, la evalúa Claude.
4. **Decisión.** La gerencia aprueba, edita o rechaza con un motivo. Las decisiones anteriores en casos parecidos se entregan a los agentes como criterio para los análisis siguientes.
5. **Ejecución y seguimiento.** Aprobar genera tareas y borradores. En churn y cartera, un monitor revisa el resultado a 7, 30 y 60 días de la ejecución.

El detalle está en [arquitectura](docs/arquitectura/README.md).

## Requisitos

| Necesitas | Para qué |
|---|---|
| El kit `Kit_Equipos` descomprimido, con `datos/sql` y `datos/csv` | Cargar la base y entrenar los modelos. No se versiona en Git |
| Docker Desktop con Compose v2 | Levantar todo con un comando, o solo la base para desarrollo |
| Python 3.12 o 3.13 y [uv](https://docs.astral.sh/uv/) | Backend local y entrenamiento de modelos (`python -m pip install uv` si no lo tienes) |
| `ANTHROPIC_API_KEY` | Agentes, asistente e informes. Sin ella la detección funciona, pero no hay análisis |
| `TYPESAFE_API_KEY` (opcional) | Decisor JEV. Sin ella evalúa el respaldo de Claude y el expediente lo indica |

## Arranque rápido con Docker

Desde la raíz del repositorio, en PowerShell:

1. Descomprime el kit para que exista `data/Kit_Equipos/datos/sql/01_esquema.sql`. Si lo tienes en otra carpeta, cambia `KIT_DIR` en el `.env`.
2. Crea el `.env` y edítalo:

   ```powershell
   Copy-Item .env.example .env
   ```

   Cambia las tres contraseñas (`POSTGRES_PASSWORD`, `CENTINELA_RO_PASSWORD`, `CENTINELA_APP_PASSWORD`) y pon `ANTHROPIC_API_KEY`. Si la clave empieza por `sk-ant-usr-` (clave de organización), agrega también `ANTHROPIC_WORKSPACE_ID`. `TYPESAFE_API_KEY` es opcional.
3. Entrena los modelos de pricing e inventario con los comandos de [Modelos entrenados](#modelos-entrenados). Es opcional, pero sin ellos el simulador de precios y el plan de compras responden 503.
4. Levanta todo:

   ```powershell
   docker compose up --build
   ```

5. Abre Swagger en <http://localhost:8000/docs>.

La primera vez, la base carga el kit y aplica las migraciones; tarda unos minutos. Después, la API lleva el estado al 2026-09-30, detecta las alertas y empieza a analizar las de Bandeja en segundo plano. Los expedientes pasan de «En análisis» a «Propuesta» a medida que terminan.

Esos análisis hacen llamadas reales y pagas a Claude y JEV. Como referencia, tras analizar los 12 expedientes de Bandeja de la base completa, el registro de consumo indicó unos 2 USD de Claude y menos de un centavo de JEV. Consulta `GET /consumo-ia` para ver el consumo registrado.

`docker compose down` detiene los servicios y conserva los datos. `docker compose down -v` borra también la base y el estado de la aplicación.

## Desarrollo local

Ejecuta la API en tu máquina con recarga automática. La API lee el `.env` de la raíz al arrancar.

### 1. Base de datos

Elige una opción:

- **Base de Compose (recomendada).** Levanta solo PostgreSQL con el kit y aplica las migraciones. Las URL de ejemplo del `.env` ya apuntan a `localhost:5432`; si cambias `DB_PORT`, cámbialo también en las tres URL.

  ```powershell
  docker compose up -d db
  docker compose run --rm migraciones
  ```

- **Una base existente con el kit ya cargado.** Pon sus URL en `DATABASE_URL`, `APP_DATABASE_URL` y `MIGRATION_DATABASE_URL`, y aplica las migraciones desde `backend/`:

  ```powershell
  uv run --env-file ../.env python -m herramientas.migrar_plataforma
  ```

  Si la base la comparten otros entornos, ten en cuenta que el estado de la aplicación también es compartido.

- **Sin base, con los CSV del kit.** Funcionan churn, descuentos, margen, quiebre y ventas bajo costo. No hay detección de cartera y el estado se pierde al reiniciar. Los comandos están en [configuración del replay CSV](docs/operacion/configuracion.md#replay-csv-sin-base-ni-llamadas-de-modelos).

### 2. Backend

```powershell
Set-Location backend
uv sync --locked
uv run uvicorn plataforma.app:app --reload --port 8000
```

`uv sync` crea `backend/.venv` con las versiones de `uv.lock`. Las rutas relativas del `.env` se resuelven desde la carpeta donde corre el proceso, que aquí es `backend/`: usa `../data/Kit_Equipos` o rutas absolutas para `INVENTARIO_KIT_DIR`, `PRICING_MODEL_DIR` e `INVENTARIO_MODELO_DIR`.

### 3. Comprobar

```powershell
Invoke-RestMethod http://localhost:8000/simulacion
```

Con el kit al día, `fecha_simulada` debe ser `2026-09-30`. En Swagger puedes consultar `GET /alertas?bandeja=bandeja` y leer un expediente con `GET /alertas/{alert_id}`.

Para probar Cotizaciones, Churn o Cartera con datos sintéticos, usa el [índice de simulaciones](docs/README.md#simulaciones-por-api). Los recorridos incluyen los comandos y fechas de la demo.

## Modelos entrenados

Los pesos no van en Git ni en las imágenes. Se entrenan una vez, desde `backend/`, y quedan en `backend/artifacts/`, que Compose monta en la API como solo lectura. Hay dos cortes por modelo porque cada análisis usa el último entrenado hasta su fecha, sin datos del futuro.

```powershell
Set-Location backend
uv run python -m herramientas.pricing entrenar --kit ../data/Kit_Equipos --corte 2026-08-14
uv run python -m herramientas.pricing entrenar --kit ../data/Kit_Equipos --corte 2026-09-30
uv run python -m herramientas.inventario entrenar --kit ../data/Kit_Equipos --corte 2026-07-31 --meses 2 --folds 3 --modelo artifacts/inventario/2026-07-31
uv run python -m herramientas.inventario entrenar --kit ../data/Kit_Equipos --corte 2026-09-30 --meses 3 --folds 3 --modelo artifacts/inventario/2026-09-30
```

Sin modelo de inventario, el control de quiebre usa el promedio de 30 días y lo declara. La búsqueda semántica de políticas usa embeddings locales con pgvector; sin índice, el asistente busca por texto y los agentes usan el catálogo completo. [Modelos y artefactos](docs/operacion/modelos-y-artefactos.md) explica cómo prepararlos.

## Configuración

El `.env` de la raíz configura todo. [.env.example](.env.example) trae cada variable comentada, y [Configuración](docs/operacion/configuracion.md) explica qué hace cada una y qué pasa si falta.

| Variable | Si falta |
|---|---|
| `DATABASE_URL` | La detección financiera del kit requiere PostgreSQL. Con `CENTINELA_DATOS=csv` y `KIT_DIR` los demás detectores leen los CSV; sin fuente, la API carga los expedientes de ejemplo |
| `APP_DATABASE_URL` | El estado, la bitácora y la cola de análisis viven en memoria y se pierden al reiniciar la API |
| `ANTHROPIC_API_KEY` | Las alertas se detectan, pero no se analizan; el asistente responde solo con su catálogo de consultas |
| `TYPESAFE_API_KEY` | El decisor es Claude en lugar de JEV |
| `INVENTARIO_KIT_DIR` | Se usa `KIT_DIR`; si tampoco apunta al kit, no hay plan de compras ni control de quiebre |

## Pruebas

```powershell
Set-Location backend
uv run pytest -q
```

Las pruebas del backend no leen el `.env` ni llaman a proveedores de IA. Las marcadas `db` necesitan una base PostgreSQL desechable y se omiten sin ella. Nunca las apuntes a una base cuyo estado quieras conservar. Los detalles están en [Comprobaciones](docs/operacion/configuracion.md#comprobaciones).

## Estructura del repositorio

| Ruta | Contenido |
|---|---|
| `backend/plataforma/` | API FastAPI, estado, persistencia, cola de trabajos, eventos en vivo y bitácora |
| `backend/datos/` | Lectura de datos al corte (CSV o vistas) y cálculos de cada control |
| `backend/vigia/` | Detectores y monitor de resultados |
| `backend/agentes/` | Grafo de agentes, roles, verificador, decisor, ejecutor, memoria de decisiones y asistente |
| `backend/conocimiento/` | Catálogo de políticas, embeddings y búsqueda en pgvector |
| `backend/pricing/`, `backend/inventario/` | Modelos CatBoost y LightGBM con sus servicios |
| `backend/precios/` | Módulo independiente de precios y descuentos, sin conectar a la API |
| `backend/contratos/` | Modelos Pydantic: la fuente de los contratos de la API |
| `backend/herramientas/` | CLI de entrenamiento, evaluación, migración y políticas |
| `infra/db/` | Carga del kit, roles, vistas y esquema de la aplicación |
| `knowledge/` | Políticas en PDF y en JSONL para los agentes |
| `docs/` | Documentación por arquitectura, módulos y operación |

## Documentación

[docs/README.md](docs/README.md) es el índice. Atajos:

- [Arquitectura](docs/arquitectura/README.md): cómo encajan datos, detectores, agentes y API.
- [Módulos](docs/modulos/README.md): cada problema de negocio, sus reglas, su evidencia y sus límites.
- [Operación](docs/operacion/configuracion.md): configuración, Docker, desarrollo local, modelos, pruebas y diagnóstico.
- [Contratos y API](docs/arquitectura/contratos-y-api.md): endpoints, estados y eventos.
- [Estado y pendientes](docs/estado-y-pendientes.md): qué falta y qué límites conocidos tiene.

Los datos del kit son sintéticos y cubren del 2025-10-01 al 2026-09-30, en pesos colombianos. Dinero expuesto, ganancia estimada y efecto de una acción son cosas distintas; cada módulo documenta sus supuestos.
