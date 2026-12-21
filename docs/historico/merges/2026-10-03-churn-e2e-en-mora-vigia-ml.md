# Merge de `origin/feat/churn-e2e` en `mora/vigia-ml`

Fecha: 2026-10-03. Base común: `0a74587`. Punta de `mora/vigia-ml` antes del merge: `e740fcb`. Punta de `churn-e2e`: `236d042`.

> Registro histórico del merge `2a850a9`, conservado como evidencia de integración. Revisado el 2026-10-03 frente a `main` (`908ef09`); las pruebas de este documento pertenecen al merge, no al HEAD actual. Las guías vigentes están en [arquitectura](../../arquitectura/README.md), [operación](../../operacion/configuracion.md) y [mora](../../modulos/cartera/README.md).

Para ver el detalle completo:

- Lo que trajo `churn-e2e` a esa rama: `git diff 2a850a9~1 2a850a9` (o `--stat`).
- Lo que esa rama aportó frente a `churn-e2e`: `git diff '2a850a9^2' 2a850a9`.
- Solo las resoluciones manuales: `git show --remerge-diff 2a850a9`.

## Qué trajo `churn-e2e`

Son 11 commits de otras ramas (churn, inventario, pricing, descuentos, políticas, consolidación de docs y el e2e de churn). Cambian 167 archivos.

- **Plataforma**: persistencia opcional en Postgres (`APP_DATABASE_URL`, `plataforma/persistencia.py`) con transacción por request (`@atomico`). También agrega una cola de trabajos con un worker en hilo (`plataforma/trabajos.py`), routers de inventario, políticas y soporte, y la API 0.2.0.
- **Fuente de datos por snapshot** (`datos/`): CSV del kit o vistas Postgres al corte (`CENTINELA_DATOS`, `fuente_configurada`). Los barridos de churn (`vigia/clientes.py`) y descuentos (`vigia/descuentos.py`) corren sobre esa fuente.
- **Escenarios nuevos**: churn con investigación adaptativa (`agentes/investigacion.py`, `agentes/retencion.py`), descuentos COM-POL-002, pricing (CatBoost), inventario (LightGBM) y catálogo de políticas con pgvector (`conocimiento/`, `knowledge/`).
- **Expediente**: ofertas versionadas, tareas con dependencias, cierre de episodio, seguimiento comercial (`/alertas/{id}/seguimientos`), `DetalleAlerta.ejecuciones` y chat.
- **Infra**: vistas y roles nuevos `infra/db/03` a `08`, servicio `migraciones` en Compose y `.gitattributes` con `eol=lf`.
- **Variables nuevas en `.env.example`**: `CENTINELA_APP_PASSWORD`, `APP_DATABASE_URL`, `MIGRATION_DATABASE_URL`, `CENTINELA_DATOS`, `TYPESAFE_API_KEY`, `JEV_MODEL`, `PRICING_MODEL_DIR`, `INVENTARIO_*`, `POLITICAS_*`.
- **Docs**: se consolidaron en `docs/README.md`, `docs/arquitectura-actual.md`, `docs/contratos-y-api.md`, `docs/escenarios/*` y otros. Se borraron `docs/plan-implementacion.md` y la spec y el plan de orquestación.
- **Frontend**: pantallas de chat, descuentos, inventario y config. En el detalle se agregaron ejecución del plan, preparar oferta y seguimiento del cliente.

## Decisión principal: un solo detector de mora

Las dos ramas implementaron por separado un detector `mora_creciente`:

| | `mora/vigia-ml` (se queda en vivo) | `churn-e2e` (pasa a fuera de línea) |
|---|---|---|
| Datos | SQL sobre las vistas `centinela.v_*` | Snapshot CSV o Postgres (`datos/mora.py`) |
| Reglas | Tendencia de pago sin sesgo de supervivencia, vencido por tramo, sobrecupo, concentración >10%, supresión y fusión entre ellas | Vencido >15 días, saldo >cupo, deterioro >50% (OR) |
| Evidencia del agente | Tendencia, antigüedad, exposición y modelo de riesgo ML | Consultas del snapshot |
| Después de ejecutar | Verificación de resultado a 7, 30 y 60 días | No tiene |

