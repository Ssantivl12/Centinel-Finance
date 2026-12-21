# Políticas listas para consumo

Revisión del 2026-10-03 contra el catálogo y los módulos de `main` (`908ef09`).

Los tres JSONL de `Vectorizable/` son la fuente documental del software. Contienen **43 fragmentos**:
16 de FIN-POL-004, 11 de COM-POL-002 y 16 de OPE-POL-007. Los PDF originales están en `Originals/`.
`politicas_combinadas.jsonl` es una copia de referencia; el cargador la excluye para no duplicar ni
mezclar contenido si queda desactualizada. Mantén los cambios en los archivos individuales.

| Módulo | Fragmentos vigentes en la versión 3 | Consumo |
|---|---:|---|
| `mora` | 16 | FIN-POL-004: agentes, verificación y paquete de decisión |
| `descuentos` | 11 | COM-POL-002: topes, control semanal por vendedor, medidas y contexto de ventas bajo costo |
| `inventario` | 8 | Objetivo, cobertura y proveedores de OPE-POL-007; el plan usa las coberturas del JSONL |
| `pricing` | 20 | COM-POL-002 y objetivo/precios/márgenes de OPE-POL-007; el simulador usa el margen documental |
| `churn` | 43 | Contexto transversal para los agentes de retención |

Las reglas documentales no habilitan acciones externas. El catálogo de acciones permitidas y la
aprobación humana siguen en sus módulos. El catálogo de pricing incluye las reglas comerciales,
pero su simulación de precio no implementa un flujo de aprobación de descuentos.

## Desde Python

Ejecuta desde `backend/`:

```python
from datetime import date
from conocimiento.catalogo import politicas_para, coberturas, margen_minimo, topes_descuento

corte = date(2026, 9, 30)
fragmentos = politicas_para('mora', corte)
cobertura = coberturas(corte)  # {'A': 10, 'B': 7, 'C': 5}
margen = margen_minimo('Hogar', corte)  # 25 (porcentaje, no fracción)
topes = topes_descuento('Mayoristas', corte)
```

Cada fragmento conserva texto, ID, versión, vigencia, sección, metadatos, página y fuente. Expone
también `modulos`, `huella`, `fuente_ruta` y `texto_embedding`. `fuente_ruta` resuelve los nombres de
PDF con sufijo `(1)` que aparecen en algunos JSONL a los archivos presentes en `Originals/`, sin
modificar la referencia recibida. La huella SHA-256 cubre el registro normalizado completo, incluidos
los metadatos; no es la huella del PDF binario. Los paquetes de agentes usan esa huella del fragmento
en el campo existente `documento_hash`.

Se elige la última versión de cada **documento completo** vigente al corte. Una regla eliminada en
una versión nueva no se recupera desde la anterior. Las versiones deben crecer con fechas de vigencia
no decrecientes y cada versión nueva debe contener todo el documento, no solo sus cambios.
Un duplicado idéntico se deduplica; uno contradictorio, una fecha inconsistente o una regla numérica
inválida produce un error. No hay sustitución silenciosa por textos incrustados en código.

Antes del **2026-01-01**, la consulta devuelve una lista vacía. Las operaciones que requieren una
regla numérica vigente fallan explícitamente. Inventario mantiene su fórmula de planificación con
demanda futura, usando los días ABC documentados; no confunde esa fórmula con la cobertura histórica
de los últimos 30 días. Pricing aplica el mayor mínimo entre el documento y `ref_margen_minimo_linea`,
e informa diferencias en `advertencias`.

## Desde la API

```text
GET /politicas?modulo=inventario&corte=2026-09-30
```

`modulo` y `corte` son obligatorios. La respuesta es una lista de fragmentos; un módulo inválido
produce 422. El handler contempla 503 para un catálogo inválido/ausente, pero los agentes lo cargan también durante la importación: una configuración incorrecta puede impedir que la API arranque. Valida el catálogo antes de iniciarla. El endpoint está descrito en `/docs`.

`GET /politicas/buscar?modulo=mora&corte=2026-09-30&consulta=cupo` consulta el índice vectorial y devuelve fragmentos con similitud, perfil y huella del catálogo. Acepta `limite` de 1 a 20 (8 por defecto) y `similitud_minima` de 0 a 1. Esta ruta requiere la preparación siguiente y devuelve 503 `busqueda_vectorial_no_disponible` cuando falta modelo/índice/conexión. Funciona independientemente del modo elegido para el grafo.

