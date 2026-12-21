# Centinel Finance

**¿Pagarías un envío urgente para adelantar 91 unidades de un pedido?** Centinel permite investigar una alerta y comparar qué ocurre si la distribuidora espera o autoriza el envío. Cada decisión usa solo los datos disponibles en ese momento.

[Ver el caso sin instalar](#un-pedido-dos-decisiones) · [Probar la demo](#probar-la-demostración) · [Ver resultados](#resultados-de-la-evaluación) · [Comprobar la recuperación](#recuperación-ante-fallos) · [Documentación](docs/README.md)

## Un pedido, dos decisiones

En la orden **OC-001448** de Distribuidora Andina, una mayorista ficticia, el proveedor entregó solo una parte del pedido. Compras necesita saber cuántas unidades faltan y cuánto cuesta adelantarlas. Gerencia decide si acepta el sobrecosto.

![La misma orden doce horas después. Si se espera, faltan 91 unidades. Con el envío urgente, se reciben las 91 por 54.600 pesos colombianos.](docs/reto/comparacion-planta.png)

| A las 12 horas | Unidades pendientes | Flete adicional |
|---|---:|---:|
| Esperar al proveedor | 91 | $0 COP |
| Autorizar el envío urgente | 0 | $54.600 COP |
| Autorizarlo en condiciones adversas | 46 | $27.000 COP |

En condiciones adversas solo se adelantan 45 unidades. El simulador conserva la operación original y permite cambiar un supuesto para observar su efecto. Los importes son costos simulados. El ejercicio deja abierta la pregunta de si el cliente volverá a comprar.

[Ver cómo se investiga una alerta](docs/reto/arquitectura-demo.png) · [Ver el caso guiado](docs/reto/decisiones.png) · [Explorar los seis escenarios](apps/simulador-web/README.md#de-la-señal-a-la-consecuencia)

## Probar la demostración

La demo usa datos sintéticos y reglas locales. **Funciona sin claves, llamadas a modelos, PostgreSQL ni el kit de la hackatón.** Elige una de estas dos formas de arrancarla desde la raíz del repositorio.

### Con Docker

Con Docker Compose y contenedores Linux, ejecuta un solo comando. La imagen compila la web y arranca el servidor en el puerto 8010. Puedes dejar `.env` sin crear.

```powershell
docker compose -f compose.demo.yml up --build
```

Cuando aparezca el mensaje de inicio, abre [la comparación de stock](http://127.0.0.1:8010/?vista=comparar&ejemplo=campana&flujo=stock). Para detener la demo pulsa `Ctrl+C`. Para retirar el contenedor y su red ejecuta `docker compose -f compose.demo.yml down`.

### Sin Docker

Con Node.js 22.12 o posterior, npm y Python 3.12 instalados, ejecuta estos comandos en PowerShell.

```powershell
npm.cmd ci
npm.cmd run build:simulador
python -m simulacion_operativa.servidor --web apps/simulador-web/dist
```

Si usas [uv](https://docs.astral.sh/uv/), sustituye `python` en la última línea por `uv run --python 3.12 python`. Mantén la terminal abierta mientras exploras la demo. Para detenerla, pulsa `Ctrl+C`.

### Reproducir la comparación

1. Abre [Comparar en planta · Campaña](http://127.0.0.1:8010/?vista=comparar&ejemplo=campana&flujo=stock) en el equipo donde iniciaste el servidor.
2. Elige **Autorizar envío urgente** y pulsa **Siguiente hito**. Compara las unidades pendientes y el flete en ambas plantas.
3. Cambia de **Base** a **Adversas** y avanza de nuevo. Comprueba qué cambió a las 12 horas.

[Cómo funciona](http://127.0.0.1:8010/?vista=evaluacion&seccion=tecnologia) · [Caso guiado](http://127.0.0.1:8010/?vista=decisiones) · [Escenarios](http://127.0.0.1:8010/?vista=escenarios) · [Planta](http://127.0.0.1:8010/) · [Pruebas del sistema](http://127.0.0.1:8010/?vista=evaluacion) · [Validación](http://127.0.0.1:8010/?vista=evaluacion&muestra=reserva)

## Resultados de la evaluación

**¿Cuántos avisos se pueden evitar y cuáles llegan tarde?** En 48 semanas simuladas de validación, incluidas 12 de control, se comparó la primera señal de cada entidad y escenario con la primera que alcanzó prioridad. El evaluador conoce los incidentes introducidos en la simulación. Las [reglas de prioridad](agentes_simulacion/prioridad.py) solo ven los hechos disponibles.

| Medida | Primera señal | Con prioridad |
|---|---:|---:|
| Avisos sin coincidencia con un incidente | 800 | 189 |
| Incidentes detectados de 187 | 142 | 155 |
| Incidentes omitidos | 45 | 32 |
| Precisión | 15,1 % | 45,1 % |
| Sensibilidad | 75,9 % | 82,9 % |

La priorización redujo un **76,4 %** los avisos sin coincidencia. También aplazó 169 avisos, con una mediana de 36,5 horas desde la primera señal.

El momento del aviso cambia el resultado. Si la primera señal ocurre antes del incidente, se cuenta un aviso sin coincidencia y una omisión. En stock, 13 señales tempranas pasaron a coincidir con un incidente al esperar. En mora, ambos métodos detectaron 11 de 24 incidentes, pero la prioridad perdió dos coincidencias y ganó otras dos. Estas cifras describen el generador sintético. No miden la calidad de un modelo de lenguaje ni el ahorro de una empresa.

[Revisar el método y sus límites](apps/simulador-web/README.md#qué-mide-la-evaluación) · [Código de evaluación](agentes_simulacion/medicion.py) · [Comprobaciones por escenario](simulacion_operativa/pruebas/test_prioridad.py)

## La solución de la hackathon y su evolución

El proyecto nació en el [Hackatón By Paseo](docs/reto/material-original.md). Los dos componentes se pueden explorar por separado.

| Componente | Qué hace el agente | Quién decide y qué cambia |
|---|---|---|
| [Simulador de portafolio](docs/arquitectura/agentes-simulacion.md) | Elige consultas locales y comprueba la entidad, las fuentes y el momento en que se conoció cada hecho. | La persona elige una alternativa. Python calcula las consecuencias en una copia de la operación. |
| [Centinela, plataforma de la hackatón](docs/arquitectura/agentes-y-decisiones.md) | LangGraph coordina el análisis, la verificación de cifras y la propuesta. El flujo se pausa hasta recibir una decisión humana. | Gerencia puede aprobar, editar o rechazar. El backend vuelve a comprobar la evidencia antes de crear tareas o borradores simulados. |

## Recuperación ante fallos

**¿Qué pasa si se guarda una tarea y se pierde la respuesta?** La [prueba de recuperación de contacto](backend/tests/test_persistencia_flujo_db.py#L185) reproduce dos fallos en la API de Centinela con PostgreSQL y datos sintéticos.

1. Se interrumpe el guardado antes de confirmar la transacción. La API devuelve HTTP 500 y el expediente sigue sin tarea.
2. Se repite la operación con éxito, pero el solicitante pierde la respuesta. La prueba reconstruye la aplicación y el almacén desde PostgreSQL y vuelve a enviar la misma solicitud.
3. El reintento devuelve HTTP 200 y el mismo expediente. La bitácora conserva una decisión y una creación de tarea. El contacto con el cliente sigue pendiente.

[Otra prueba](backend/tests/test_persistencia_flujo_db.py#L49) recupera la pausa de aprobación de LangGraph y comprueba que el trabajo aprobado se ejecuta una sola vez. Ambas pruebas usan un entorno aislado y prescinden de proveedores de IA.

[Ejecutar las pruebas con y sin PostgreSQL](#pruebas) · [Verificación en Windows](docs/estado-y-pendientes.md#evidencia-y-límites)

---

Las siguientes secciones describen la **API independiente de Centinela** en `backend/`. Para trabajar solo con la demo, continúa en la [guía del simulador](apps/simulador-web/README.md).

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
| Asistente | Preguntas sobre políticas, datos y alertas | Respuestas con cifras verificadas y consultas de solo lectura | [asistente](backend/agentes/asistente.py) |

La API expone los expedientes de Bandeja y Digest, la bitácora con cadena de huellas, la configuración de reglas y el consumo de IA. Explora sus operaciones en Swagger (`/docs`).

## Cómo funciona

```mermaid
flowchart LR
    D[(Datos al corte<br/>PostgreSQL o CSV)] --> V[Detectores con<br/>reglas de política]
    V --> B[Bandeja y Digest]
    B --> A[Agentes: evidencia, Analista,<br/>Estratega y verificador]
    A --> J[Decisor JEV<br/>o modelo configurado]
    J --> H{Gerencia}
    H -->|aprueba| E[Ejecutor: tareas<br/>y borradores]
    H -->|edita o rechaza| M[Memoria de decisiones]
    M --> A
    E --> S[Seguimiento a 7, 30 y 60 días]
```

1. **Corte.** Al arrancar, la API lleva el estado al último día con datos (2026-09-30) y corre todos los detectores. `POST /corte/actualizar` repite la revisión sin duplicar alertas.
2. **Detección.** Reglas en Python y SQL aplican las políticas del kit. Un modelo de lenguaje nunca decide si hay alerta. Los casos que piden decisión van a la Bandeja; los avisos rutinarios, al Digest.
3. **Investigación.** Cada alerta de Bandeja se analiza sola. Las consultas son fijas y quedan registradas con su corte y su huella. El Analista explica qué pasó. El Estratega elige entre las acciones que la política permite y cuyos importes calcula Python. Un verificador rechaza cualquier cifra que no esté en la evidencia. JEV de TypeSafe evalúa la propuesta. Si no responde, la evalúa el modelo configurado.
4. **Decisión.** La gerencia aprueba, edita o rechaza con un motivo. Las decisiones anteriores en casos parecidos se entregan a los agentes como criterio para los análisis siguientes.
5. **Ejecución y seguimiento.** Aprobar genera tareas y borradores. En churn y cartera, un monitor revisa el resultado a 7, 30 y 60 días de la ejecución.

El detalle está en [arquitectura](docs/arquitectura/README.md).

## Requisitos

| Necesitas | Para qué |
|---|---|
| El kit `Kit_Equipos` descomprimido, con `datos/sql` y `datos/csv` | Cargar la base y entrenar los modelos. No se versiona en Git |
| Docker Desktop con Compose v2 | Levantar todo con un comando, o solo la base para desarrollo |
| Python 3.12 y [uv](https://docs.astral.sh/uv/) | Backend local y entrenamiento de modelos (`python -m pip install uv` si no lo tienes) |
| `CENTINELA_IA` y clave del proveedor (opcional) | Solo para usar modelos externos. La plantilla usa `openai` con `OPENAI_API_KEY`. Para Claude, selecciona `anthropic` con `ANTHROPIC_API_KEY` |
| `TYPESAFE_API_KEY` (opcional) | Decisor JEV. Sin ella evalúa el modelo configurado y el expediente lo indica |

## Arranque rápido con Docker

Esta sección instala la plataforma del kit con PostgreSQL y FastAPI. Para explorar la demo sin el kit, usa [el arranque del simulador](#con-docker). Desde la raíz del repositorio, en PowerShell, sigue estos pasos.

1. Descomprime el kit para que exista `data/Kit_Equipos/datos/sql/01_esquema.sql`. Si lo tienes en otra carpeta, cambia `KIT_DIR` en el `.env`.
2. Crea el `.env` y edítalo:

   ```powershell
   Copy-Item .env.example .env
   ```

   Cambia las tres contraseñas (`POSTGRES_PASSWORD`, `CENTINELA_RO_PASSWORD`, `CENTINELA_APP_PASSWORD`). Solo si quieres activar el análisis con modelos externos, añade la clave del proveedor elegido en `CENTINELA_IA`. Si la clave de Anthropic empieza por `sk-ant-usr-` (clave de organización), agrega también `ANTHROPIC_WORKSPACE_ID`. `TYPESAFE_API_KEY` es opcional.
3. Entrena los modelos de pricing e inventario con los comandos de [Modelos entrenados](#modelos-entrenados). Es opcional, pero sin ellos el simulador de precios y el plan de compras responden 503.
4. Levanta todo:

   ```powershell
   docker compose up --build
   ```

5. Abre Swagger en <http://localhost:8000/docs>.

La primera vez, la base carga el kit y aplica las migraciones. Después, la API lleva el estado al 2026-09-30 y detecta las alertas. Si se configuró un proveedor, analiza las de Bandeja en segundo plano. Los expedientes pasan de «En análisis» a «Propuesta» a medida que terminan.

Los análisis con credenciales consumen la API elegida y, si está configurado, JEV. El acceso de Codex con ChatGPT se usa por separado en la [prueba sintética de GPT](docs/arquitectura/ia-y-consumo.md). Como referencia, tras analizar los 12 expedientes de Bandeja de la base completa, el registro de consumo indicó unos 2 USD de Claude y menos de un centavo de JEV. Consulta `GET /consumo-ia` para ver el consumo registrado.

`docker compose down` detiene los servicios y conserva los datos. `docker compose down -v` borra también la base y el estado de la aplicación.

## Desarrollo local

Ejecuta la API en tu máquina con recarga automática. La API lee el `.env` de la raíz al arrancar. La demo web usa su propio servidor en el puerto 8010.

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
uv sync --frozen --python 3.12
uv run --frozen --python 3.12 uvicorn plataforma.app:app --reload --port 8000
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

Sin modelo de inventario, el control de quiebre usa el promedio de 30 días y lo declara. La búsqueda semántica de políticas usa embeddings locales con pgvector; sin índice, el asistente busca por texto y los agentes usan el catálogo completo. [Modelos y artefactos](docs/operacion/configuracion.md#recorrido-y-modelos) explica cómo prepararlos.

## Configuración

El `.env` de la raíz configura todo. [.env.example](.env.example) trae cada variable comentada, y [Configuración](docs/operacion/configuracion.md) explica qué hace cada una y qué pasa si falta.

| Variable | Si falta |
|---|---|
| `DATABASE_URL` | La detección financiera del kit requiere PostgreSQL. Con `CENTINELA_DATOS=csv` y `KIT_DIR` los demás detectores leen los CSV; sin fuente, la API carga los expedientes de ejemplo |
| `APP_DATABASE_URL` | El estado, la bitácora y la cola de análisis viven en memoria y se pierden al reiniciar la API |
| Clave del proveedor seleccionado | La detección continúa y el asistente responde con su catálogo local. Se desactiva el análisis con modelos |
| `TYPESAFE_API_KEY` | Evalúa el modelo configurado |
| `INVENTARIO_KIT_DIR` | Se usa `KIT_DIR`; si tampoco apunta al kit, no hay plan de compras ni control de quiebre |

## Pruebas

Para comprobar que un pago invalida la propuesta y que repetir una solicitud deja una sola ejecución, usa estas pruebas desde la raíz. Solo necesitas [uv](https://docs.astral.sh/uv/) y Python 3.12. La primera ejecución instala las dependencias del backend.

```powershell
Set-Location backend
uv run --frozen --python 3.12 pytest -q tests/test_integridad_decision.py
```

Para probar la recuperación tras un reinicio, usa PostgreSQL 17 de pruebas con permiso para crear bases. Desde `backend/`, configura `TEST_APP_ADMIN_URL` en la sesión de PowerShell con la URL de esa instancia y ejecuta el siguiente comando. Cada prueba crea y elimina su propia base. Sin la variable, pytest omite estos casos.

```powershell
uv run --frozen --python 3.12 pytest -q tests/test_persistencia_flujo_db.py
```

La [integración continua](.github/workflows/backend.yml) incluye el arranque de PostgreSQL y los comandos de prueba. Para ejecutar la suite completa usa `uv run --frozen --python 3.12 pytest -q`. Consulta los [requisitos de las demás pruebas de integración](docs/operacion/configuracion.md#comprobaciones).

## Estructura del repositorio

| Ruta | Contenido |
|---|---|
| `Dockerfile`, `compose.demo.yml` | Demo autosuficiente en el puerto 8010 |
| `docker-compose.yml`, `backend/Dockerfile` | PostgreSQL, migraciones y API del kit en el puerto 8000 |
| `apps/simulador-web/` | Planta, escenarios, caso guiado y evaluación |
| `simulacion_operativa/` | Generador, reloj, seguimiento, proyecciones y API del simulador |
| `agentes_simulacion/` | Investigación de solo lectura, verificación de hechos y evaluación sintética |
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

[docs/README.md](docs/README.md) reúne las guías por tarea.

- [Arquitectura](docs/arquitectura/README.md): cómo encajan datos, detectores, agentes y API.
- [Módulos](docs/README.md#módulos): cada problema de negocio, sus reglas, su evidencia y sus límites.
- [Operación](docs/operacion/configuracion.md): configuración, Docker, desarrollo local, modelos, pruebas y diagnóstico.
- [Contratos y API](docs/arquitectura/contratos-y-api.md): endpoints, estados y eventos.
- [Estado y pendientes](docs/estado-y-pendientes.md): qué falta y qué límites conocidos tiene.

Los datos del kit son sintéticos y cubren del 2025-10-01 al 2026-09-30, en pesos colombianos. Dinero expuesto, ganancia estimada y efecto de una acción son cosas distintas; cada módulo documenta sus supuestos.