Se mantuvo el Vigía SQL de esta rama porque cubre más de lo que pide FIN-POL-004 y añade la verificación de resultado. Si los dos corrieran en la API, cada cliente recibiría alertas de mora duplicadas.

- El detector de `churn-e2e` se movió a `backend/vigia/mora_snapshot.py`, sin cambios de lógica. Solo lo usan `herramientas/evaluar_kit.py` (evaluación fuera de línea sobre CSV y semillas) y `tests/test_cumplimiento_kit.py`.
- En ese merge `_barrer_todo` dejó de barrer mora y `/simulacion/evaluar` cubría churn/descuentos. En `908ef09` también barre margen, quiebre y ventas bajo costo.
- La sección `mora_detectados` de `evaluar_kit.py` sigue midiendo snapshot. La evaluación SQL ya está implementada por separado en `herramientas/evaluar_mora.py`, con [replay del kit y cuatro semillas](../../modulos/cartera/evaluacion-kit.json).

## Resolución por archivo

**Backend**

- `vigia/mora.py` (add/add): queda la versión de esta rama. La de `churn-e2e` pasa a `vigia/mora_snapshot.py`, con un docstring que explica su alcance.
- `plataforma/app.py`:
  - Imports, lifespan y routers: unión de las dos ramas.
  - `POST /simulacion/avanzar`: corre `almacen.avanzar(dias, vigia, monitor)`, es decir el Vigía SQL y la verificación de resultado en el día final, y luego los barridos de snapshot día por día. Mantiene el 503 `datos_no_disponibles` sin mover el reloj, ahora dentro de `@atomico`. Las alertas nuevas de Bandeja se analizan con `programar` (cola si hay persistencia), filtradas por `orquestador.soporta`. Esa lógica vive en `_analizar_nuevas`, que comparten `avanzar` y `evaluar`.
  - `GET /alertas/{id}`: devuelve `verificaciones` y `ejecuciones`.
  - `POST /alertas/{id}/analizar`: queda la versión de `churn-e2e`. Se quitó el refresco de mora por snapshot, que no aplica porque las alertas del Vigía SQL no traen `data_version`.
- `plataforma/almacen.py`:
  - Unión de persistencia, transacciones, cola y decisiones (de `churn-e2e`) con el monitor de resultados y las fusiones (de esta rama).
  - `self.seguimientos` queda para el seguimiento comercial de `churn-e2e`. Las verificaciones de resultado de esta rama pasan a `self.verificaciones`.
  - `verificaciones` y `fusionadas` se guardan y restauran en la instantánea persistente.
  - `reiniciar`: conserva la bitácora persistida y, con día inicial, descarta las alertas de ejemplo posteriores.
- `contratos/api.py`: el modelo `Seguimiento` de esta rama pasa a llamarse `VerificacionResultado`. Choca por nombre con `contratos/seguimiento.Seguimiento` de `churn-e2e` y con `contratos/paquete.Verificacion`, y OpenAPI habría generado nombres calificados. `DetalleAlerta` expone `verificaciones` y `ejecuciones`.
- `agentes/escenarios.py`: churn y descuentos vienen de `churn-e2e`. Los cuatro escenarios de cartera (`mora_creciente`, `cartera_vencida`, `sobrecupo`, `concentracion_cartera`) vienen de esta rama. Se agregó el campo `prefiere_sql`: con base de datos la evidencia de cartera sale de SQL (con el modelo ML), y sin base de datos se usa el snapshot (`datos/mora.py`).
- `agentes/investigacion.py`: respeta `prefiere_sql`. Sin este cambio fallaba `test_mora_recorrido_humano_y_recurrencia` de `churn-e2e`, porque el modo solo-CSV no tenía evidencia de mora (`datos_no_disponibles`).
- `agentes/ejecutor.py`: queda la versión de `churn-e2e` (pasos con dependencias, versión del paquete). Su `fecha_simulada` sigue alimentando la verificación de resultado.
- `agentes/roles.py`: las dos ramas subieron `PROMPT_VERSION` (`cartera-1` y `kit-planes-4`). El conjunto combinado queda como `kit-planes-5`.
- `tests/test_consultas_db.py`: se conservan las pruebas de las dos ramas.
- `tests/test_api.py`, `vigia/resultados.py`: se actualizó el nombre `VerificacionResultado` y el campo `verificaciones`.
- `herramientas/evaluar_kit.py`, `tests/test_cumplimiento_kit.py`: importan `vigia.mora_snapshot`.
- `pyproject.toml`: unión automática. `uv.lock` se regeneró con `uv lock` y suma `scikit-learn` a las dependencias de `churn-e2e`.
- `openapi.json`: se regeneró con `plataforma.exportar_openapi`.

