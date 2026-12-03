# Simulación de pedidos y Cartera

Centinel comprueba la condición financiera al confirmar una versión del pedido. La simulación conserva por separado el compromiso comercial, el saldo respaldado al corte, el bloqueo de despacho aplicado y el seguimiento de la mora. Una vez saneado el saldo, el expediente conserva el historial y reúne evidencia sobre la puntualidad posterior.

## Política y autoridad

| Etapa o evento | Evidencia y autoridad | Estado y efecto |
|---|---|---|
| Preparar pedido | Comercial registra forma de pago y total con IVA. | El pedido queda en preparación. Cambiar términos crea una versión nueva. |
| Confirmar a crédito | Centinel comprueba la versión, el saldo, la factura abierta más atrasada y el cupo. El saldo abierto más el total con IVA debe quedar dentro del cupo. | Si cumple, registra la confirmación. Si lo supera, conserva el borrador y guarda el motivo. |
| Confirmar entre 31 y 60 días vencidos | FIN-POL-004 exige contado para pedidos nuevos. Comercial debe documentar la aceptación de esos términos. | Un intento a crédito queda bloqueado. Una versión de contado con constancia puede confirmarse. |
| Superar 60 días vencidos | FIN-POL-004 exige bloqueo de despachos y escalamiento. Centinel aplica un bloqueo interno en la simulación. Dirección Financiera registra el levantamiento cuando se verifica que desapareció su fundamento. | La confirmación queda pendiente de revisión de despacho. Los pedidos ya confirmados conservan su compromiso. |
| Comunicar o verificar pago | Comercial puede informar un pago. Cartera verifica identidad, factura, importe y fecha efectiva. | El pago verificado modifica el saldo. Se guarda el día en que se conoció. |
| Sanear saldo tras mora de 31 días o más | Centinel comprueba que se liquidó todo el saldo vencido. Si un registro tardío elimina el fundamento histórico del tramo alto, conserva la evaluación original y rectifica el expediente. | Un saneamiento confirmado pasa el expediente a observación. Una rectificación conserva su propia clasificación. |
| Recaer o acreditar regularización | Centinel comprueba nuevas facturas y pagos. Cartera revisa el aviso de evidencia insuficiente. | Un saldo nuevamente vencido reabre la gestión en el mismo expediente. La evidencia de puntualidad permite regularizar. |