## Validación y exportación

```powershell
Set-Location backend
uv run python -m herramientas.politicas validar
uv run python -m herramientas.politicas exportar --modulo pricing --corte 2026-09-30 --salida ../knowledge/Preparado/pricing.jsonl
```

La exportación escribe un JSONL con texto y metadatos listos para un generador de embeddings.
Para exportar los cinco módulos:

```powershell
foreach ($modulo in 'mora', 'descuentos', 'inventario', 'pricing', 'churn') {
    uv run python -m herramientas.politicas exportar --modulo $modulo --corte 2026-09-30 --salida "../knowledge/Preparado/$modulo.jsonl"
}
```

`Preparado/` contiene exportaciones regenerables que actualmente están versionadas en Git. No escribas exportaciones dentro de
`Vectorizable/`: contienen campos derivados y no reemplazan sus fuentes. El CLI rechaza esa ruta.

## Embeddings locales y pgvector

El modo predeterminado `POLITICAS_BUSQUEDA=catalogo` consume JSONL sin claves ni base de datos. La integración vectorial ya existe en `backend/conocimiento/embeddings.py` y `vectorial.py`: usa FastEmbed, el modelo multilingüe MiniLM fijado por revisión y vectores normalizados de 384 dimensiones. `texto_embedding` sigue siendo el texto de entrada; los vectores se guardan por separado en `backend/artifacts/politicas/embeddings.json`.

Desde `backend/`, con las conexiones locales de `.env` configuradas y PostgreSQL con pgvector disponible:

```powershell
uv run python -m herramientas.politicas preparar-vectores
uv run --env-file ../.env python -m herramientas.politicas migrar
uv run --env-file ../.env python -m herramientas.politicas indexar
uv run --env-file ../.env python -m herramientas.politicas buscar --modulo mora --corte 2026-09-30 --consulta 'cupo y cartera vencida'
```

`preparar-vectores` descarga el modelo la primera vez; después reutiliza vectores compatibles por huella. `migrar` necesita `MIGRATION_DATABASE_URL` con permisos DDL. `indexar` usa `POLITICAS_INDEX_DATABASE_URL` o `APP_DATABASE_URL`; la búsqueda usa `POLITICAS_DATABASE_URL` o `DATABASE_URL`. Las conexiones locales deben apuntar al puerto del host, no al nombre `db` de Compose.

Tras preparar el índice, `POLITICAS_BUSQUEDA=pgvector` activa la recuperación del grafo. La API solo carga el modelo descargado desde `POLITICAS_MODELO_CACHE` y no lo descarga al atender peticiones. Compose fija esa caché en `/app/artifacts/politicas/modelo`, dentro del montaje de artefactos. Perfil incompatible, índice vacío o catálogo cambiado causan error explícito; reindexa tras editar políticas.

La recuperación prioriza fragmentos relevantes pero conserva todas las reglas del escenario. El [registro de escenarios](../backend/agentes/escenarios.py) indica qué módulo consultar mediante `modulo_politicas`. Las cuatro alertas financieras (`mora_creciente`, `cartera_vencida`, `sobrecupo` y `concentracion_cartera`) usan `mora`. El modo `catalogo` permite trabajar sin el índice vectorial. La implementación dispone de pruebas de embeddings/índice y pruebas optativas `db`; su existencia no acredita una ejecución real en este checkout.

## Ejecución local y Docker

En local se encuentra `knowledge/Vectorizable` a partir de la ubicación del código, sin depender
del directorio de trabajo. `POLITICAS_DIR` permite indicar otro directorio con el catálogo completo.
Docker Compose monta `./knowledge` en `/knowledge` en modo lectura y configura la ruta del servicio
API. Para ejecutar la imagen fuera de Compose, monta también ese directorio y configura
`POLITICAS_DIR=/knowledge/Vectorizable`.

Después de editar políticas, valida y reinicia la API: los agentes conservan su catálogo desde el
arranque para mantener estable el contexto. No edites el catálogo mientras hay análisis en curso.
