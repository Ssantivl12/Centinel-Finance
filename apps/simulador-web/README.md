# Vista de planta del simulador

El frontend React y Three.js vive en `apps/simulador-web`. La API de reproducción vive en `simulacion_operativa/servidor.py` y usa el generador y enrutador del simulador independiente. Ambos son paquetes del mismo repositorio. La API de Centinel que vive en `backend/` tiene su propio arranque.

## Desarrollo local

Desde la raíz del repositorio, con Node 22.12 o posterior y Python 3.12 o posterior:

```bash
npm ci
python3 -m simulacion_operativa.servidor
```

En otra terminal:

```bash
npm run dev:simulador
```

Abre http://localhost:5173. Vite envía las solicitudes a la API del simulador en el puerto 8010.

## Usar en el homelab

```bash
npm ci
npm run build:simulador
python3 -m simulacion_operativa.servidor --web apps/simulador-web/dist
```

La aplicación y la API quedan en http://127.0.0.1:8010. Para habilitar la fuente de lotes, agrega `--lago data/simulacion/lago` y publica una corrida con el [enrutador de la simulación](../../simulacion_operativa/README.md#entrada-directa-y-data-lake-local). Los recursos del frontend se sirven localmente.

## Controles y representación

La planta ocupa toda el área inicial bajo la barra de navegación. El reloj, la cámara, las zonas y **Nueva corrida** están al pie del visor. El panel lateral **Actividad** muestra el estado al corte y las incidencias. Se puede ocultar y en pantallas estrechas empieza cerrado. Desplázate hacia abajo o elige **Ver bitácoras** para consultar los hechos por frente. Los enlaces del estado al corte llevan a la bitácora correspondiente.

- **Nueva corrida** cambia la fuente, el perfil, la fecha inicial y los días a reproducir. Para generación directa, la barra de intensidad escala las afectaciones habilitadas y la demanda de campaña. La duración de la campaña y las afectaciones usa el multiplicador estándar del simulador (`1×`).
- **Reloj** pausa, cambia la velocidad y permite retroceder o avanzar por hora y día. En lotes utiliza la hora de disponibilidad y el detalle conserva las tres fechas del hecho.
- **Vista de planta** enfoca bodegas, clasificación, recepción, patio de camiones o calle. **Recepción** abre un ángulo hacia las puertas traseras y retira la cubierta de la vista para mostrar la descarga. Arrastra para girar la cámara y usa los botones del visor para acercarla, alejarla o restablecerla.
- **Estado al corte** resume los cuatro frentes y muestra directamente las incidencias del día, con su hora y frente. Cada fila abre la evidencia del hecho. Durante la reproducción, las nuevas entradas muestran `+1` o el total del grupo en el contador correspondiente.
- **Bitácoras por frente** separan Comercial, Bodega, Despacho y Cartera. Cada lista muestra los hechos más recientes del día y se puede expandir. Abre un hecho para ver sus datos y sus tres horas, o usa **Ver en planta** para enfocar su zona.
- **Escenarios** muestra momentos encontrados en todo el período elegido. **Evidencia** abre el hecho que respalda el momento. **Ver en planta** pausa la corrida en su hora de disponibilidad y enfoca la zona correspondiente.

Si falla la carga, **Reintentar carga** aparece bajo la navegación en Planta y Escenarios. Puedes repetir la solicitud con la misma configuración o editarla desde **Nueva corrida**. Si había una corrida cargada, puedes seguir consultándola mientras reintentas.

La iluminación y las maniobras se reconstruyen con el reloj, incluso al saltar a otro corte. Los camiones de recepción y despacho llegan desde la calle, retroceden hasta el muelle y regresan a la calle. La maniobra puede empezar cuando el hecho está disponible y el patio queda libre. El tráfico de calle circula por el carril contrario. En recepción, el camión espera la descarga antes de cerrar las puertas y avanzar. La luz ámbar indica que quedaron unidades pendientes.

Las maniobras representan parte de la carga de cada hecho. Los operarios esperan en sus puestos y los encargados manipulan una caja visible entre el camión, la mesa o la cinta durante las transferencias. Los montacargas levantan la paleta desde un apoyo, la dejan en el siguiente y retroceden con las horquillas libres. Las incidencias nuevas resaltan en la lista y provocan una sacudida breve. Con movimiento reducido, las posiciones se reconstruyen al corte y la cámara cambia de foco directamente. La bitácora sigue disponible sin WebGL.

El motor 3D se carga al entrar en Planta y encuadra la escena en el espacio visible entre la barra de controles y el panel lateral. La resolución se ajusta a la carga durante la reproducción y recupera el nivel de detalle al pausar. En pausa se redibuja al cambiar el corte, la cámara o el tamaño del visor. Fuera de pantalla, el reloj sigue avanzando y la planta retoma el corte actual al volver. Con un renderizador por software, la planta reutiliza la imagen y la profundidad de la arquitectura entre cambios de cámara o de luz y usa sombras de contacto.

La señal de fuga se estima por cliente al corte diario con al menos cuatro solicitudes. Señala una pausa de dos días o más que alcanza el doble del intervalo mediano reciente. Sirve para investigar la causa de la ausencia. La API entrega hasta seis fechas anteriores al inicio por cliente a partir de solicitudes ya disponibles. En una semana habitual pueden aparecer hitos iniciales como una factura vencida. Para observar un bloqueo prolongado, publica esta corrida y elige **28 de enero de 2027** como primer día con **12 días** de reproducción.

```bash
python3 -m simulacion_operativa generar \
  --inicio 2026-11-23 --corrida mora-prolongada --semilla 19 --dias 100 \
  --duracion 3 --intensidad 3 --via lago --lago data/simulacion/lago \
  --minutos-lote 15 --retraso-minutos 5
```

```bash
npm run test:simulador
python3 -m unittest discover -s simulacion_operativa/pruebas -v
```
