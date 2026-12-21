# Simulación operativa de Distribuidora Andina

Genera una operación sintética que crece y sigue funcionando mientras acumula retrasos e incidencias puntuales. La simulación y el enrutador funcionan con Python 3.12 o posterior y archivos locales. Se ejecutan desde la raíz del repositorio como un proceso independiente de Centinel.

La [vista de planta en React](../apps/simulador-web/README.md) permite reproducir esos hechos, seguir las zonas de trabajo y consultar la actividad de cada día.

En **Escenarios**, la vista web busca momentos en el mismo flujo que usa la reproducción. La API obtiene los hechos con el enrutador en vía directa o con el lector de lotes. La escena y los enlaces a evidencia se reconstruyen por disponibilidad.

En **Escenarios → Investigar**, Centinel analiza los casos de esa reproducción mediante un adaptador de solo lectura. **Decidir** compara las alternativas de una señal compatible sin modificar la reproducción. [Arquitectura, evaluación y modos de operación](../docs/arquitectura/agentes-simulacion.md)

## Ejecutar una semana

```bash
mkdir -p data/simulacion

python3 -m simulacion_operativa generar \
  --inicio 2026-11-23 --corrida habitual --semilla 7 --perfil habitual \
  --evaluacion data/simulacion/habitual-privado.json \
  > data/simulacion/habitual.jsonl

python3 -m simulacion_operativa generar \
  --inicio 2026-11-23 --corrida campana --semilla 7 --perfil campana \
  --via lago --lago data/simulacion/lago --minutos-lote 15 --retraso-minutos 5 \
  --evaluacion data/simulacion/campana-privado.json

python3 -m simulacion_operativa leer --lago data/simulacion/lago --corrida campana \
  --hasta 2026-11-25T10:15:00-05:00
```

`--dias` define cuántos días se observan, siete por defecto. `--historial` agrega actividad sintética previa, 56 días por defecto, para obtener compras, costos y facturas anteriores al primer corte observado. Ambos usan un reloj continuo en Colombia. Los turnos tienen ventanas y el canal web, los registros bancarios y los cortes pueden generar actividad fuera de ellas. Los pedidos, órdenes de compra y facturas cruzan días. El informe privado cuenta los que siguen abiertos al final.

`--crecimiento-semanal` regula el crecimiento del volumen de solicitudes. `--perfil campana` agrega solicitudes y aumenta cantidades y demoras dentro de una ventana sorteada. `--intensidad` y `--duracion` escalan la magnitud y la persistencia de las afectaciones sintéticas, con valores de 0,25 a 3. Usa `--sin-incidentes` para observar variación normal. Una semana con incidentes habilitados puede terminar con alguna afectación pendiente de manifestarse o resolverse.

## Escenarios y hechos observables

| Problema del kit | Hechos que genera la operación | Variación |
|---|---|---|
| Erosión del margen | Cambio de costo de proveedor, facturación con costo al momento de venta y revisión posterior de lista. | SKU, salto de costo, demora de revisión y duración del costo. |
| Mora creciente | Factura abierta, vencimiento, cambio de tramo, aviso bancario y verificación de Cartera. | Cliente, probabilidad de demora, fecha de pago y demora de verificación. Si se supera el tramo de bloqueo, Dirección Financiera registra el levantamiento tras el saneamiento. |
| Quiebre de stock | Caída del disponible, orden a proveedor, vencimiento, recepción parcial y reposición. | SKU y bodega, fracción pendiente y demora hasta que llega el saldo. |
| Descuentos fuera de política | Solicitud, revisión, versión emitida, aceptación y facturación. Un canal externo puede dejar constancia de un exceso sin aprobación. | Vendedor, frecuencia y puntos de exceso. Las revisiones válidas registran por separado la actuación de Supervisión. |
| Fuga de clientes | Historial regular que se interrumpe y puede retomarse durante la corrida. | Inicio, duración y frecuencia de compras omitidas. El corte diario permite evaluar silencios usando el historial observable. |
| Venta bajo costo | Un precio desactualizado del canal web puede producir ventas facturadas bajo costo. Se incluye con los demás incidentes operativos. | Producto, persistencia y diferencia de precio. El archivo público contiene precio, costo y neto. |

Un pedido puede acumular condiciones de varios escenarios. La aceptación precede a la confirmación. El disponible se comprueba al comprometer, y el despacho de contado exige verificación de pago. El vencimiento de una promesa y la entrega real son hechos distintos. Los roles son actores de la operación sintética y sus actuaciones quedan atribuidas a las fuentes correspondientes. [Guía de escenarios del proyecto](../GUIA_DE_ESCENARIOS.md)

## Entrada directa y data lake local

Ambas vías transportan un JSON por hecho. Cada hecho contiene `id_evento`, `tipo`, `entidad_id`, `fuente`, `ocurrio_en`, `conocido_en`, `disponible_en` y `datos`. Un pago puede haber ocurrido antes de que Cartera lo verifique, y el lote puede publicarse tiempo después. Los tres tiempos se conservan.

- La vía **directa** emite JSONL a la salida estándar a la hora conocida. El lago escribe lotes JSONL cerrados bajo `<lago>/<corrida>/`. La publicación atómica usa un archivo temporal y un enlace en el mismo sistema de archivos.
- El modo rápido predeterminado completa toda la corrida. Para revisar evidencia al corte en ese modo, lee el lago con `--hasta`. Para un consumidor que observe llegadas durante la corrida, ejecuta el productor con `--velocidad 3600` para avanzar una hora virtual por segundo real. El historial se publica al comienzo y el reloj conserva las pausas durante la parte observada.
- En un homelab, comparte con lectores solo el volumen del lago, como solo lectura y con permisos de lectura para el usuario del productor. El estado del productor queda en el directorio hermano `.<nombre-del-lago>-productor`. Ahí se guarda la semilla y la configuración de publicación. La evaluación privada opcional debe guardarse fuera del volumen público.
- Volver a ejecutar la misma corrida por lotes con la misma configuración recupera la semilla y repone lotes faltantes. Una configuración distinta requiere otra identidad. El lector devuelve un hecho por identidad en cada reproducción y rechaza duplicados contradictorios. En una integración futura, el consumidor debe guardar su propio avance entre invocaciones.
- El generador v2 incorpora venta bajo costo a los incidentes normales. Usa otra identidad para generar nuevamente una corrida de v1. Los lotes ya publicados se pueden leer con el mismo comando.

## Comprobar

```bash
python3 -m unittest discover -s simulacion_operativa/pruebas -v
```

Las pruebas siguen los hechos desde el generador hasta ambas vías, verifican los cortes y la reanudación, y reconstruyen asignaciones, ventas y pagos para comprobar su coherencia. La salida privada registra la configuración sorteada y las veces que cada afectación llegó a aplicarse, con la primera y última vez. Las cifras y distribuciones de esta primera versión son sintéticas y sirven para probar comportamiento operativo. [Generador](operacion.py) · [Enrutador](enrutador.py)
