# Simulación operativa de quiebre de stock

Un cliente requiere **20 unidades de SKU-01 para el día 3**. La OC original de **40 unidades** vence con saldo pendiente y la bodega A empieza con cero unidades libres. Compras debe recuperar el abastecimiento. Comercial decide qué comunicar y cuándo comprometer la entrega. Logística cierra la ruta del día 3 al **mediodía del día 2**.

El escenario reproduce la operación manual. Los hechos del proveedor, de bodega y de la ruta aparecen al avanzar el reloj. Las personas deciden y registran sus actuaciones por la API. Cada corrida tiene su propio reloj por horas y usa el almacén y la bitácora compartidos. La versión de los datos es `quiebre-1`.

## Por qué la operación es caótica

Cada área recibe una parte de la información a distinta hora y debe actuar antes de que venza su propia ventana. El proveedor original responde con una fecha vaga. Una parte llega a la bodega incorrecta y su aviso se duplica. Esa existencia es real en B, pero el traslado a A llega después del cierre de ruta. El alterno ofrece una salida con **dos horas para autorizar 30.000 COP de sobrecosto**, fuera de la delegación de Compras. Cuando llega el alterno, dos unidades quedan retenidas y aparece un segundo pedido por el mismo saldo. En una variante, la capacidad de transporte desaparece después de comprometer la entrega.

La dificultad consiste en coordinar evidencia y autoridad a tiempo. Sumar avisos o usar la fecha estimada como promesa puede dar un resultado aparentemente bueno y dejar un compromiso sin respaldo. El recorrido manual puede salvar la entrega si las personas reaccionan a tiempo. Un rechazo oportuno con aviso al cliente también es un resultado válido.

## Política, autoridad y transiciones

La política escrita OPE-POL-007 v3 marca como retrasada una OC que no llega en su fecha prevista y pide que Compras contacte al proveedor el mismo día y evalúe un alterno o una entrega parcial urgente. El horario de cierre, la delegación del sobrecosto, la prioridad entre pedidos y las ventanas de ruta son supuestos de la simulación. [Catálogo de inventario](../../../knowledge/Preparado/inventario.jsonl)

| Origen | Evento y evidencia | Autoridad y condiciones | Destino y efecto |
|---|---|---|---|
| OC abierta | Llega el cierre del día 0. La OC original tiene 40 pendientes. | Se aplica la política al corte. Compras registra el contacto con su propia hora. | OC retrasada. La respuesta vaga se conserva como estimación incompleta. |
| OC retrasada | Bodega verifica 12 en A y 8 en B. El segundo aviso de B tiene la misma referencia. | Bodega acredita recepción, ubicación y cantidad. | Quedan 28 de la OC pendientes en A. El duplicado queda en bitácora y el saldo en B sigue en 8. El traslado tardío concilia esas 8 con el destino original. |
| Oferta disponible | Compras escala la oferta de 10 unidades, el faltante y el plazo. | Gerencia aprueba o rechaza después del escalamiento y antes de las 15:00 del día 1. | La aprobación emite la OC alterna simulada. El rechazo o vencimiento deja sin emitir esa OC. La llegada y habilitación son hechos posteriores. |
| Pedido en seguimiento | Logística valida una ruta y Comercial intenta comprometer 20. | Ruta vigente, 20 unidades asignables en A y prioridad por fecha solicitada y antigüedad del pedido. | Comprometido y asignado en la misma transacción. El pedido competidor espera. Sin capacidad suficiente, Comercial puede avisar o escalar. |
| Pedido comprometido | Logística confirma salida dentro de la ventana y luego la constancia de entrega. | Solo Logística registra estos hechos. | El despacho consume la asignación. La entrega registra la fecha real y su puntualidad frente a la fecha solicitada. |
| Pedido comprometido o despachado | Se pierde la ruta, se reduce el saldo habilitado o se registra una incidencia de transporte. | La fuente correspondiente acredita la incidencia. Comercial escala o negocia. | El compromiso histórico se conserva. Antes del despacho, la asignación se mantiene en revisión. Una incidencia posterior conserva también la salida ya confirmada. |
| Pedido en seguimiento o revisión | Logística valida la ruta de recuperación y Comercial propone un nuevo compromiso. | El cliente responde a una propuesta identificada. Para aceptar se comprueban de nuevo ruta, saldo y prioridad. | Si acepta, se registra el nuevo compromiso. Si rechaza, el pedido sigue pendiente y conserva lo acordado antes. |

