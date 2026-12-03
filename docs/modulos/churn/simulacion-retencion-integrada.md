# Simulación manual de retención integrada

Ferretería Norte compra `SKU-01` cada semana y deja de hacerlo. Comercial debe decidir si observa o contacta al cliente mientras espera evidencia de Cartera y Compras. Las personas toman y registran las decisiones por la API. El reloj entrega las constancias y las incidencias del guion en sus horas previstas. Cada corrida conserva su reloj, sus pedidos y su bitácora. La versión es `retencion-1`.

La corrida reúne la [señal de churn](simulacion-diagnostico.md), la [condición financiera](../cartera/simulacion-pedidos.md), la [emisión por versión](../descuentos/simulacion-cotizaciones.md) y las [reglas de asignación, ruta y entrega](../quiebre/simulacion-operativa.md). La causa de la ausencia sigue abierta. Una compra posterior cierra el episodio y se registra con atribución `no_establecida`.

## Datos y reloj

Las horas son sintéticas en UTC−05:00. Diez compras semanales del 2 de junio al 4 de agosto de 2026 dan un intervalo de siete días. El 25 de agosto la ausencia es de 21 días. La corrida abre el **D0, 26 de agosto a las 09:00**, al llegar a 22 días.

| Momento | Evidencia o decisión |
|---|---|
| **D0, 09:00** | Cartera sigue pendiente. Comercial puede observar con revisión a siete días o intentar un contacto diagnóstico. El cliente declara una necesidad de 20 unidades para la mañana del D3. |
| **D0, 16:00 / 16:30** | Vence la OC original de 40 unidades a las 16:00. Compras puede contactar al proveedor. A las 16:30 se conoce una estimación incompleta. |
| **D1, 13:00** | Bodega ya acreditó 12 unidades libres en A y 8 en B. El traslado de B llega después de la ventana original. Compras puede escalar un alterno por 30.000 COP de sobrecosto. Gerencia puede rechazarlo o aprobarlo antes de las **15:00**, cuando vence la oferta. |
| **D2, 09:15** | Si se aprobó el alterno, de las 10 recibidas quedan 8 habilitadas. A dispone de 20. Otro pedido compite por ese saldo y conserva la prioridad por fecha solicitada y antigüedad aplicada en quiebre. Logística puede validar la ruta del pedido de retención. |
| **D2, 10:15** | Cartera acredita una factura abierta de 240.000 COP con 44 días de mora y un cupo de 500.000 COP. La condición es contado. Si no hay respuesta a esta hora, Comercial escala a Cartera. |
| **D2, 11:00 / 11:45 / 12:00** | Se requiere emitir **antes de las 11:00**, recibir aceptación **hasta las 11:45 inclusive** y confirmar el pedido **antes de las 12:00**. Comercial puede actualizar al cliente si falta evidencia. |
| **D2, desde las 14:00 / D3, 10:00** | Logística registra salida y entrega. Si se pierde la ruta, la recuperación admite validación desde el **D3 a las 13:00**, cierra a las **15:00**, despacha desde las **16:00** y entrega el **D4 a las 10:00**. |

La cotización base parte de 200.000 COP de lista y 140.000 COP de costo. Con 5% de descuento queda en 190.000 COP netos y 226.100 COP con IVA sintético del 19%. La corrida con revisión comercial tardía pide 11%, que supera el tope ordinario de 10% del segmento Minoristas y queda dentro del tope especial de 13%. [Política de descuentos](../../../knowledge/Preparado/descuentos.jsonl)

## Quién decide y qué puede comprometer

| Actor | Actuación y evidencia |
|---|---|
| **Comercial** | Decide observar, retomar o cerrar con motivo. Puede contactar y comprometer una actualización aun con fuentes pendientes. Emite una versión con términos y revisión respaldados. Confirma fecha y cantidad cuando tiene aceptación, condición financiera vigente, asignación y ruta. |
| **Cartera y Dirección Financiera** | Cartera acredita condición y verifica el pago. Al superar 60 días aplica el bloqueo de despacho según el corte y Cartera escala a Dirección Financiera. Solo esa dirección levanta el bloqueo aplicado después de verificar el saneamiento. El acuse del destinatario tiene su propio registro. |
| **Compras, Bodega, Logística y Gerencia** | Compras evalúa y escala el alterno. Gerencia decide el sobrecosto. Bodega acredita recepción, ubicación y unidades habilitadas. Logística valida ruta y acredita despacho y entrega. |
| **Supervisor Comercial** | Resuelve una revisión pendiente de la versión dentro de su delegación. Si un envío con incidencia se conoce después, registra su tratamiento y conserva la fecha real del envío. |
| **Cliente** | Confirma necesidad, acepta o rechaza la cotización identificada y acuerda una ventana nueva si sigue interesado. Si ya hubo un compromiso, responde a la propuesta de reprogramación identificada. |

