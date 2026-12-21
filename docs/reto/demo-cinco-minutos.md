# Demo reproducible de cinco minutos

Reproduce la demo desde Swagger (`/docs`) con el kit y las vistas de PostgreSQL cargados, según [operación](../operacion/configuracion.md). Usa `POLITICAS_BUSQUEDA=catalogo` para cubrir todos los tipos financieros. Los análisis con proveedores requieren sus claves. Para una demo con datos sintéticos y sin proveedores, elige un [recorrido de simulación](../README.md#simulaciones-por-api).

Antes de la presentación, reinicia la instancia de demo en **2026-09-29** con `POST /simulacion/reiniciar?dia=2026-09-29` y avanza un día mediante `POST /simulacion/avanzar?dias=1`. Así el corte final es **2026-09-30** y también corre el Vigía SQL de cartera. Reiniciar directamente en el último día y llamar a `/simulacion/evaluar` solo ejecuta los detectores de snapshot; no crea cartera. En modo CSV se puede mostrar ese recorrido parcial, indicando que Cartera necesita PostgreSQL.

Reiniciar archiva el estado persistente y conserva auditoría; usa exclusivamente la instancia de demo. Espera a que terminen los análisis y verifica que haya propuestas antes de presentar. Mantén el mismo corte entre preparación y aprobación. Antes de aprobar y de ejecutar, el backend comprueba la versión revisada, el episodio, el corte, la política y los datos. En Cartera SQL vuelve a consultar al cliente y compara la huella de cuatro consultas. Si cambian los datos, solicita otro análisis y revisa la nueva propuesta. El replay identifica C0061 al corte final; obtén los IDs reales de la respuesta, sin asumir que `A-0001` siempre es mora.

| Tiempo | Demostración | Explicación |
|---|---|---|
| 0:00–0:40 | `GET /config`, `GET /alertas?bandeja=bandeja` y `GET /cartera/control` | Ejemplos de churn, mora y descuentos, autonomía Propone y autoridades simuladas. La guía de mora documenta el triage SQL |
| 0:40–1:30 | `GET /alertas/{id}` para un expediente de churn | Pedidos no cancelados ≥10, ausencia >3 intervalos, datos, entidad y corte. La causa puede seguir desconocida |
| 1:30–2:10 | `POST /chat` para consultar la actividad o cartera del cliente | Respuesta con consulta adjunta. Las decisiones se registran por su propio endpoint |
| 2:10–3:10 | Alternativas y dependencias; plan combinado, indicaciones y consecuencias | Contacto, Cartera/Compras cuando corresponde y preparación de oferta. Beneficio de retención no cuantificado. Si el proveedor no propuso combinación, identificarlo sin fingirla y mostrar el recorrido combinado de la prueba simulada |
| 3:10–4:10 | `POST /alertas/{id}/decision` para editar y luego aprobar la versión guardada | Solo la aprobación de la versión vigente habilita artefactos internos. Las excepciones requieren autoridad propia |
| 4:10–5:00 | `GET /alertas/{id}`, `POST /alertas/{id}/seguimientos` y `GET /bitacora?alert_id={id}` | Contrastar aprobación, artefactos y contacto. Al corte final, los siguientes 7/30/60 días quedan fuera de la cobertura del kit |

Para mostrar seguimiento observable usa otra simulación y ejecuta un plan antes de septiembre. El monitor cuenta 7/30/60 días desde la ejecución sandbox y genera revisiones hasta el fin del kit. La respuesta del cliente se registra como un evento comercial separado.

Para la fecha de primera detección de tendencia de C0496, reinicia en 2026-07-01 y avanza de a un día hasta 2026-07-09. Los avances largos consultan cartera solo en su día final, por lo que no reproducen todas las fechas intermedias del replay diario.

Pruebas de respaldo: `test_plan_combinado_version_parametros_tareas_y_no_duplicacion`, `test_oferta_concreta_excepcion_independiente_y_reaprobacion`, `test_mora_recorrido_humano_y_recurrencia` y `test_reinicio_en_pausa_y_con_decision_pendiente_no_duplica`. El [informe de cumplimiento](cumplimiento-kit.md) distingue resultados ejecutados de validaciones pendientes con proveedores reales.
