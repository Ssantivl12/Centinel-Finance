# Escenario: churn comercial

Revisado el 2026-10-03 contra `main` (`908ef09`). Detección, grafo, registro comercial y monitor de resultados integrados; pricing e inventario conservan servicios propios.

**Propósito.** Detectar interrupciones de recompra y deterioro parcial mientras el cliente aún compra. «Cliente en fuga» es el nombre del contrato (`cliente_en_fuga`), no una baja confirmada. La causa solo se afirma cuando la evidencia la sustenta; la mayoría de hallazgos nuevos piden diagnóstico comercial.

La [simulación de diagnóstico](simulacion-diagnostico.md) reproduce la misma ausencia con una restricción financiera, un faltante del SKU habitual o una causa abierta. Incluye revisión por evidencia tardía y recuperación de tareas.

Documentos de esta carpeta: [alcance y límites](alcance-y-limitaciones.md), [datos y reglas](datos-y-reglas.md) y [replay del kit](evaluacion-kit.json). La [arquitectura general](../../arquitectura/README.md) explica cómo llega la alerta a la API.

## Qué ocurre de principio a fin

1. `backend/datos/clientes.py` crea un Snapshot al corte desde CSV o vistas de solo lectura; excluye fechas posteriores. `backend/datos/churn.py` calcula ventanas y cohortes. `backend/vigia/clientes.py` produce alertas por cadencia o deterioro parcial.
2. Un comprador regular con más de tres intervalos habituales sin compra puede ir a Bandeja; las señales exploratorias de deterioro van a Digest. La detección no produce una probabilidad de abandono.
3. `backend/agentes/investigacion.py` entrega actividad, exposición, tres ventanas y coincidencias de cohortes. El agente puede pedir cartera, productos habituales, historial, mezcla, precios y mora previa. Cada consulta queda registrada con corte y huella.
4. El Analista separa hecho e hipótesis. El Estratega presenta de una a tres alternativas que pueden combinar acciones con dependencias del catálogo comercial. Ante causa desconocida, contacto e investigación tienen responsable, evidencia faltante y seguimiento; descuentos, crédito y disponibilidad se someten a sus políticas.
5. Tras la aprobación humana, el Ejecutor crea borradores o tareas en sandbox. El Outcome Monitor (`backend/vigia/resultados.py`, `revisar_recompra`) revisa a 7, 30 y 60 días de la ejecución, al avanzar el reloj, sobre el snapshot de cada fecha: recompra, ventas y margen desde la ejecución, y si el detector que abrió la alerta sigue disparando. Se resuelve solo con recompra y señal apagada; a los 60 días sin eso queda sin resolver. Las revisiones quedan en `DetalleAlerta.verificaciones`, igual que en cartera. Una recompra no demuestra que la acción la causó; un pedido aislado que no rompe la señal no resuelve.

## Qué, consecuencias y acción

| Hecho observado | Consecuencia posible | Sugerencia | Consecuencia de sugerirla |
|---|---|---|---|
| Menos compras o menor ticket | Si persiste, menor venta o margen | Contactar para confirmar necesidades y calendario | Puede consumir tiempo sin beneficio si el patrón es normal; registrar el motivo y medir resultados |
| Una sola línea o canasta de menor precio | Puede caer la amplitud o rentabilidad | Revisar mezcla y surtido antes de cotizar | Una oferta no validada puede reducir margen o incumplir política |
| Cambio de canal o vendedor | Puede ser una reasignación interna | Conciliar compras totales y responsable comercial | Evitar contactos duplicados y atribución errónea |
| Mora previa o producto con cobertura baja | Puede limitar compras, sin probar el motivo | Coordinar con Cartera o Compras | No prometer crédito o entrega sin aprobación y disponibilidad confirmada |
| Varios clientes de una cohorte deterioran actividad | Puede existir un problema común que se extienda | Comparar afectados y no afectados; revisar cronología, precio, suministro y atención | Culpar a un vendedor o proveedor sin prueba puede inducir una medida equivocada |

El monto de la alerta es **ventas históricas de referencia en riesgo**, no pérdida confirmada. Los beneficios de las tareas de retención figuran como no cuantificados porque el kit no tiene resultados históricos de intervenciones ni contrafactual.

## Resultado conocido y límites

En el kit oficial al 2026-09-30 hubo 33 alertas por cadencia y 7 revisiones adicionales por deterioro parcial. C0061 fue el único caso de churn en Bandeja. Ninguna cohorte cumplió conjuntamente los umbrales; eso no descarta un problema colectivo fuera de esos criterios. Los siete casos adicionales siguen comprando y requieren investigación. [Cifras y clientes](evaluacion-kit.json).

El kit cubre un solo año; no permite confirmar estacionalidad anual. No registra causa de salida, reclamos, competencia, calidad del servicio ni resultado causal de una campaña. Ciudad, segmento, proveedor y estados de cancelación carecen de versiones históricas. El [alcance completo](alcance-y-limitaciones.md) clasifica cada fenómeno por cobertura y pendiente.

## Para reproducir

Desde `backend`, con el kit en `data/Kit_Equipos` relativo a la raíz del repositorio. Adapta `--kit` si está en otra ubicación:

```powershell
uv run python -m herramientas.evaluar_churn --kit ../data/Kit_Equipos --corte 2026-09-30
uv run pytest tests/test_churn_ampliado.py tests/test_retencion.py
```

`infra/db/06_churn_dimensiones.sql` añade canal y proveedor a las vistas usadas en Postgres; el servicio de migraciones lo aplica a bases existentes. Los resultados SQL y el contraste multisemilla anteriores están en [cumplimiento](../../reto/cumplimiento-kit.md); no se repitieron durante esta revisión documental. Los umbrales exploratorios deben calibrarse antes de llevarlos a Bandeja. Consulta [operación](../../operacion/configuracion.md) para configurar las fuentes.
