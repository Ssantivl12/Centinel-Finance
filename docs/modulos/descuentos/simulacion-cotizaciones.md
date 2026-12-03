# Simulación de cotizaciones y revisión previa

Centinel simula la preparación de cotizaciones, el control de descuentos y la revisión previa por reincidencia. Si una cotización ya salió o fue aceptada, se conserva su estado comercial. La revisión de ese compromiso y la restricción para nuevas cotizaciones se registran por separado.

El flujo usa el reloj, la bitácora y el catálogo COM-POL-002 de Centinel. Los términos comerciales se cargan como datos sintéticos de la simulación. Emitir cambia el estado dentro del simulador. El control semanal de ventas conserva su fuente de datos y su recorrido propio. [Política COM-POL-002](../../../knowledge/Preparado/descuentos.jsonl) · [Control semanal de ventas](README.md)

Cambiar una decisión acordada de esta simulación requiere explicar primero la propuesta y sus consecuencias y obtener acuerdo explícito. Esto incluye los topes aplicados, el conteo de incidencias, la autoridad de revisión y el tratamiento de una cotización que ya se envió o aceptó. [Instrucciones del repositorio](../../../AGENTS.md)

## Autoridad y estado

| Actor | Puede | Límite |
|---|---|---|
| **Vendedor** | Preparar, editar o emitir sus cotizaciones, solicitar revisión y registrar etapas comerciales que ya ocurrieron. | La restricción activa exige revisión previa de cada nueva emisión. Una decisión de revisión se aplica a una versión concreta. |
| **Supervisor Comercial** | Autorizar dentro del tope especial, pedir ajustes, rechazar, registrar el tratamiento de un compromiso, rectificar evidencia y levantar una restricción en reevaluación. | La autoaprobación está bloqueada. Los excesos por encima del máximo y las excepciones reservadas a Gerencia General quedan fuera de su delegación. |
| **Centinel** | Evaluar los datos, registrar incidencias y activar la revisión previa con la evidencia confirmada. | El sistema registra el tratamiento comercial autorizado en el simulador. |

Vendedor y Supervisor son roles declarados para la demo. Los datos del Supervisor incluyen el identificador, la fecha donde corresponde y el motivo. Las comprobaciones de rol aplican a las operaciones de escritura.

Se mantienen tres estados independientes.

| Estado | Valores y significado |
|---|---|
| **Cotización** | En preparación, enviada, aceptada o venta registrada. Una observación tardía puede completar una etapa anterior y conserva la etapa más avanzada conocida. |
| **Revisión de la versión** | Sin solicitud, pendiente, autorizada, devuelta o rechazada. Cambiar los términos de un borrador abre una nueva versión y reinicia su revisión. La revisión de un compromiso observado se registra aparte con la etapa y el tratamiento. |
| **Restricción del vendedor** | Inactiva, activa o en reevaluación. En reevaluación se conserva la exigencia de revisión previa hasta que se confirme el levantamiento. |

## Preparación y autorización

El descuento efectivo se calcula contra el importe total de lista. Centinel usa los topes del segmento vigentes a la fecha del hecho y la tolerancia de 0,05 puntos porcentuales del control actual. La comparación usa los importes en COP para conservar el límite inclusivo. Segmento, lista, neto y costo respaldan el resultado.

| Variante | Resultado |
|---|---|
| Dentro del tope ordinario, sin restricción ni revisión abierta | El vendedor puede emitir. |
| Dentro del tope ordinario, con restricción | El Supervisor debe revisar la versión antes de emitirla. |
| Entre el tope ordinario y el especial | El Supervisor puede autorizar esa versión. Una solicitud de autorización se registra como revisión pendiente. |
| Intento formal de emitir con un descuento fuera del límite aplicable | Centinel detiene la emisión y registra la incidencia verificable. |
| Datos insuficientes o política sin vigencia | La evaluación queda indeterminada y la emisión queda pendiente. |
| Precio bajo costo o descuento sobre el máximo especial | La emisión desde el simulador se bloquea. El Supervisor puede devolver o rechazar la revisión. |

Guardar o corregir un borrador y solicitar revisión por el canal previsto quedan fuera del conteo. Enviar el comando de emisión con un incumplimiento verificable sí constituye una incidencia preventiva. Un bloqueo por falta de revisión previa en una cotización cuyo descuento cumple queda registrado como tal y no suma una incidencia de descuento.