Compras puede escalar a Bodega por la recepción fuera de destino. Comercial puede elevar al responsable comercial un pedido en riesgo o una disputa de prioridad. El escalamiento registra destinatario y motivo. Para esta versión la prioridad sigue la regla de la tabla. Los roles y usuarios se declaran en la API de demo. Cada operación conserva actor, rol, motivo, identidad y hora simulada.

```mermaid
flowchart TD
    A["OC retrasada con 40 pendientes"] --> B["Compras registra contacto"]
    B --> C["Solo 12 disponibles en la bodega A"]
    C --> D["Compras escala el alterno"]
    D --> E{"¿Gerencia aprueba antes de las 15:00?"}
    E -->|Sí| F["Recibe 10 y habilita 8"]
    E -->|Rechazo o vencimiento| G["Avisar riesgo y esperar el traslado"]
    F --> H["Logística valida ruta y Comercial compromete"]
    H -->|Ruta disponible| I["Despachar y acreditar entrega"]
    H -->|Ruta perdida| J["Compromiso en revisión"]
    G --> K["Logística valida la ruta de recuperación"]
    J --> K
    K --> L["Comercial propone otra fecha"]
    L -->|Cliente acepta| I
    L -->|Cliente rechaza| M["Conservar el historial y seguir la revisión"]
```

## Reproducir en Swagger

Desde la raíz del repositorio, inicia una instancia de demo con datos sintéticos.

```bash
CENTINELA_ENV_FILE='' uv run --locked --directory backend uvicorn plataforma.app:app
```

Abre `/docs` y busca **Simulación de quiebre**. El día 0 es el **26 de agosto de 2026**. Las horas corresponden al reloj sintético, UTC−05:00.

- `POST /simulacion/quiebre/{caso_id}/abrir` crea la corrida al cierre del día 0. Usa un identificador distinto por variante. Repetir la apertura con el mismo identificador y variante recupera la corrida.
- `POST /simulacion/quiebre/{caso_id}/avanzar` admite `{"hasta":"2026-08-27T13:00:00-05:00"}`. Aplica cronológicamente los hechos entre el instante actual y el indicado. Repetir el mismo instante conserva el estado.
- `POST /simulacion/quiebre/{caso_id}/eventos` recibe un cuerpo como el del ejemplo. Usa un `id_evento` distinto para cada actuación. Repetir el cuerpo con la misma identidad devuelve el detalle vigente sin otro efecto. Reusar esa identidad con un cuerpo distinto devuelve 409.
- `GET /simulacion/quiebre/{caso_id}` consulta órdenes, saldos, pedidos y rutas. `GET /bitacora?alert_id=QUIEBRE-SIM-ruta-normal` consulta la historia de la corrida `ruta-normal`. En la bitácora, `en` es hora de escritura y `datos.fecha_registro` es hora de la operación sintética. Las recepciones guardan también `fecha_efectiva`.

```json
{
  "accion": "contactar_proveedor",
  "id_evento": "contacto-1",
  "usuario": "compras.demo",
  "rol": "compras",
  "motivo": "La OC-01 venció con 40 unidades pendientes"
}
```

### Entrega a tiempo

Abre `ruta-normal` con `variante=normal`. Para cada fila con evento, usa los campos comunes del JSON anterior y añade los de la última columna.

