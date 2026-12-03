# Ventas bajo costo: aviso al gerente

Revisión del 2026-10-03 contra `main` (`908ef09`): detector, API, trabajos, informe y revisión en el detalle. La prueba con el kit que sigue es una referencia histórica, no una ejecución nueva en este checkout.

Sexto problema de negocio. Cada línea **facturada** cuyo neto es menor que `cantidad × costo_unitario` genera un aviso al gerente. Se suman solo las pérdidas de esas líneas, sin compensarlas con productos rentables del mismo pedido. Se excluyen pedidos cancelados, pendientes, cantidades no positivas y fechas posteriores al corte. El costo es el registrado en la línea de venta, no un costo futuro del catálogo. Los importes se presentan en COP, redondeados al peso como el resto de la Bandeja.

## Flujo disponible

1. La simulación evalúa este detector al avanzar o evaluar el día. `POST /ventas/evaluar` permite dispararlo por separado, sin ejecutar los otros detectores: el sistema que factura debe llamarlo **después de confirmar la venta en la fuente configurada**.
2. La API guarda un resumen inmediato y emite `notificacion` por SSE. Todas las pérdidas llegan a Bandeja, incluidas las originadas en una lista desactualizada o una causa aún desconocida.
3. Con `ANTHROPIC_API_KEY`, se encola la redacción con Claude. Con `APP_DATABASE_URL`, el trabajo sobrevive al reinicio; sin base de aplicación se ejecuta en segundo plano en el proceso. La notificación no espera al modelo. Sin clave, ante fallo del modelo o cifras sin respaldo tras un reintento, queda el resumen automático.
4. En el detalle, el gerente lee quién registró la venta, cuánto se perdió, los productos implicados, la gravedad orientativa y el aporte comercial observado. Puede agregar una nota y marcarla como revisada. La acción y las consultas quedan en Bitácora; no ejecuta medidas sobre el trabajador ni recupera el dinero.

No existe conexión automática a un ERP ni un consumidor de eventos de facturación. Para notificar al momento de una venta real, hay que conectar su evento confirmado a `/ventas/evaluar`. El endpoint lee CSV/PostgreSQL al **reloj simulado actual**, no recibe ni inserta ventas. En la demo se puede usar «Evaluar día». Los avisos aparecen dentro de Centinela; no se envían correos, WhatsApp ni notificaciones del sistema operativo. SSE funciona en un proceso; al reconectar se actualiza la Bandeja con las alertas persistidas.

## Informe y criterios

- **Pérdida realizada:** neto facturado menos costo de las unidades, mostrado como pérdida positiva. Se separa del total «en riesgo».
- **Aporte:** ventas y margen bruto de los últimos 30 días al corte, incluidas las pérdidas; porcentaje y posición entre vendedores activos. Es actividad atribuida al ID del vendedor en el pedido, no utilidad neta ni una estimación causal de su trabajo. Se utilizan los IDs anonimizados del kit.
- **Gravedad:** pérdida acumulada del episodio dividida por margen bruto de 30 días; baja debajo de 1%, media desde 1% y alta desde 5%. Si el margen es cero o negativo se considera alta y no se inventa un porcentaje. Son criterios orientativos de la aplicación, no umbrales de COM-POL-002.
- **Posible causa:** precio inferior a la lista, descuento que supera el tope aplicable, lista que no cubre el costo o causa por verificar cuando faltan datos. Un precio compartido con otros vendedores se señala como posible error de carga. El registro de vendedor no prueba responsabilidad personal.
- **Política:** COM-POL-002 exige aprobación escrita de Gerencia General para vender bajo costo. La marca de aprobación de descuento no demuestra esa autorización. Antes de la vigencia de la política se detecta la pérdida sin citarla como obligación vigente.

Las cifras se calculan en Python. Claude recibe los hechos del vendedor y un borrador, sin filas de importes de otros vendedores; se contrastan las cifras y los IDs mencionados. El titular conserva siempre vendedor, fecha y pérdida calculados. Esta validación numérica no demuestra que toda interpretación sea correcta; la revisión sigue siendo del gerente. `MODELO_INFORME` está fijado a `claude-opus-5-5` en la [configuración local](../../../backend/agentes/modelos.py), mediante el cliente Anthropic compartido. El nombre es configuración del repositorio, no una comprobación de disponibilidad o precio del proveedor.

## Repeticiones y revisión

Un episodio agrupa al vendedor mientras sigan llegando pérdidas. Una segunda venta del mismo día actualiza el expediente y vuelve a avisar; releer las mismas ventas no duplica alertas, avisos ni llamadas al modelo. Una variación ajena en la fuente no reabre el caso. Siete días sin pérdidas pasan el episodio a observación.

Una revisión cierra el episodio sin borrar evidencia. Si aparece otra venta del mismo día, el expediente vuelve a requerir revisión con el total actualizado; la nota anterior sigue en Bitácora. Una venta de otro día después del cierre abre un nuevo episodio. Envía la versión del informe consultado al confirmar la revisión. Si llega otra venta antes de confirmar, la API devuelve un conflicto 409 para que se revise la versión nueva. Una respuesta atrasada de Claude no sobrescribe un informe de ventas más reciente.

## Prueba con el kit

Con la API apuntando al kit, estas llamadas **reinician la demo** y muestran un caso reproducible sin necesitar modelos de inventario/pricing:

```powershell
Invoke-RestMethod -Method Post 'http://localhost:8000/simulacion/reiniciar?dia=2026-09-30'
Invoke-RestMethod -Method Post 'http://localhost:8000/ventas/evaluar'
Invoke-RestMethod 'http://localhost:8000/alertas?tipo=venta_bajo_costo'
```

En el CSV local al 2026-09-30: V10, una línea, pérdida de **50.951 COP** y margen bruto de 30 días de **22.552.838 COP**. La clasificación indica lista que no cubre el costo. Repetir `/ventas/evaluar` no genera otro aviso.

Pruebas automatizadas: `backend/tests/test_bajo_costo.py` cubre cálculo, causas, cancelaciones, límites de fecha, margen cero, política no vigente, aviso previo al modelo, deduplicación al restaurar el estado, revisión concurrente, informe obsoleto y respaldo ante errores/cifras inventadas. La prueba del cliente Claude usa un doble de API; no verifica credenciales ni disponibilidad del servicio externo.