Los tramos y límites se respaldan con [FIN-POL-004](consultas-y-politica.md#acciones-permitidas). La confirmación como inicio del compromiso, el bloqueo operativo dentro del sandbox y la autorización expresa para levantarlo son decisiones de simulación. Cada corrida usa un pedido sintético y roles declarados por la API.

```mermaid
flowchart TD
    A["Comercial prepara una versión"] --> B["Intenta confirmar"]
    B --> C{"Centinel comprueba la condición vigente"}
    C -->|Fuente indisponible| D["Conservar borrador e indicar evaluación indeterminada"]
    C -->|Solo contado o cupo excedido| E["Conservar borrador y registrar motivo"]
    C -->|Bloqueo operativo| F["Derivar a revisión de despacho"]
    C -->|Condiciones satisfechas| G["Guardar una confirmación y su evidencia"]
    E -->|Cliente acepta contado| A
    E -->|Pago verificado| H["Recalcular saldo y condición"] --> B
    G -->|Cambia el tramo| I["Conservar el compromiso confirmado"]
```

## Seguimiento después del pago

Se requieren **30 días** desde la verificación del saneamiento, **dos facturas de vencimientos posteriores pagadas dentro de plazo** y **cero saldo vencido** para regularizar. La fecha efectiva de liquidación de una factura con abonos es la fecha del último pago necesario para cubrirla. Una recaída inicia otro ciclo de observación en el mismo expediente una vez saneado el nuevo saldo.

- **Pago más lento.** Durante la observación, Centinel avisa si el promedio reciente de tiempo de pago supera en más del **50%** su referencia histórica. La demo compara al menos dos facturas liquidadas a tiempo por grupo con el mismo plazo contractual y excluye del promedio base los pagos desde el inicio del tramo alto. Cartera puede registrar su revisión con `revisar_aviso_pago`, indicando episodio, ciclo, resultado y motivo. El aviso se conserva incluso si el expediente regulariza por puntualidad. La señal escrita de promedio y el [detector SQL de mediana](consultas-y-politica.md#fuente-de-verdad) son cálculos diferentes.
- **Evidencia insuficiente al día 60.** Si todavía faltan las dos facturas puntuales, se registra un aviso por ciclo. Cartera puede continuar o archivar como `cerrado_sin_evidencia`, con motivo. El paso del tiempo por sí solo deja el expediente en observación.

```mermaid
flowchart TD
    A["Mora activa"] --> B{"Cartera verifica y aplica un pago"}
    B -->|Persiste saldo vencido| A
    B -->|La evidencia corrige el tramo histórico| C["Rectificar y conservar evaluaciones previas"]
    B -->|Saldo vencido saneado| D["En observación"]
    D -->|Pago dentro de plazo, promedio más lento| E["Registrar aviso temprano por ciclo"] --> D
    D -->|Aparece otra factura vencida| A
    D -->|30 días y dos facturas puntuales| F["Regularizado"]
    D -->|60 días con evidencia insuficiente| G{"Cartera revisa el aviso"}
    G -->|Continuar| D
    G -->|Archivar con motivo| H["Cerrado sin evidencia"]
```

## Reproducir por API

Desde la raíz, inicia la demo y abre **Simulación de Cartera** en Swagger (`/docs`).

```bash
CENTINELA_ENV_FILE='' uv run --locked --directory backend uvicorn plataforma.app:app
```

1. Reinicia con `POST /simulacion/reiniciar?dia=2026-05-10` y abre `POST /simulacion/cartera/C1/abrir`. La factura `FACTURA-SIM-A` es de **240.000 COP** y vence el **10 de abril**. El cupo es de **500.000 COP**.
2. Envía a `POST /simulacion/cartera/C1/eventos` los comandos de preparación y confirmación. Para la corrida del día 31, avanza un día antes de confirmar. Para la del día 30, confirma primero y avanza después.

   ```json
   {"accion":"preparar","rol":"comercial","usuario":"V01","terminos":{"forma_pago":"credito","importe_con_iva_cop":120000}}
   ```

   ```json
   {"accion":"confirmar","rol":"comercial","usuario":"V01","version":1,"intento_id":"I1"}
   ```

3. Para una corrida de observación, avanza al **20 de mayo** y verifica un pago efectivo del mismo día.

   ```json
   {"accion":"verificar_pago","rol":"cartera","usuario":"C01","pago":{"pago_id":"P1","factura_id":"FACTURA-SIM-A","importe_cop":240000,"fecha_efectiva":"2026-05-20"}}
   ```

4. Consulta `GET /simulacion/cartera/C1` para comparar la condición actual, el compromiso, el expediente y sus avisos. Consulta `GET /bitacora?alert_id=CARTERA-SIM-C1` para comprobar qué se registró una sola vez. Repetir `I1` recupera su evaluación original; un nuevo intento después de un cambio usa un identificador distinto.

| Variante | Qué comprobar |
|---|---|
| Pago tardío total o parcial | Registra el 27 de mayo un pago efectivo del 9 de mayo. Con 100.000 COP quedan 140.000 vencidos. Con 240.000 se rectifica el tramo alto. Compara `GET /simulacion/cartera/C1/condicion?corte=2026-05-11&conocido_en=2026-05-11` con el mismo corte y `conocido_en=2026-05-27`. La primera lectura conserva lo que se sabía entonces. |
| Despacho bloqueado | Avanza al 10 de junio para alcanzar 61 días. Verifica un pago efectivo de ese día. Comprueba saldo liquidado y bloqueo todavía aplicado. Envía `levantar_bloqueo` con rol `direccion_financiera`, usuario y motivo. |
| Pago más lento y regularización | Tras sanear el 20 de mayo, registra con `registrar_factura` dos facturas emitidas ese día, con vencimiento el 19 de junio y plazo de 30 días. Verifica ambos pagos efectivos el 5 de junio. El promedio pasa de 10 a 16 días. El aviso se conserva después de regularizar el 19 de junio. Con pagos el 4 de junio, se alcanza justo el 50% y el aviso no se activa. |
| Sin compras posteriores | Tras sanear el 20 de mayo, avanza 60 días sin registrar facturas posteriores. En el expediente aparece un solo aviso. Usa `revisar_observacion` con rol `cartera`, motivo y decisión `continuar` o `archivar_sin_evidencia`. |
| Reinicio tras perder una respuesta | Con PostgreSQL, reinicia el proceso y repite el mismo pago o intento. Comprueba una aplicación del pago, una entrada a observación y una confirmación. |

La condición financiera fechada y el historial de episodios quedan disponibles para una futura integración con Churn. Los diagnósticos sintéticos de Churn siguen usando sus propias constancias. El flujo de Cartera opera con datos sintéticos, reloj y catálogo.

[Pruebas por API](../../../backend/tests/test_cartera_simulada.py) · [Prueba de recuperación con PostgreSQL](../../../backend/tests/test_persistencia_flujo_db.py)