Una cotización informa la entrega sujeta a confirmación. Entre 31 y 60 días se exige contado para un pedido nuevo. Con bloqueo aplicado se pueden comunicar términos de contado sujetos a confirmación, y el pedido queda sin confirmar hasta que Dirección Financiera resuelva. La aceptación del contado consta en la versión aceptada. Si la forma elegida es crédito, se exige que el saldo abierto más el total con IVA queden dentro del cupo. [Política de Cartera](../cartera/consultas-y-politica.md#acciones-permitidas)

## Matriz de transiciones

| Origen | Evento, evidencia y autoridad | Resultado observable |
|---|---|---|
| Sin episodio | El historial al corte supera tres intervalos. | Episodio abierto y señal registrada. |
| En revisión o diagnóstico | Comercial decide observar. | Seguimiento en observación, con responsable, motivo y revisión a siete días. |
| En observación | Llega evidencia relevante o vence la revisión. Comercial decide retomar. | Seguimiento activo. La llegada del dato se conserva por separado. |
| En revisión | Comercial contacta. El cliente responde con cantidad y plazo, o llega una solicitud entrante. | Contacto registrado y oferta en preparación al acreditar la necesidad. |
| Oferta en preparación | Comercial emite antes del límite con condición financiera y control de descuentos. | Cotización enviada con la constancia financiera conocida al emitir. |
| Cotización enviada | El cliente acepta la versión dentro de la ventana. | Cotización aceptada, sin asignación todavía. |
| Cotización aceptada | Comercial confirma con la condición vigente, ruta validada y stock asignable. | Pedido comprometido con fecha definitiva y 20 unidades asignadas una sola vez. |
| Oferta o cotización en curso | Vence un plazo, se disputa el saldo o se registra una incidencia de emisión. | En revisión. Se preservan envío y aceptación. El cliente puede acordar otra ventana y Comercial preparar otra versión. |
| Pedido comprometido | Se pierde la ruta o Bodega corrige las unidades disponibles. | Compromiso en revisión. Se conservan la fecha prometida y el registro de asignación. |
| Compromiso en revisión | Comercial propone otra fecha y el cliente acepta. Siguen vigentes Cartera, stock y ruta. | Nuevo compromiso en el historial. Un rechazo conserva el compromiso anterior en revisión. |
| Pedido comprometido | Logística registra salida y recepción. Comercial acredita el pedido en el historial. | Despachado, luego entregado y, con la recompra registrada, episodio cerrado. |
| Seguimiento sin compromiso | Comercial cierra con motivo. | Seguimiento cerrado. La señal se conserva y el episodio puede cerrarse después al registrar una recompra. |

```mermaid
flowchart TD
    A["El historial muestra 22 días de ausencia"] --> B{"Comercial decide"}
    B -->|Observar| O["Motivo y revisión a siete días"]
    O -->|Comercial retoma| B
    B -->|Contactar| C["El cliente confirma cantidad y plazo"]
    C --> D["Preparar y verificar términos con las áreas"]
    D -->|Emisión en plazo| E["Cotización versionada y enviada"]
    E -->|Aceptada en plazo| F{"¿Cartera, stock y ruta respaldan la confirmación?"}
    F -->|Sí| G["Confirmar pedido y registrar asignación"]
    F -->|Evidencia insuficiente| R["Revisar, escalar o informar avance"]
    D -->|Vence el plazo| R
    E -->|Rechazo o vencimiento| R
    R -->|Cliente acuerda otra ventana| D
    R -->|Observar| O
    R -->|Cerrar con motivo| Z["Conservar señal e historial"]
    G -->|Salida y recepción| H["Registrar despacho y entrega"]
    H -->|Pedido acreditado en historial| I["Cerrar episodio por recompra"]
```

```mermaid
flowchart TD
    A["Se conoce un pago, una corrección de Bodega o una pérdida de ruta"] --> B{"¿Ya se confirmó el pedido?"}
    B -->|Todavía no| C["Revalidar términos y evidencia al reloj actual"]
    C -->|Versión vigente y respaldada| D["Confirmar"]
    C -->|Cambio de términos o vencimiento| E["Conservar el historial y acordar otra ventana"]
    B -->|Ya se confirmó y el hecho afecta la entrega| F["Compromiso en revisión"]
    F --> G["Comercial escala y avisa al cliente"]
    G --> H["Logística valida otra ruta y Comercial propone fecha"]
    H -->|Cliente acepta y se revalida respaldo| I["Registrar nuevo compromiso"]
    H -->|Cliente rechaza| J["Conservar compromiso original y registrar el rechazo"]
    I --> K["Acreditar despacho, entrega y puntualidad original"]
```

## Reproducir por API

Desde la raíz del repositorio, inicia la demo y abre `/docs`, sección **Simulación de retención integrada**.

```bash
CENTINELA_ENV_FILE='' uv run --locked --directory backend uvicorn plataforma.app:app
```

- `POST /simulacion/retencion/{caso_id}/abrir?variante=normal` abre una corrida. Usa otro identificador para repetirla o cambiar su variante.
- `POST /simulacion/retencion/{caso_id}/avanzar` admite `{"hasta":"2026-08-28T10:45:00-05:00"}`. Los hechos se incorporan en orden y el reloj nunca retrocede.
- `POST /simulacion/retencion/{caso_id}/eventos` registra la decisión, el contacto, la cotización, la aceptación y la confirmación.
- `POST /simulacion/retencion/{caso_id}/abastecimiento/eventos` recibe actuaciones del recorrido de quiebre sobre el pedido `PED-01`. La primera confirmación se registra con `confirmar_pedido` sobre la cotización aceptada.
- `GET /simulacion/retencion/{caso_id}` muestra estado, evidencia, ofertas y operación. `GET /bitacora?alert_id=RETENCION-SIM-{caso_id}` reúne eventos comerciales y operativos. `datos.fecha_registro` es la hora simulada. Las constancias financieras guardan además `efectiva_en` y `conocida_en`.
- Las escrituras usan `id_evento`, `rol`, `usuario` y `motivo`. Repetir el mismo comando con la misma identidad devuelve el detalle vigente. Reutilizar esa identidad para otro contenido devuelve 409. Los roles son declarados para la demo. Con PostgreSQL, reiniciar el proceso conserva la corrida.

```json
{
  "accion": "confirmar_pedido",
  "id_evento": "confirmacion-1",
  "rol": "comercial",
  "usuario": "comercial.demo",
  "motivo": "El cliente aceptó contado y Logística validó la ruta con 20 asignables",
  "version": 1
}
```

### Recorrido base

Usa los campos comunes del ejemplo con una identidad distinta por actuación. Envía los eventos marcados **Operación** por `abastecimiento/eventos` y los demás por `eventos`.

| Instante | Actor, acción y datos adicionales |
|---|---|
| D0, 09:00 | Comercial `contactar_cliente`. Cliente `registrar_necesidad`, con constancia de 20 unidades para la mañana del D3. Comercial registra `solicitar_evidencia` por cada área que consulta, con `area: cartera` o `area: compras` y el dato solicitado en el motivo. |
| D0, 16:00 | **Operación.** Compras `contactar_proveedor`. |
| D1, 13:00 | **Operación.** Compras `escalar_sobrecosto` y Gerencia `aprobar_sobrecosto`. |
| D2, 09:15 | **Operación.** Logística `validar_ruta` con `pedido_id: PED-01` y `ruta_id: ruta_original`. Comercial `preparar_oferta` con `forma_pago: contado` y `descuento_pct: 5`. |
| D2, 10:45 | Comercial `emitir_cotizacion` con `version: 1`. Comprueba la evidencia de Cartera al emitir. |
| D2, 11:20 | Cliente `aceptar_cotizacion` con `version: 1`. Comprueba que aún hay cero unidades asignadas al pedido. |
| D2, 11:30 | Comercial `confirmar_pedido` con `version: 1`. Repite el mismo cuerpo y comprueba un compromiso y 20 unidades asignadas. |
| D2, 14:00 / D3, 10:00 | **Operación.** Logística `despachar` y luego `entregar`, ambas con `pedido_id: PED-01`. |
| D3, desde las 10:00 | Comercial `registrar_recompra` con `pedido_id: PED-01` y una `referencia` del historial simulado. Comprueba `estado_episodio: cerrado_por_recompra` y `resultado_entrega_original: cumplida`. |

### Variantes y resultados esperados

| Variante | Actuación y comprobación |
|---|---|
| `observar_retomar` | Registra `observar` en D0 y avanza a D1, 10:00. La solicitud entrante acredita la necesidad. `retomar` por Comercial reactiva el seguimiento y permite escalar el alterno. Al llegar a los siete días la observación también requiere una decisión explícita. |
| `pago_tardio` y `pago_fuera_de_ventana` | Sigue la base hasta aceptar contado. Avanza al D2, **11:40** o **12:05** según variante. El comprobante conocido a las 09:45 se verifica como pago efectivo del 13 de julio. Compara el saldo de 240.000 de la evidencia de emisión con el saldo actual de cero. Confirma la versión vigente de contado a las 11:40. A las 12:05 la ventana original ya venció. Para cambiar a crédito después del cierre de emisión se requiere otra ventana, otra versión y otra aceptación. |
| `stock_antes` y `stock_despues` | Bodega corrige de 8 a 6 las unidades habilitadas del alterno a las **11:25** o **11:35**. En la primera corrida intenta confirmar después de la corrección y comprueba 18 unidades asignables y cero compromisos. En la segunda confirma a las 11:30 y comprueba que la corrección conserva el compromiso original y bloquea la salida mientras queda en revisión. |
| `revision_tardia` | Prepara 11% y envía `solicitar_revision` para la versión 1. El Supervisor puede ejecutar `resolver_revision` con `decision: autorizar` desde las **11:05 del D2**. La versión autorizada conserva el vencimiento. Para probar un hecho externo, registra `registrar_envio_observado` con `enviado_en: 2026-08-28T10:50:00-05:00`. El Supervisor ejecuta `tratar_envio_observado` con `decision: contactar` y queda la incidencia ligada al envío original. |
| `mora_61` | Al pasar de D1 a D2 la factura cruza de **60 a 61 días**. Registra `escalar_bloqueo` como Cartera. Dirección Financiera puede enviar `acusar_escalamiento` con el identificador de la derivación. A las **11:35 del D2** la verificación deja el saldo en cero. Intenta confirmar mientras el bloqueo sigue activo. Registra `levantar_bloqueo` como Dirección Financiera y vuelve a confirmar dentro de la ventana. |
| `ruta_perdida` | Confirma a las 11:30 y avanza a las **12:30**. Registra `escalar_compromiso` por Operación y `actualizar_cliente` por el recorrido comercial. El D3 a las **13:00**, valida `ruta_recuperacion` y ejecuta `proponer_reprogramacion`. El cliente usa `aceptar_reprogramacion` o `rechazar_reprogramacion` con el `propuesta_id` igual al identificador de la propuesta. En ambas ramas queda la fecha original incumplida. Si acepta, registra la salida a las 16:00 y la entrega el D4 a las 10:00. |
| `cartera_sin_respuesta` | A las **10:15 del D2** registra `escalar_cartera`; Cartera acusa con `acusar_escalamiento`. Comercial puede registrar `actualizar_cliente` antes de las 11:00. La constancia llega a las **12:05**. Si el cliente mantiene el interés, registra `acordar_ventana` y prepara otra versión, indicando `version_anterior` si había borrador. En la nueva ventana se emite antes de las 14:00 del D3, se acepta hasta las 14:45 y se confirma antes de las 15:00. El D3 a las 13:00 se conocen las 8 unidades del traslado y se habilita la ruta de recuperación. |

## Comparar corridas

Mantén los mismos datos, reloj, reglas y disponibilidad de cada rol. Las consecuencias que dependen de una actuación, como la llegada del alterno, siguen las decisiones de esa corrida. Comprueba estado, efecto y bitácora antes de evaluar tiempos. Mide cuánto faltaba para el cierre al escalar, cuántas solicitudes de evidencia y versiones se repitieron y cuánto tardó Comercial en avisar tras una incidencia. Las constancias siguen el calendario aunque se consulten varias veces. Una revisión fundamentada o una ventana perdida con aviso a tiempo también son resultados válidos.

```bash
uv run --locked --directory backend pytest tests/test_retencion_simulada.py -q
```

[Pruebas de los recorridos por API](../../../backend/tests/test_retencion_simulada.py) · [Recuperación con PostgreSQL](../../../backend/tests/test_persistencia_flujo_db.py)
