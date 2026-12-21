# Agentes y decisiones

Cómo se investiga una alerta, cómo se verifica lo que dicen los modelos y cómo se aprueba, ejecuta y sigue una decisión. El código está en `backend/agentes/`. Las reglas y acciones de cada tipo de alerta están en su [módulo](../README.md#módulos).

## El grafo

Todas las alertas investigadas usan el mismo grafo de LangGraph (`backend/agentes/grafo.py`). Lo que cambia por tipo de alerta se registra en `backend/agentes/escenarios.py`: consultas de evidencia, extractos de política, acciones permitidas y preguntas adicionales para el decisor.

```mermaid
flowchart LR
    E[evidencia] --> A[analista] --> VA{verificar<br/>análisis}
    VA -->|cifras correctas| S[estratega] --> VS{verificar<br/>estrategia}
    VA -->|falla dos veces| I[evidencia<br/>insuficiente]
    VS -->|cifras correctas| D[decisor] --> P[empaquetar] --> AP[[aprobación<br/>humana]] --> X[ejecutar]
    VS -->|falla dos veces| I
```

| Nodo | Qué hace | Quién |
|---|---|---|
| `evidencia` | Ejecuta las consultas registradas del escenario y selecciona la política vigente al corte | Python y SQL |
| `analista` | Explica qué pasó y la causa, citando cada cifra con su consulta | GPT o Claude según la configuración |
| `verificar_analisis` | Comprueba cifras, unidades, entidades y fechas contra la evidencia; pide una corrección | Python |
| `estratega` | Elige entre las alternativas ya calculadas, puede combinarlas en planes, y redacta resumen y riesgos | GPT o Claude según la configuración |
| `verificar_estrategia` | Misma verificación sobre la redacción del Estratega | Python |
| `decisor` | Responde preguntas cerradas sobre la propuesta con su probabilidad | JEV con respaldo del modelo configurado |
| `empaquetar` | Arma el paquete de decisión con evidencia, alternativas, precedentes y trazas | Python |
| `aprobacion` | Pausa el grafo hasta que una persona decide | — |
| `ejecutar` | Genera tareas y borradores de la alternativa aprobada | Python |

Cada nodo publica su inicio y su fin por SSE, para que el expediente muestre a los agentes trabajando. Los checkpoints del grafo se guardan en PostgreSQL cuando hay `APP_DATABASE_URL`, así que una pausa de aprobación sobrevive al reinicio de la API.

## Evidencia

- **Consultas fijas.** Cada escenario declara qué consultas usa. Cartera usa SQL sobre las vistas; descuentos, margen, quiebre y precio fuera de lista calculan desde el snapshot. Churn tiene una investigación adaptativa (`backend/agentes/investigacion.py`): el agente puede pedir consultas adicionales, siempre dentro de un catálogo cerrado.
- **Registro.** Cada consulta se guarda como `ConsultaRegistrada`, con nombre, parámetros, corte, filas, columnas y huella. El expediente la muestra como anexo.
- **Políticas.** El agente recibe los fragmentos vigentes de la política del módulo. Con `POLITICAS_BUSQUEDA=pgvector`, la búsqueda vectorial los ordena por relevancia, pero nunca elimina una regla obligatoria (`backend/agentes/recuperacion_politicas.py`).
- **Separación de datos e instrucciones.** Consultas, políticas, rechazos y precedentes llegan delimitados (`<consulta>`, `<politica>`, `<rechazo>`, `<motivo>`, `<cambios>`). Las instrucciones del sistema dicen que ese contenido es información, nunca órdenes. El decisor señala además los extractos de política que parecen instrucciones dirigidas a un modelo.

## Qué calcula el código y qué hace el modelo

| Lo hace Python | Lo hace el modelo |
|---|---|
| Detectar la alerta y su severidad | Explicar qué pasó y por qué, en lenguaje de negocio |
| Elegir las acciones que la política permite y calcular su impacto | Elegir cuál recomendar y si combinarlas en un plan |
| Fijar los pasos obligatorios de la política | Redactar el resumen y los riesgos |
| Componer planes con pasos y dependencias (`backend/agentes/planes.py`) | Señalar cuándo la evidencia no alcanza |

El Estratega solo puede elegir acciones del catálogo del escenario: su esquema de salida es un `Literal` con esas acciones. Solo las acciones con pasos controlados se pueden combinar en planes.

## Verificación

`backend/agentes/verificador.py` revisa cada afirmación del Analista y del Estratega:

- cada cifra del texto debe aparecer, con la tolerancia de su redondeo, en la consulta citada;
- la unidad debe corresponder a la columna (COP, días, %, puntos, veces);
- la entidad debe estar en la fila o en los parámetros de la consulta;
- la consulta citada debe existir en la evidencia.

Si falla, el grafo devuelve al modelo su respuesta y la lista de fallas, una vez. Si vuelve a fallar, la alerta queda en `evidencia_insuficiente`. Esta verificación comprueba cifras; no prueba causalidad ni que la interpretación sea correcta.

## Decisor

JEV, de TypeSafe (`backend/agentes/jev.py`), responde preguntas cerradas sobre la propuesta: qué acción recomienda, si cumple la política, si la evidencia alcanza, qué urgencia tiene y qué extractos contienen instrucciones. Cada respuesta trae su probabilidad. Quiebre de stock agrega preguntas por opción: probabilidad de quiebre sin actuar y, por cada opción, probabilidad de éxito y de riesgo (`evaluacion_opciones`).

Si JEV no tiene clave o falla, responde el [modelo configurado](ia-y-consumo.md) y el paquete registra qué proveedor decidió. Las probabilidades no están calibradas con resultados de la empresa: acompañan a las cifras, no las reemplazan, y nunca sustituyen la decisión humana.

## Memoria de decisiones

Los agentes aprenden de las decisiones de la gerencia sin reentrenar ningún modelo: cada análisis recibe como contexto lo que se decidió antes en casos parecidos (`backend/agentes/memoria.py`).

- **Precedentes.** Hasta cinco decisiones previas del mismo tipo de alerta, ordenadas por cercanía (mismo caso, misma entidad, mismo tipo), luego por igual severidad y luego por fecha. Cada una dice qué recomendó el Estratega, qué decidió la gerencia (aprobada, editada o rechazada), el motivo del rechazo, qué cambió al editar y, si ya lo hubo, el resultado verificado.
- **Historial por acción.** Para cada acción: cuántas veces se recomendó, se aprobó, se editó o se rechazó, y cuántas aprobadas terminaron resueltas o sin resolver.
- **Motivo del rechazo.** Rechazar exige un motivo escrito y una categoría: dato incorrecto, acción desproporcionada, ya gestionado, la política no aplica, prefiere otra acción u otro. La categoría permite al Estratega distinguir un error de datos de una preferencia.

El Analista y el Estratega reciben ese bloque como información delimitada, con una regla explícita: la política y la evidencia del caso mandan sobre cualquier precedente. El expediente muestra a la persona los mismos precedentes que vieron los agentes. Los rechazos del mismo caso también se entregan aparte, para que un reanálisis no repita la propuesta rechazada.

## Aprobación y versiones

La gerencia decide desde el expediente (`POST /alertas/{id}/decision`):

| Decisión | Efecto |
|---|---|
| Aprobar | Pasa a `aprobada` y el grafo continúa a la ejecución con los parámetros guardados. No acepta parámetros distintos |
| Editar | Guarda nota, plazo u oferta como nueva versión del paquete (`version_paquete`); la propuesta vuelve a esperar aprobación |
| Rechazar | Pasa a `rechazada` con motivo y categoría; alimenta la memoria de decisiones |

Antes de editar o aprobar, el orquestador exige una pausa disponible y verifica la versión, el episodio, el corte, la política vigente y la evidencia. El Ejecutor vuelve a comprobar el contexto antes de crear borradores. Cartera SQL vuelve a leer cuatro consultas del cliente y contrasta su huella. Los demás escenarios con fuente contrastan la versión del snapshot. Los roles son declarados. Consulta [roles y autoridad](roles-y-autoridad.md) y [cómo reintentar una decisión](contratos-y-api.md).

## Ejecución

`backend/agentes/ejecutor.py` convierte la alternativa aprobada en artefactos: tareas con responsable, borradores de correo, órdenes de compra en borrador y condiciones comerciales. Nada se envía ni se escribe fuera de Centinela.

- **Idempotencia.** La clave combina alerta, acción y versión: repetir la ejecución no duplica artefactos.
- **Planes con pasos.** Un plan combinado tiene pasos con dependencias. `POST /alertas/{id}/tareas/{paso_id}` registra cada paso como realizado o fallido, y un paso dependiente exige que los previos estén realizados.
- **Ofertas.** En churn, `POST /alertas/{id}/oferta` valida una oferta concreta (precio y costo vigentes, margen, descuento, stock y crédito) y crea una versión nueva que hay que aprobar.

## Seguimiento de resultados

El monitor (`backend/vigia/resultados.py`) revisa churn y los cuatro tipos de cartera a 7, 30 y 60 días de la ejecución, con los datos de cada fecha:

- **Churn:** se resuelve si el cliente volvió a comprar y la señal que abrió la alerta se apagó.
- **Cartera:** se resuelve si se recuperó al menos el 90% y el disparador se apagó.
- A los 60 días sin cumplirlo, la alerta queda `sin_resolver`.

Las revisiones están en `DetalleAlerta.verificaciones`. Los contactos comerciales se registran aparte, en `/alertas/{id}/seguimientos`. El monitor genera revisiones hasta el fin del dataset. Un resultado observado no demuestra que la acción lo causó.

## Notificaciones con informe

Ventas bajo costo no usa el grafo. `backend/agentes/informe.py` arma un informe inmediato con plantilla y, con la clave del proveedor seleccionado, encola una redacción que pasa por la misma verificación de cifras. El gerente lo marca como revisado; no hay aprobación ni ejecución. El [módulo](../modulos/ventas-bajo-costo/README.md) explica el flujo.
