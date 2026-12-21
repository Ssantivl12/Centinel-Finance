# Registro de consumo de IA

`GET /consumo-ia` devuelve el consumo de GPT, Claude y JEV, con llamadas, tokens de entrada y salida, costo estimado en USD y desglose por modelo.

Los adaptadores registran el uso antes de validar el contenido de la respuesta. Una respuesta con rechazo, truncamiento o esquema JEV inválido conserva su consumo; un error de transporte sin `usage` no permite conocer lo facturado. Los reintentos HTTP que no traen respuesta no añaden un registro ficticio. Los modelos reales devueltos por el proveedor determinan el desglose, incluido el modelo de respaldo de JEV.

El evento `consumo_ia` se escribe en una transacción de `Almacen` y se publica por SSE. Se incluyen las llamadas del orquestador, del selector del chat y de la redacción de informes. Los eventos de trazas y los costos acumulados de los informes no se suman otra vez.

## GPT en el backend y en desarrollo

Con `CENTINELA_IA=openai` y `OPENAI_API_KEY`, el backend usa [Responses con salidas estructuradas](https://developers.openai.com/api/docs/guides/structured-outputs) y `store=false`. Los mensajes y la evidencia se envían al proveedor. El adaptador valida los esquemas y restringe las herramientas del chat al catálogo local de lectura. La aprobación y los efectos permanecen en el backend. Para cambiar de modelo, configura `CENTINELA_GPT_MODEL` y verifica esquemas, herramientas y compatibilidad con `reasoning.effort=none`.

Desde `backend`, elige una vía para evaluar el mismo caso sintético de 90.000 COP sin causa documentada. El comando comprueba la cifra, la referencia y la incertidumbre. Un código de salida distinto de cero indica un fallo.

```powershell
# Sesión de ChatGPT en Codex. Comprueba primero los modelos disponibles en la cuenta.
codex debug models
uv run --frozen --python 3.12 python -m herramientas.evaluar_gpt --via codex --modelo-codex gpt-6.2-sol

# API de OpenAI con clave en el entorno y consumo propio.
uv run --frozen --python 3.12 python -m herramientas.evaluar_gpt --via api
```

El comando de Codex usa una carpeta temporal y una muestra fija. No recibe expedientes del negocio. Los comandos independientes muestran su resultado en consola y quedan fuera de `/consumo-ia`. Para probar el adaptador sin llamadas externas, ejecuta `uv run --frozen --python 3.12 pytest -q tests/test_gpt.py`.

## Tarifas y alcance

La estimación configurada para [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) usa 0,75 USD por millón de tokens de entrada, 0,075 USD para entradas en caché y 4,50 USD por millón de salida. Para otros modelos GPT se informa costo desconocido. Verifica la tarifa antes de presupuestar.

El cálculo usa las tarifas de `agentes/gpt.py`, `agentes/modelos.py` y `agentes/jev.py` para estimar el costo en USD. Un modelo desconocido, o tokens de caché de Claude sin tarifa configurada, incrementa `llamadas_sin_tarifa`. El resultado conserva esos tokens e identifica el costo conocido como parcial.

El historial comienza al activar esta instrumentación. No se atribuye gasto de ejecuciones anteriores a proveedores sin evidencia. Los tiempos `desde` y `hasta` son los de la bitácora, no fechas simuladas.

La persistencia sigue la de `Almacen`: PostgreSQL conserva los eventos en su auditoría; el modo en memoria se reinicia al reiniciar la API o la simulación. No se guardan prompts ni credenciales en los eventos de uso.

## Validación

`tests/test_consumo.py` cubre registro ante rechazo de Claude, uso de caché o modelo desconocido, reintentos JEV, respuestas inválidas con tokens, agregación sin doble conteo, precisión de importes pequeños y contrato HTTP vacío/con datos.
