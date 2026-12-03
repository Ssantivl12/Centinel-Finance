# Registro de consumo de IA

`GET /consumo-ia` devuelve el consumo de Claude y JEV, con llamadas, tokens de entrada y salida, costo estimado en USD y desglose por modelo.

Los adaptadores registran el uso antes de validar el contenido de la respuesta. Una respuesta con rechazo, truncamiento o esquema JEV inválido conserva su consumo; un error de transporte sin `usage` no permite conocer lo facturado. Los reintentos HTTP que no traen respuesta no añaden un registro ficticio. Los modelos reales devueltos por el proveedor determinan el desglose, incluido el respaldo de Claude.

El evento `consumo_ia` se escribe en una transacción de `Almacen` y se publica por SSE. Se incluyen las llamadas del orquestador, del selector del chat y de la redacción de informes. Los eventos de trazas y los costos acumulados de los informes no se suman otra vez.

## Tarifas y alcance

El cálculo usa las tarifas de `agentes/modelos.py` y `agentes/jev.py` para estimar el costo en USD. Un modelo desconocido, o tokens de caché de Claude sin tarifa configurada, incrementa `llamadas_sin_tarifa`. El resultado conserva esos tokens e identifica el costo conocido como parcial.

El historial comienza al activar esta instrumentación. No se atribuye gasto de ejecuciones anteriores a proveedores sin evidencia. Los tiempos `desde` y `hasta` son los de la bitácora, no fechas simuladas.

La persistencia sigue la de `Almacen`: PostgreSQL conserva los eventos en su auditoría; el modo en memoria se reinicia al reiniciar la API o la simulación. No se guardan prompts ni credenciales en los eventos de uso.

## Validación

`tests/test_consumo.py` cubre registro ante rechazo de Claude, uso de caché o modelo desconocido, reintentos JEV, respuestas inválidas con tokens, agregación sin doble conteo, precisión de importes pequeños y contrato HTTP vacío/con datos.
