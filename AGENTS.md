# Instrucciones para trabajar en Centinel Finance

El acuerdo explícito se exige únicamente al cambiar decisiones de diseño o comportamiento ya acordadas para las simulaciones nuevas. Antes de aplicar un cambio, explica la decisión vigente, la propuesta, el motivo y las consecuencias para los estados, la autoridad, los efectos y la evidencia. Si afecta pruebas, documentación o consumidores, incluye ese impacto. Aplica el cambio después del acuerdo y actualiza el recorrido documentado.

El backend anterior se puede mantener, adaptar o reemplazar por flujo o capacidad dentro del alcance autorizado.

Consulta la [guía de escenarios](GUIA_DE_ESCENARIOS.md) para el orden acordado y los recorridos disponibles.

## Organización del contenido

Usa `information-architect` para la navegación del simulador e `impeccable` para el texto y el orden de lectura de sus pantallas. Usa `information-architecture` para las guías y el índice de documentación. El [mapa del simulador](apps/simulador-web/README.md#cómo-orientarse) y el [índice técnico](docs/README.md) son los puntos de entrada.

Relaciona cada tarea con su destino, el dato que permite decidir y la acción siguiente. Mantén los seis nombres de escenario en `escenarios.jsx`. Al cambiar la estructura, conserva los enlaces previos, actualiza el mapa y prueba un enlace directo, el retroceso y la selección de un hecho. Distingue recorridos automatizados de pruebas de comprensión con personas.

## Verificación del simulador en Windows

Usa PowerShell desde la raíz. El simulador usa Python 3.12 y la web usa los workspaces del lockfile de npm. Sigue [el recorrido de decisiones](apps/simulador-web/README.md#decisiones-y-evaluación). Conserva la revisión y la disponibilidad de la evidencia. Una proyección no puede incorporar el futuro de la reproducción ni escribir en ella.

Para cambios de comportamiento aplica `flow-completion`. Comprueba la API con `uv run --python 3.12 python -m unittest discover -s simulacion_operativa/pruebas -v`. Para React ejecuta `npm run test:simulador` y `npm run build:simulador`. Revisa el recorrido renderizado con `web-design-guidelines` y, con el servicio local activo y Chrome instalado, `npm run e2e:simulador`. Verifica el foco, el reintento y la lectura en pantallas estrechas.

## Backend y entorno de desarrollo

En PowerShell desde `backend`, usa `uv sync --frozen --python 3.12` y `uv run --frozen --python 3.12 pytest -q`. Si cambia la API, aplica `fastapi`, regenera `openapi.json` con `uv run --frozen --python 3.12 python -m plataforma.exportar_openapi` y revisa los consumidores. Para probar reinicios, configura `TEST_APP_ADMIN_URL` en un PostgreSQL de pruebas que permita crear bases y ejecuta `uv run --frozen --python 3.12 pytest -q tests/test_persistencia_flujo_db.py`. La migración requiere además una plantilla del kit con pgvector.

Aplica `flow-completion` al recorrido completo, `agent-governance` al definir autoridad y efectos, y `agent-harness` al evaluar evidencia y fallos. Usa `chatgpt-models` para la elección de modelos en Codex. El backend usa credenciales de API separadas. Consulta [configuración](docs/operacion/configuracion.md) y [pruebas de GPT](docs/arquitectura/ia-y-consumo.md). No guardes claves en el repositorio. Conserva la evidencia del trabajo en [estado y pendientes](docs/estado-y-pendientes.md).