| Instante o paso | Evento y rol | Campos adicionales y comprobación |
|---|---|---|
| Al abrir | `contactar_proveedor` · `compras` | La bitácora registra `mismo_dia: true`. Puedes registrar `avisar_cliente` con rol `comercial` y `pedido_id: PED-01`. |
| Avanza a `2026-08-27T13:00:00-05:00` | `escalar_sobrecosto` · `compras` | A tiene 12 libres, B tiene 8 y la OC tiene 28 pendientes. `avisos_duplicados` vale 1. También puedes enviar `escalar_bodega` como `compras`. |
| Mismo instante | `aprobar_sobrecosto` · `gerencia` | Aparece `OC-ALT-01` y A sigue con 12 libres. |
| Avanza a `2026-08-28T09:15:00-05:00` | `validar_ruta` · `logistica` | `pedido_id: PED-01`, `ruta_id: ruta_original`. La recepción alterna muestra 10 recibidas y 8 habilitadas. Hay 20 libres en A y aparece `PED-02`. |
| Mismo instante | `comprometer` · `comercial` | `pedido_id: PED-01`. El pedido queda con 20 asignadas y A con cero libres. Repite el cuerpo y comprueba un solo compromiso en detalle y bitácora. |
| Avanza a `2026-08-28T14:00:00-05:00` | `despachar` · `logistica` | `pedido_id: PED-01`. Queda `despachado` y la asignación se consume. |
| Avanza a `2026-08-29T10:00:00-05:00` | `entregar` · `logistica` | `pedido_id: PED-01`. Queda `entregado` con `entrega_a_tiempo: true`. `PED-02` sigue pendiente. La OC original sigue retrasada. |

Para demostrar la competencia, valida también la ruta para `PED-02` con una identidad diferente. Intentar comprometerlo antes de `PED-01` devuelve 409 por prioridad. Intentarlo después devuelve 409 por saldo insuficiente.

### Rechazo, vencimiento y pérdida de la ruta

- **Rechazo o vencimiento.** Abre otra corrida normal y sigue los pasos hasta escalar el sobrecosto. Envía `rechazar_sobrecosto` como `gerencia` o avanza directamente a las 15:00 del día 1 para que venza. Al cierre de ruta del día 2 a las 12:00, A tiene 12 libres y falta la recepción alterna. Registra `escalar_compromiso` o `avisar_cliente` con rol `comercial` y `pedido_id: PED-01`.
- **Pérdida de la ruta.** Abre otra corrida con `variante=perdida_ventana` y sigue el recorrido normal hasta comprometer. Al avanzar a las 12:30 del día 2, la ruta se pierde. El pedido queda `en_revision` con la asignación de 20 y la fecha original intacta. A las 14:00, intentar `despachar` devuelve 409. Registra `escalar_compromiso` como `comercial`.
- **Recuperación.** En ambas ramas, avanza a `2026-08-29T13:00:00-05:00`. El traslado mueve 8 de B a A. Valida `ruta_recuperacion` para `PED-01` como `logistica`. Envía `proponer_reprogramacion` como `comercial`, con `pedido_id: PED-01` e identidad, por ejemplo, `propuesta-1`. Responde con `aceptar_reprogramacion` o `rechazar_reprogramacion` como `cliente`, con el mismo pedido y `propuesta_id: propuesta-1`. Si el cliente acepta, despacha a las 16:00 del día 3 y registra entrega a las 10:00 del día 4. El nuevo compromiso aparece en el historial y `entrega_a_tiempo` resulta falso frente a la fecha original solicitada.
- **Corrección de stock.** En una corrida con alterno, Bodega puede usar `corregir_recepcion` con `recepcion_id: REC-ALT-01` y `habilitadas: 6`. Antes de comprometer, A tiene 18 y el compromiso devuelve 409. Después de comprometer, el pedido pasa a revisión y conserva el compromiso por 20. Las correcciones que dejarían un despacho o traslado contabilizado sin respaldo requieren reconciliar ese movimiento. Después del despacho se puede registrar una incidencia y, si el pedido llega, su constancia de entrega.

## Comparación futura con Centinel

Usa la misma versión del escenario, las mismas horas de entrada y las mismas reglas de autoridad. Para comparar tiempos, fija la disponibilidad de cada rol en ambas corridas. La llegada del alterno depende de una aprobación a tiempo y las consecuencias pueden diferir entre corridas. Compara entrega y promesas respaldadas, margen de tiempo al escalar, consultas repetidas, escalamientos innecesarios y sobrecosto. La medida de recuperación es el tiempo hasta informar o gestionar un compromiso afectado. El detalle y la bitácora permiten calcular esas medidas y distinguir la decisión del efecto.

[Pruebas por API](../../../backend/tests/test_quiebre_simulado.py) · [Persistencia y reintento con PostgreSQL](../../../backend/tests/test_persistencia_flujo_db.py)