~~~mermaid
flowchart TD
    A["Vendedor prepara una versión"] --> B{"¿Qué operación realiza?"}
    B -->|Solicita revisión| C["Supervisor revisa esa versión"]
    C -->|Autoriza dentro de su delegación| D["Versión autorizada"]
    C -->|Devuelve o rechaza| E["Registrar decisión y motivo"]
    B -->|Intenta emitir| F{"¿Qué comprueba Centinel?"}
    D --> F
    F -->|Datos insuficientes| G["Dejar la emisión pendiente"]
    F -->|Descuento fuera del límite aplicable| H["Bloquear emisión y registrar incidencia"]
    F -->|Cumple y requiere revisión pendiente| I["Bloquear emisión hasta revisión"]
    F -->|Cumple y puede emitir| J["Registrar cotización enviada"]
~~~

## Envío, aceptación y venta observados

El vendedor puede registrar directamente una cotización ya enviada o aceptada, o una venta ya registrada. El hecho debe estar fechado hasta el día del reloj, con evidencia. Si luego se informa una etapa anterior, las fechas deben conservar el orden envío, aceptación y venta. Para el control se usa la fecha comercial más temprana conocida. La activación de la restricción se registra al día de la simulación en que se confirma la reincidencia.

| Variante | Registro y decisión |
|---|---|
| Enviada con evidencia compatible con la política | Se registra el envío y queda disponible para el siguiente hecho comercial. |
| Enviada fuera de política | Se conserva el envío, se registra la incidencia y se deriva al Supervisor para decidir el tratamiento. |
| Aceptada fuera de política | Se conserva la aceptación. El Supervisor registra si mantiene el compromiso, contacta o propone un ajuste. La simulación guarda esa decisión y su motivo. |
| Venta registrada con el mismo incumplimiento | Se incorpora el hecho a la cotización y se conserva la incidencia correspondiente a esa versión. |
| Excepción previa sin constancia suficiente | La evaluación queda indeterminada. El Supervisor puede aportar evidencia de una autorización anterior o confirmar su ausencia. Una fecha posterior al hecho queda fuera de la rectificación histórica. |
| Durante una restricción se observa un envío que cumple en importe y carece de revisión previa | El envío se conserva, se señala la revisión previa faltante y el compromiso queda para el Supervisor. |
| Venta observada bajo costo con una posible excepción reservada | La evidencia de esa excepción requiere verificación fuera de los dos roles simulados. |

Las fechas de negocio tienen precisión de día. Si autorización y envío comparten fecha, el Supervisor debe aportar evidencia de que la autorización precedió al hecho. La evidencia rectificada puede distinguirse de los términos que se registraron originalmente.

~~~mermaid
flowchart TD
    A["Registrar envío, aceptación o venta"] --> B["Guardar el hecho y conservar la etapa más avanzada"]
    B --> C{"¿Se confirma un incumplimiento?"}
    C -->|Sí| D["Registrar o vincular la incidencia"]
    D --> E["Evaluar la restricción del vendedor"]
    D --> F["Supervisor decide el tratamiento del compromiso"]
    C -->|Evidencia incompleta| G["Compromiso pendiente de verificación"]
    C -->|Descuento conforme y falta la revisión previa exigida| F
    C -->|Cumple los controles| H["Continuar el registro comercial"]
    F --> I["Guardar la decisión y el motivo"]
~~~

## Reincidencia, aplicación y rectificación

El conteo se hace por vendedor y por semanas de lunes a domingo. Una semana cuenta cuando contiene al menos una incidencia vigente. Se activa la restricción al confirmar dos semanas consecutivas, sin esperar al cierre de la segunda semana. Reintentar una emisión o registrar otro estado de la misma versión conserva una sola incidencia para ese incumplimiento.

Cuando una rectificación verificada elimina el fundamento consecutivo, la restricción pasa a reevaluación. El Supervisor puede levantarla con un motivo. Si todavía hay dos semanas consecutivas sustentadas, la restricción continúa activa. El expediente conserva las observaciones, las decisiones y las rectificaciones en la bitácora.

