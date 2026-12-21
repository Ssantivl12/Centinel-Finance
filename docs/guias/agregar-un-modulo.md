# Cómo agregar un escenario

Revisión del 2026-10-03 contra `main` (`908ef09`). Hay tres patrones: **alertas investigadas por agentes** (churn, cuatro tipos de cartera, descuentos, margen/precio y quiebre), **notificaciones con informe y revisión** (ventas bajo costo) y **servicios analíticos a petición** (pricing/inventario). Define primero el ciclo necesario; un modelo no queda conectado al Vigía solo por existir en una carpeta.

## Alertas: detector, evidencia y flujo

1. **Datos y corte.** Agrega consultas fijas parametrizadas sobre vistas `centinela.v_*` o un adaptador CSV explícito. Registra resultados mediante `ConsultaRegistrada`, con corte y huella. Las vistas nuevas requieren `GRANT SELECT` y un paso de migración.
2. **Detector.** Implementa regla, elegibilidad, exposición y deduplicación. `_barrer_todo` en `plataforma/app.py` llama a churn, descuentos, margen, quiebre y ventas bajo costo por snapshot. Cartera usa `DETECTORES` de `vigia/__init__.py`, solo al avanzar y en el día final. Registra el detector en el circuito correspondiente y documenta si requiere SQL, CSV o modelo.
3. **Política y alternativas.** Los extractos de `agentes/politicas.py` son datos con vigencia, no instrucciones del modelo. Las alternativas y sus importes se calculan en Python; copia el patrón de `acciones.py` o `retencion.py`. Separa dinero expuesto de beneficio de una acción.
4. **Registro.** Añade el escenario en `agentes/escenarios.py`. Cartera usa `consultas` SQL y `prefiere_sql=True`, con `desde_snapshot` de respaldo; descuentos/margen/quiebre usan `desde_snapshot`; churn pasa por la investigación adaptativa de `EvidenciaCliente`. Amplía los adaptadores cuando sea necesario. Define `modulo_politicas` en el registro del escenario. La recuperación con pgvector lee ese campo de `ESCENARIOS` en `agentes/recuperacion_politicas.py`.
5. **Evaluador.** Si el escenario necesita juicios propios del evaluador (por ejemplo, probabilidad de éxito por opción), defina `preguntas_jev` en su registro; las respuestas quedan en `evaluacion_opciones` del paquete, con JEV o con el respaldo.
6. **Propuesta y ejecución.** El grafo existente sirve para evidencia, análisis, verificación, propuesta y pausa. Revisa los guardrails específicos, tipos de parámetros, roles, idempotencia y vigencia del contexto. Añade una herramienta sandbox solo si hace falta un artefacto nuevo.
7. **API/interfaz.** Si agregas contratos, regenera OpenAPI y tipos. Verifica que los anexos y formularios soporten la semántica nueva, no solo la forma JSON.
8. **Evaluación.** Prueba límites de política, ausencia de futuro, datos insuficientes, deduplicación, rechazo/edición/aprobación y ejecución idempotente. Usa modelos simulados en las pruebas automáticas; las consultas SQL reales se marcan `db`.

No copies los ID sembrados del kit como condición de detección. Documenta lo que un indicador prueba y lo que sigue siendo hipótesis. El verificador de cifras no reemplaza pruebas de causalidad ni la validación de la fórmula.

Para medir resultados añade un verificador a `VERIFICADORES` (SQL) o `VERIFICADORES_SNAPSHOT` en `vigia/resultados.py`. El monitor cuenta desde la ejecución y publica `DetalleAlerta.verificaciones`; `/seguimientos` es el registro comercial. Un tipo nuevo no recibe cierre manual ni monitor automáticamente. Tampoco asumas invalidación por corte/huella si la alerta no incluye `data_version`.

## Notificaciones con informe

`datos/bajo_costo.py`, `vigia/bajo_costo.py` y `agentes/informe.py` muestran el flujo sin grafo: cálculo determinista, informe de plantilla inmediato, trabajo opcional `informar`, SSE y acuse de revisión. Conserva idempotencia ante ventas repetidas y control de versión del informe; no conectes una notificación al ejecutor de planes si solo requiere lectura y revisión gerencial.

## Servicios analíticos

Pricing e inventario muestran el patrón: módulo de datos/features, entrenamiento fuera de la API, artefacto verificable, validación temporal, servicio de inferencia y CLI. Deben declarar:

- Objetivo, variables, tratamiento de ceros, stock y datos ausentes.
- Corte máximo de entrenamiento y validación que reproduzca el uso previsto.
- Restricciones de decisión y separación entre predicción, optimización y política.
- Supuestos de extrapolación, incertidumbre y respuesta cuando falta evidencia.
- Ruta del artefacto, fuente de datos, esquema de respuesta y permisos de lectura.

Para convertir un servicio en una propuesta aprobable, agrega detector si corresponde, registro de evidencia, catálogo de acción, pausa y ejecución sandbox. Ninguna de esas piezas aparece automáticamente por exponer un endpoint.

## Comprobaciones y documentación

Sigue [Contratos y API](../arquitectura/contratos-y-api.md) para regenerar interfaces y [Operación](../operacion/configuracion.md) para ejecutar pruebas. El script de análisis real presupone un expediente presente; no lo uses como sustituto de un detector o de la carga de datos.

Añade `docs/modulos/<nombre>/README.md` con fuentes, reglas, uso, validación y límites; enlázalo desde el índice y actualiza arquitectura/pendientes. Conserva resultados medidos con fecha y procedencia. No añadas cronogramas de tareas ya ejecutadas como si fueran documentación de operación.
