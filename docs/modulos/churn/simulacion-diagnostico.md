# Simulación de diagnóstico de churn

Los tres casos parten de la misma ausencia de compras. Centinel prepara un siguiente paso a partir de la evidencia que tiene al corte. Comercial decide si acepta el plan y registra por separado lo que ocurrió en el contacto simulado.

La simulación usa pedidos y constancias sintéticos, el reloj de Centinel, el catálogo de políticas y la bitácora. Su recorrido llega hasta una tarea interna y la observación posterior. Las ofertas, las excepciones financieras, las reservas y las promesas de entrega corresponden a recorridos comerciales u operativos propios.

## Datos y decisiones por etapa

Cada cliente tiene diez pedidos semanales no cancelados entre el 2 de marzo y el 4 de mayo de 2026. El 25 de mayo la ausencia es de 21 días. El 26 alcanza 22 días y supera el límite estricto de tres intervalos semanales de la regla de cadencia. [Datos y regla de detección](datos-y-reglas.md#detección-individual)

| Etapa y evento | Evidencia y autoridad | Estado y efecto observable |
|---|---|---|
| Detección al abrir | Centinel evalúa pedidos y corte con la regla de cadencia. | Se abre el episodio y se conserva la señal. |
| Investigación | Centinel registra las constancias de Cartera y Compras y las vincula al diagnóstico. | Se prepara un plan versionado con la causa abierta y una intervención concreta. |
| Decisión | Comercial acepta o devuelve la versión vigente con un motivo. | Se registra la decisión y el actor. La devolución permite iniciar una revisión nueva. |
| Aplicación | Con el comando `aplicar`, Centinel recupera la tarea de esa versión si ya existe. Para crearla, exige un episodio abierto, una decisión de aceptación y contexto vigente. | Se crea una tarea para Comercial con fecha de revisión a siete días. Un cambio de tramo mientras se espera la aplicación exige volver a investigar. |
| Contacto | Comercial registra la respuesta o la ausencia de respuesta después de crear la tarea. | El contacto queda vinculado a la tarea y conserva su propia fecha. |
| Hecho posterior | La simulación incorpora un pago, una recepción, la recuperación de una fuente o una recompra. | Si la evidencia modifica el contexto se conserva la decisión histórica y se revisa la intervención. Una recompra cierra el episodio de ausencia y tiene atribución no establecida. |

Los permisos se comprueban con el rol declarado en los comandos de decisión y contacto. Las constancias vienen de la simulación y preservan su fuente, referencia, fecha efectiva y fecha de registro.

| Escenario | Evidencia al 26 de mayo | Intervención propuesta |
|---|---|---|
| **A · Restricción financiera** | Factura vencida el 10 de abril, con 240.000 COP pendientes. Llegó a 31 días vencidos el 11 de mayo. FIN-POL-004 exige contado para pedidos nuevos entre 31 y 60 días vencidos. | Preguntar si la condición de pago afectó la recompra y si el cliente puede operar de contado. Al superar 60 días vencidos, el siguiente contacto se coordina con Cartera por el bloqueo de despachos. |
| **B · Faltante del SKU habitual** | Cero unidades desde el 11 de mayo en la bodega sintética que atiende al cliente. La llegada del 28 de mayo es una estimación. | Verificar cantidad y fecha con Compras y preguntar si un sustituto satisface la necesidad. Una recepción confirmada permite contrastar la necesidad con las unidades recibidas. |
| **C · Causa abierta** | Las consultas de la simulación al corte no muestran saldo vencido ni faltante en el SKU y la bodega relevantes. | Preguntar por calendario, necesidades y compras por otro canal. Si Cartera está indisponible, el contacto sigue siendo posible y verificar esa condición queda pendiente antes de preparar una oferta. |

La coincidencia temporal o una limitación operativa cambian las preguntas y los pasos viables. El motivo de la caída queda abierto. Si se realiza el contacto, la respuesta del cliente se conserva como constancia comercial. [Política de Cartera](../cartera/consultas-y-politica.md#acciones-permitidas) · [Alcance de la evidencia en churn](alcance-y-limitaciones.md)

```mermaid
flowchart TD
    A["Abrir episodio al superar tres intervalos"] --> B["Investigar con evidencia al corte"]
    B --> C["A · Contacto sujeto a condición de pago"]
    B --> D["B · Verificar disponibilidad"]
    B --> E["C · Contacto diagnóstico abierto"]
    C --> F{"Comercial decide sobre la versión"}
    D --> F
    E --> F
    F -->|Devuelve| B
    F -->|Comercial decide observar| S["Registrar motivo y suspender la intervención"]
    S -->|Comercial retoma explícitamente| F
    F -->|Comercial decide cerrar| T["Cerrar seguimiento y conservar la señal"]
    S -->|Comercial decide cerrar| T
    F -->|Acepta| P["Registrar aceptación"]
    P -->|Comando aplicar| G{"¿Existe la tarea de esa versión?"}
    G -->|Sí| H["Recuperar la tarea existente"]
    G -->|No| I{"¿Episodio abierto y contexto vigente?"}
    I -->|Sí| J["Guardar tarea interna"]
    I -->|Conflicto de contexto| R["Bloquear creación y volver a investigar"] --> B
    I -->|Episodio cerrado| N["Bloquear creación"]
    J -->|Reintento| G
    J -->|Contacto| K["Registrar respuesta o intento"]
    J -->|Corrección relevante| L["Marcar tarea pendiente para revisión y conservar su historia"]
    K -->|Corrección relevante| B
    L --> B
    J -->|Recompra| M["Cerrar ausencia y conservar el estado de la tarea"]
    K -->|Recompra| M
```

Un hecho posterior relevante puede invalidar una versión incluso entre la aceptación y el comando `aplicar`. Se conserva la decisión original. Si ya existe una tarea pendiente, pasa a `en_revision`. Si Comercial ya registró el contacto, se conserva ese hecho con su fecha. Se prepara otra versión mientras el episodio y su seguimiento comercial permanezcan abiertos.

## Revisar si conviene intervenir

Comercial puede observar, retomar o cerrar el seguimiento con un motivo. Un caso de ausencia puede quedar abierto como hecho observado aunque se cierre su seguimiento comercial. Los contactos previos y las observaciones posteriores, como una recompra, conservan sus registros.

| Decisión | Cuándo encaja | Efecto en la simulación |
|---|---|---|
| `observar` | Falta evidencia sobre la necesidad, el momento de compra o la viabilidad de la acción. | Suspende una tarea pendiente y registra fecha de revisión a siete días. Llegada esa fecha, retomar exige una decisión de Comercial. |
| `retomar` | Nueva evidencia justifica volver a intervenir. | Reactiva una tarea suspendida que sigue vigente. Si cambió el diagnóstico, se usa su versión actual y la decisión que corresponda. |
| `cerrar_sin_intervencion` | El cliente dejó de necesitar el producto o la intervención disponible cuesta más de lo que razonablemente aporta. | Comercial registra su motivo. Se cancela una tarea pendiente y se conservan las realizadas. El cierre del seguimiento preserva la señal y las recompras observadas. |

Para evaluar una intervención, compara el margen adicional esperado al retener con observar o dedicar el esfuerzo a captar clientes sobre el mismo horizonte. Considera los descuentos, tiempo comercial, costo de servir y riesgo de impago. La demo registra el juicio de Comercial. El kit permite medir margen observado y deja indeterminado el efecto causal de retener o captar. [Límites de la evidencia](alcance-y-limitaciones.md)

```json
{"accion":"decidir_seguimiento","version":1,"rol":"comercial","usuario":"comercial.demo","decision":"cerrar_sin_intervencion","motivo":"El incentivo elevaría el costo sin margen incremental respaldado"}
```

Envía el comando a `POST /simulacion/churn/{escenario}/eventos` sobre la versión actual. Comprueba `seguimiento_comercial`, `estado_episodio` y la tarea en el detalle. Repetir la misma decisión recupera el registro.

## Reproducir el recorrido

Inicia una instancia de demo desde la raíz del repositorio. En Swagger, abre **Simulación de churn**.

```bash
CENTINELA_ENV_FILE='' uv run --locked --directory backend uvicorn plataforma.app:app
```

1. Fija el reloj con `POST /simulacion/reiniciar?dia=2026-05-25`. Intenta abrir A para observar el límite de cadencia. Avanza un día con `POST /simulacion/avanzar?dias=1`.
2. Usa `POST /simulacion/churn/A/abrir` y repite para B y C. Envía `{"accion":"investigar"}` a `POST /simulacion/churn/{escenario}/eventos`. Compara `planes[0].diagnostico` en las tres respuestas.
3. Envía la decisión de Comercial al mismo punto de entrada.

   ```json
   {
     "accion": "decidir",
     "version": 1,
     "usuario": "comercial.demo",
     "rol": "comercial",
     "decision": "aceptar",
     "motivo": "El siguiente paso corresponde a la evidencia"
   }
   ```

4. Envía `{"accion":"aplicar","version":1}` dos veces. Comprueba la misma identidad de tarea en `GET /simulacion/churn/{escenario}` y un solo evento `churn_simulado_tarea_creada` en `GET /bitacora?alert_id=CHURN-SIM-A` para A. Usa el sufijo que corresponde a B o C.
5. Si quieres registrar el contacto, envía `{"accion":"registrar_contacto","version":1,"usuario":"comercial.demo","rol":"comercial","resultado":"sin_respuesta","nota":"No respondió al contacto de la simulación"}`. Puedes usar `respondio` con el contenido de la respuesta.

### Variantes

| Variante | Evento de la API y resultado esperado |
|---|---|
| **Pago tardío en A** | Desde el 27 de mayo, envía `{"accion":"incorporar_hecho","hecho":"pago_tardio"}`. El pago tiene fecha efectiva del 9 de mayo y conserva el día simulado en que se incorporó. Si la versión anterior solo estaba aprobada, `aplicar` devuelve 409. Si ya había una tarea o un contacto, revisa su estado en el historial. |
| **Faltante en otra bodega** | Abre B con `?variante=otra_bodega` antes de investigar. El diagnóstico muestra `bodega_por_verificar` y solicita validar el vínculo con el cliente. |
| **Recepción confirmada en B** | Desde el 28 de mayo, envía `{"accion":"incorporar_hecho","hecho":"recepcion_confirmada"}`. En el caso normal se observan diez unidades disponibles y se prepara una revisión con ese dato. |
| **Cartera indisponible en C** | Abre C con `?variante=cartera_no_disponible`. La condición queda indeterminada y Comercial puede aceptar un contacto diagnóstico. El hecho `cartera_disponible` incorpora la respuesta recuperada y permite reevaluar el plan. |
| **Recompra** | Avanza al menos un día después de abrir el caso y envía `{"accion":"incorporar_hecho","hecho":"recompra"}`. Observa el cierre de la ausencia y comprueba que la tarea conserva su estado. |
| **Respuesta perdida al crear la tarea** | Con PostgreSQL, repite el comando `aplicar` de la misma versión después de reiniciar el proceso. Comprueba la misma identidad de tarea, un solo evento de creación y el contacto aún pendiente. |

Las variantes de apertura se eligen antes de investigar. Para repetir la misma letra con otra variante, reinicia la instancia de demo y vuelve al corte del 26 de mayo. Si la instancia tiene PostgreSQL, un reinicio del proceso recupera los expedientes y sus tareas. El comando `/simulacion/reiniciar` comienza una simulación nueva.

Los recorridos de API están en [test_churn_simulado.py](../../../backend/tests/test_churn_simulado.py). La prueba de [recuperación con PostgreSQL](../../../backend/tests/test_persistencia_flujo_db.py) usa una base desechable.

```bash
uv run --locked --directory backend pytest tests/test_churn_simulado.py -q
```