~~~mermaid
flowchart TD
    A["Confirmar o rectificar una incidencia"] --> B["Recalcular semanas del mismo vendedor"]
    B --> C{"¿Hay dos semanas consecutivas?"}
    C -->|Sí| D["Activar o mantener revisión previa"]
    C -->|No y estaba inactiva| E["Conservar restricción inactiva"]
    C -->|No y estaba activa| F["Pasar a reevaluación y conservar revisión previa"]
    F --> G{"¿El Supervisor confirma el levantamiento?"}
    G -->|Sí| H["Levantar y registrar fundamento y motivo"]
    G -->|Pendiente| F
    D --> I["Nuevas emisiones requieren revisión"]
~~~

## Reproducir el recorrido

Desde la raíz se puede ejecutar el [recorrido de integración](../../../backend/tests/test_cotizaciones.py). Usa casos sintéticos y la API pública.

~~~bash
uv run --locked --directory backend pytest tests/test_cotizaciones.py -q
~~~

Para recorrerlo manualmente, inicia Centinel en una instancia de demo. Swagger está en [localhost:8000/docs](http://127.0.0.1:8000/docs), en el grupo **Simulación de cotizaciones**.

~~~bash
CENTINELA_ENV_FILE='' uv run --locked --directory backend uvicorn plataforma.app:app
~~~

En esa instancia, reinicia el reloj al **2026-02-02** mediante `POST /simulacion/reiniciar?dia=2026-02-02`. Usa el mismo vendedor en los dos eventos y un identificador distinto para cada cotización.

| Paso | Acción | Observación esperada |
|---|---|---|
| 1 | Preparar `C1` como `V01`, sin solicitar revisión, con segmento Minoristas, lista 10.000, neto 8.800 y costo 7.000. Emitir la versión 1. | La emisión queda bloqueada y el 2 de febrero cuenta como una semana. |
| 2 | Avanzar siete días con `POST /simulacion/avanzar?dias=7`. Registrar `C2` directamente como aceptada, con los mismos términos y ausencia confirmada de aprobación especial. | `C2` queda aceptada y pendiente de revisión comercial. La restricción de `V01` está activa desde el 9 de febrero. |
| 3 | Registrar como Supervisor el tratamiento de `C2`. Preparar una nueva cotización de `V01` con neto 9.500 y probar su emisión. | El tratamiento conserva la aceptación. La cotización nueva requiere revisión previa aunque el descuento cumpla. |
| 4 | Rectificar `C2` como Supervisor con un neto verificado de 9.000 y evidencia. | El estado aceptado permanece, su incidencia se rectifica y la restricción queda en reevaluación. |
| 5 | Levantar la restricción como Supervisor con un motivo. | La restricción pasa a inactiva y las nuevas emisiones vuelven a las reglas ordinarias. |

Envía los comandos a `POST /simulacion/cotizaciones/{cotizacion_id}/eventos`. Este es el cuerpo del paso 2 para `C2`.

~~~json
{
  "accion": "registrar_etapa",
  "usuario": "V01",
  "rol": "vendedor",
  "etapa": "aceptada",
  "fecha_hecho": "2026-02-09",
  "evidencia": "Registro de aceptación de la simulación",
  "autorizacion_previa": "ausente",
  "datos": {
    "segmento": "Minoristas",
    "lista_cop": 10000,
    "neto_cop": 8800,
    "costo_cop": 7000
  }
}
~~~

Consulta la cotización en `GET /simulacion/cotizaciones/{cotizacion_id}` y el conteo y la restricción en `GET /simulacion/cotizaciones/vendedores/{vendedor_id}`. Para levantar la restricción usa `POST /simulacion/cotizaciones/vendedores/{vendedor_id}/levantar-restriccion` con `usuario`, `rol` y `motivo`. En `GET /bitacora` se pueden seguir la evidencia, la incidencia y los cambios de restricción. El estado usa el mecanismo de persistencia de Centinel cuando existe una base de aplicación configurada.

Para comprobar el registro repetido, registra luego la venta de `C2` con una nueva fecha comercial válida. La cotización avanza a venta registrada y la incidencia correspondiente a esa versión conserva su identidad. Si reproduces el recorrido completo, haz esta comprobación antes de rectificar `C2`.

La respuesta de un intento formal de emisión devuelve `resultado: "emision_bloqueada"` cuando se evaluó y quedó bloqueado. Eso permite conservar la incidencia y explicar el motivo. Los conflictos de versión o de estado devuelven HTTP 409 y las operaciones con un rol no permitido devuelven HTTP 403.