**Frontend**

- `app/bandeja/[id]/page.tsx`: la versión de `churn-e2e` más el bloque de verificación de resultado de esta rama, alimentado por `verificaciones`.
- `lib/api.ts`: exporta `VerificacionResultado` y los tipos nuevos de inventario y descuentos. `componentes/seguimiento.tsx` usa ese tipo.
- `lib/api-tipos.ts`: se regeneró con `pnpm gen:api`.

**Docs**

- `README.md`: queda la versión consolidada de `churn-e2e`, con la fila de mora actualizada y la demo de C0496 con el reloj.
- `docs/plan-implementacion.md`: se acepta el borrado. Sus cambios de esta rama (fila `sobrecupo`, 503 al avanzar, `reiniciar` con día y verificaciones en el detalle) se pasaron a `docs/contratos-y-api.md` y `docs/escenarios/mora/README.md`.
- `docs/escenarios/mora/README.md` y `docs/cumplimiento-kit.md`: describen el Vigía SQL en vivo y el detector de snapshot fuera de línea.

**Finales de línea**: `churn-e2e` versionó `app.py`, `openapi.json` y `bandeja/[id]/page.tsx` con CRLF, y eso convertía cada archivo en un solo conflicto completo. Se resolvieron con un merge de tres vías sobre copias normalizadas a LF, que es lo que fija `.gitattributes`.

## Verificación

- Backend: `uv run pytest -q` da 231 passed y 20 skipped. Los skipped necesitan Postgres o bases dedicadas.
- Con Postgres local: `test_vigia_db.py` y `test_consultas_db.py` dan 11 passed y 1 failed. La falla es `test_dimensiones_churn_desde_vistas_solo_lectura`: la vista `centinela.v_eventos_pedidos` no existe en el volumen local, porque `infra/db/03` y `06` de `churn-e2e` solo corren con un volumen vacío. Es un problema del entorno. Corrección posterior: `docker compose down -v` tampoco servía, porque un volumen nuevo fallaba en `infra/db/08` (pgvector quedaba en el esquema `centinela`) y las migraciones no aplicaban `02` ni `03`. Ambos se corrigieron en un commit siguiente; ahora basta `docker compose run --rm migraciones`.
- Smoke de la API (Vigía SQL más barridos CSV): reiniciar en 2026-07-01 y avanzar 8 días crea `A-0001 mora_creciente` para C0496 el 2026-07-09 en Bandeja, junto con alertas de churn, cartera vencida, sobrecupo y descuentos. El detalle trae `verificaciones` y `ejecuciones`. Con la base caída, avanzar responde 503 `datos_no_disponibles` y el reloj no se mueve.
- Frontend: `pnpm typecheck`, `pnpm lint` y `pnpm build` pasan.

## Estado posterior de los pendientes

- `.env.example` incluye `CENTINELA_APP_PASSWORD`; cada instalación debe configurarla. Este registro no determina el contenido de un `.env` actual.
- El servicio de migraciones ya reaplica `02`, `03`, `04`, `06`, `07` y `08`, y corrige el esquema de pgvector. Para un volumen existente usa `docker compose run --rm migraciones`; no hace falta borrarlo para actualizar vistas.
- `evaluar_mora.py` mide el Vigía SQL; `evaluar_kit.py` conserva la comparación de snapshot con otro alcance.
- Se agregaron Cartera, los escenarios de margen/quiebre/bajo costo y el monitor de churn desde ejecución. El despacho actual vive en `_despachar`, no en `_analizar_nuevas` del merge inicial.
- Las limitaciones vigentes se mantienen en [estado y pendientes](../../estado-y-pendientes.md).
