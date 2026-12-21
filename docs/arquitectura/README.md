# Arquitectura

Lo que comparten todos los módulos de Centinela. Cada módulo agrega sus reglas y su evidencia, pero llega a la gerencia por el mismo camino: datos al corte, detector, expediente, agentes, decisión humana, ejecución y seguimiento.

Documentos de esta sección:

| Documento | Responde |
|---|---|
| [Datos y corte](datos-y-corte.md) | De dónde salen los datos, qué fecha se considera «hoy» y qué significa cada cifra |
| [Agentes y decisiones](agentes-y-decisiones.md) | Cómo se investiga una alerta, cómo se verifica y cómo se aprueba y ejecuta |
| [Agentes sobre la simulación](agentes-simulacion.md) | Cómo se investiga una corrida por adaptador, se comprueba la evidencia y se mide el aporte de las consultas |
| [Plataforma](README.md#capas-y-código) | Cómo funcionan la API, el estado, la persistencia, la cola y los eventos en vivo |
| [IA y consumo](ia-y-consumo.md) | Qué modelos se usan, para qué, y cómo se registra su costo |
| [Roles y autoridad](roles-y-autoridad.md) | Quién puede aprobar qué y qué límites tiene esa autoridad |
| [Contratos y API](contratos-y-api.md) | Endpoints, estados, errores y eventos |

## Tres patrones de módulo

| Patrón | Módulos | Ciclo |
|---|---|---|
| Alerta investigada por agentes | Churn, cartera (cuatro tipos), descuentos, margen, precio fuera de lista, quiebre de stock | Detector → expediente → agentes → aprobación → ejecución → seguimiento |
| Notificación con informe | Ventas bajo costo | Detector → aviso inmediato → informe al gerente → acuse de revisión |
| Servicio analítico a petición | Pricing, inventario | Petición → modelo entrenado → resultado; no crea alertas por sí solo |

Los servicios analíticos también alimentan a los módulos con alertas: margen usa la simulación de pricing como anexo de su evidencia, y quiebre usa el pronóstico de inventario para proyectar el stock.

## Flujo completo

```mermaid
flowchart TD
    K[(Kit: vistas PostgreSQL o CSV)] --> S[Snapshot al corte]
    S --> V[Detectores de churn, descuentos,<br/>margen, quiebre y ventas bajo costo]
    K --> Q[Vigía SQL de cartera]
    V --> A[Expedientes: Bandeja o Digest]
    Q --> A
    A --> E[Evidencia: consultas registradas]
    E --> G[Analista, verificador y Estratega]
    MEM[Memoria de decisiones] --> G
    G --> D[Decisor JEV o modelo configurado]
    D --> H{Decisión humana}
    H -->|aprobar| X[Ejecutor: tareas y borradores]
    H -->|editar| G2[Nueva versión de la propuesta]
    H -->|rechazar con motivo| MEM
    X --> B[Bitácora]
    X --> M[Monitor de resultados 7/30/60 días]
    S --> N[Ventas bajo costo: aviso e informe]
    N --> HN[Acuse de revisión] --> B
    S --> P[CatBoost de pricing] --> O[Simulación de precio]
    K --> I[LightGBM de inventario] --> F[Plan mensual de compras]
    O -.anexo.-> E
    F -.pronóstico.-> V
```

## Capas y código

| Capa | Código | Qué hace |
|---|---|---|
| Datos al corte | `backend/datos/` | Lee CSV o vistas y arma un snapshot sin hechos posteriores al corte; calcula ventanas, cohortes, margen, descuentos, pérdidas y calendario hábil |
| Detectores | `backend/vigia/` | Un detector por problema; deduplican por causa y por episodio. `vigia/mora.py` y `vigia/cartera.py` son el Vigía SQL de cartera |
| Monitor de resultados | `backend/vigia/resultados.py` | Revisa churn y cartera a 7, 30 y 60 días de la ejecución |
| Agentes | `backend/agentes/grafo.py`, `roles.py`, `escenarios.py` | Grafo LangGraph común; cada tipo de alerta registra sus consultas, política y acciones en `escenarios.py` |
| Cifras y acciones | `backend/agentes/acciones.py`, `retencion.py`, `descuentos.py`, `margen.py`, `quiebre.py`, `planes.py`, `ofertas.py` | Alternativas permitidas y sus importes, calculados en Python |
| Verificación | `backend/agentes/verificador.py` | Rechaza cifras que no están en la evidencia |
| Memoria de decisiones | `backend/agentes/memoria.py` | Precedentes de la gerencia en casos parecidos, para el Analista y el Estratega |
| Ejecución | `backend/agentes/ejecutor.py` | Tareas y borradores idempotentes; no escribe en sistemas externos |
| Asistente | `backend/agentes/asistente.py`, `chat.py` | Chat con herramientas de solo lectura y verificación de cifras |
| Informe al gerente | `backend/agentes/informe.py` | Informe de ventas bajo costo, con plantilla y redacción opcional de GPT o Claude |
| Modelos de lenguaje | `backend/agentes/modelos.py`, `gpt.py`, `jev.py` | Clientes de GPT, Claude y JEV, salida estructurada, reintentos y costo |
| Políticas | `backend/conocimiento/`, `knowledge/` | Catálogo JSONL por módulo y vigencia; embeddings locales y pgvector |
| Pricing | `backend/pricing/` | CatBoost global, curva de demanda y optimizador con margen mínimo |
| Inventario | `backend/inventario/` | LightGBM global, validación temporal y plan mensual |
| Plataforma | `backend/plataforma/` | API FastAPI, estado (`almacen.py`), persistencia, cola de trabajos, SSE y bitácora |
| Contratos | `backend/contratos/`, `backend/openapi.json` | Modelos Pydantic y esquema OpenAPI para consumidores de la API |
| Base de datos | `infra/db/`, `docker-compose.yml` | PostgreSQL 17 con pgvector, roles separados, vistas y esquema de la aplicación |

## Ciclo de vida de una alerta

```mermaid
stateDiagram-v2
    [*] --> nueva
    nueva --> en_analisis
    en_analisis --> propuesta
    en_analisis --> evidencia_insuficiente
    evidencia_insuficiente --> en_analisis
    propuesta --> aprobada
    propuesta --> rechazada
    propuesta --> en_analisis: reanálisis
    aprobada --> ejecutada
    aprobada --> propuesta: edición
    ejecutada --> resuelta
    ejecutada --> sin_resolver
    error --> en_analisis: reintento
```

Desde cualquier estado se puede pasar a `error`. Las transiciones válidas están en `TRANSICIONES` de `backend/contratos/alerta.py`, y el almacén rechaza las demás.

Además del estado del flujo, cada alerta tiene un **episodio** (`estado_episodio`): el problema de negocio que la originó. Un detector que vuelve a ver la misma causa actualiza el expediente abierto en lugar de crear otro (`clave_causa`). Cuando la causa desaparece, el episodio pasa a observación; una recompra o un cierre manual lo cierran. El estado del flujo y el del episodio son campos distintos: una alerta puede estar `ejecutada` con su episodio todavía activo.

**Bandeja o Digest.** Cada detector decide el destino. La Bandeja recibe los casos que piden una decisión; el Digest, los avisos de seguimiento. Solo las alertas de Bandeja se analizan automáticamente.

## Arranque

1. `backend/plataforma/entorno.py` carga el `.env` de la raíz sin pisar variables ya definidas.
2. El almacén restaura el estado persistido o, si no hay, empieza vacío con fuente configurada o con siete expedientes de ejemplo sin fuente.
3. Si hay fuente y la fecha del estado es anterior al último día con datos (2026-09-30), la API lleva el estado a ese día con una sola detección y programa el análisis de las alertas nuevas de Bandeja. Si algo falla, la API arranca igual y el log lo indica. `POST /corte/actualizar` reintenta el análisis.
4. Con persistencia, un hilo procesa la cola de análisis; sin ella, los análisis corren como tareas de fondo del proceso.

## Decisiones de diseño

- **Las reglas de negocio no las aplica un modelo de lenguaje.** Detectar, calcular importes y elegir qué acciones permite la política es código determinista. Los modelos explican, eligen entre opciones ya calculadas y redactan.
- **Toda cifra sale de la evidencia.** Las consultas son fijas y parametrizadas, sin SQL libre, y quedan registradas con corte y huella. El verificador rechaza el texto que cite una cifra que no está en ellas.
- **Sin datos del futuro.** El snapshot filtra por fecha, los modelos se eligen por fecha de entrenamiento y las políticas por vigencia.
- **Siempre decide una persona.** El grafo se detiene antes de ejecutar. Editar una propuesta crea una versión nueva que hay que aprobar.
- **Ejecutar es preparar.** El ejecutor genera tareas, borradores de correo y órdenes en borrador. Nada sale de Centinela.
- **Permisos separados en la base.** `centinela_ro` solo lee vistas analíticas; `centinela_app` escribe el estado de la aplicación; las migraciones usan un tercer rol.
- **Trazabilidad.** La bitácora encadena huellas de cada evento: detección, análisis, decisión, ejecución, consulta del asistente y consumo de IA.
