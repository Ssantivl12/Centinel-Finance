# Material original del Hackatón By Paseo

> Transcripción de la presentación entregada con el reto. Se conserva como fuente original: sus requisitos, ejemplos, arquitectura sugerida y agenda no describen necesariamente funciones implementadas. Contexto revisado el 2026-10-03. Para el producto actual, consulta [docs](../README.md) y [estado y pendientes](../estado-y-pendientes.md). Los diagramas y cifras del cuerpo pertenecen al material de origen.

---

logo: onbusiness AI School

## **HACKATÓN BY PASEO · 3 DÍAS ·**

Octubre de 2026 | logo: onbusiness

## Menú de contenido

Haga clic en una sección para ir a ella; cada lámina tiene un botón para volver aquí.

<table><tr><th>01</th><th>02</th><th>03</th><th>04</th></tr>
<tr><td><strong><u>01</u></strong><br /><strong><u>Introducción</u></strong><br />¿Qué es onbusiness? · ¿Por qué usar onbusiness? · Cómo usar onbusiness</td><td><strong><u>02</u></strong><br /><strong><u>Planificación</u></strong><br />Planificación de proyectos · Planificación de procesos · Planificación de operaciones</td><td><strong><u>03</u></strong><br /><strong><u>Desarrollo</u></strong><br />Desarrollo de proyectos · Desarrollo de procesos · Desarrollo de operaciones</td><td><strong><u>04</u></strong><br /><strong><u>Implementación</u></strong><br />Implementación de proyectos · Implementación de procesos · Implementación de operaciones</td></tr></table>

<table><tr><th>05</th><th>06</th><th>07</th></tr>
<tr><td><strong><u>05</u></strong><br /><strong><u>Metodología y agenda</u></strong><br />Roles del equipo · Construcción por capas · Agenda · Reglas y definición de terminado</td><td><strong><u>06</u></strong><br /><strong><u>Evaluación</u></strong><br />Entregables · Criterios · Pruebas del jurado</td><td><strong><u>07</u></strong><br /><strong><u>Comercialización</u></strong><br />Hoja de ruta · Modelo de negocio y PI · Fuentes</td></tr></table>


<table>
  <thead>
    <tr>
      <th>01</th>
      <th>02</th>
      <th>03</th>
      <th>04</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>El reto</td>
      <td>El caso de uso</td>
      <td>Alcance y datos</td>
      <td>Solución técnica</td>
    </tr>
    <tr>
      <td>Resumen del reto · Por qué este</td>
      <td>Problema y usuarios · Los 4</td>
      <td>Alcance del MVP · Datos del reto ·</td>
      <td>Arquitectura · Stack · Backend ·</td>
    </tr>
    <tr>
      <td>caso</td>
      <td>agentes · Recorrido del usuario</td>
      <td>Escenarios sembrados · Kit de</td>
      <td>API y capa semántica · Frontend y</td>
    </tr>
    <tr>
      <td></td>
      <td></td>
      <td>insumos</td>
      <td>UX · Pantallas · IA responsable</td>
    </tr>
  </tbody>
</table>

2 | logo: onbusiness

<u>< Menú</u>

icon: onbusiness logo

## 01 El reto

logo: onbusiness

< Menú

## **En 3 días, cada equipo construye Centinela**

Un sistema de agentes de IA que **vigila los datos del negocio**, detecta problemas antes de que cuesten dinero, explica por qué pasan y propone (o ejecuta, con aprobación humana) la acción para corregirlos.

Es el paso de los tableros que alguien tiene que mirar a una operación que se vigila sola. Todos los equipos usan el mismo dataset sintético, con problemas sembrados que el jurado usa para probar cada solución.

<table><tr><td><strong>3</strong></td><td>días presenciales en la sede de On Business</td></tr>
<tr><td><strong>4–5</strong></td><td>personas por equipo: negocio, datos, backend y frontend</td></tr>
<tr><td><strong>6</strong></td><td>escenarios por descubrir: 5 anunciados y 1 oculto</td></tr></table>

#### **Resultado esperado**

<table><tr><td>icon: icon MVP funcionando</td><td>icon: icon Demo de 5 minutos</td><td>icon: icon Pitch de negocio de 3 minutos</td></tr></table>

4 | logo: onbusiness

< Menú

icon: decorative graphic

## 02 **El caso de uso**

logo: onbusiness

## **Los 4 agentes: tres leen, solo uno actúa y únicamente tras aprobación**

icon: < Menú

flow_chart: Process flow from Vigía to Ejecutor

```mermaid
flowchart LR
    A["Vigía Revisa los KPIs y detecta anomalías o tendencias contra reglas y estadística “El margen de la línea Hogar cayó 6 puntos en 3 semanas”"] --> B["Analista Investiga la causa raíz cruzando datos y consultando las políticas “La causa: el proveedor X subió el costo de 4 SKU”"]
    B --> C["Estratega Propone 1–3 acciones con impacto en pesos y nivel de confianza “Ajustar precio 3% en 4 SKU recupera $42 M/mes”"]
    C -- "Aprobación humana" --> D{" "}
    D --> E["Ejecutor Ejecuta la acción aprobada con herramientas permitidas y deja registro Correo en borrador, tarea, orden en borrador"]
```

icon: Orquestador
**Orquestador:** coordina a los agentes, guarda el estado de cada alerta y detiene el flujo antes de toda acción con efecto externo.

6 | logo: onbusiness

## **El recorrido del usuario: del aviso a la decisión en minutos**

<u>**Menú**</u>

flow_chart

```mermaid
flowchart LR
    1((1)) --- 2((2))
    2 --- 3((3))
    3 --- 4((4))
    4 --- 5((5))
```

<table><tr><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th></tr>
<tr><td><strong>Abre la bandeja</strong></td><td><strong>Abre una alerta</strong></td><td><strong>Pregunta</strong></td><td><strong>Decide</strong></td><td><strong>Queda registrado</strong></td></tr>
<tr><td>Ve sus decisiones ordenadas por pesos en riesgo.</td><td>Qué pasó, por qué (con evidencia), qué se propone y cuánto vale.</td><td>Profundiza en lenguaje natural: “¿qué otros clientes compran esos SKU?”</td><td>Aprueba, edita o rechaza. Si rechaza, explica por qué y Centinela aprende.</td><td>El Ejecutor actúa y todo queda en la bitácora de auditoría.</td></tr></table>

**Principio:** el usuario no busca el problema; el problema llega a él, explicado y con una propuesta lista para aprobar.

7 | logo: onbusiness

<u>Menú</u>

icon: yellow pixelated graphic

## 03 **Alcance y datos**

### Qué debe funcionar y con qué datos se prueba

logo: onbusiness

## **<u>Alcance del MVP:</u>**

logo: <u>Menú</u>

### **Base**

Obligatorio

* Vigía detecta al menos 3 de los 5 escenarios
* Analista explica la causa con evidencia
* Bandeja con aprobar / rechazar
* Chat para preguntar sobre los datos
* Bitácora de cada decisión

**Fuera de alcance:** conexión a sistemas reales de clientes, autenticación empresarial completa y despliegue productivo (van en el pitch como hoja de ruta).

logo: onbusiness

## **Datos del reto: 12 meses de una distribuidora ficticia**

<u>**< Menú**</u>

**269.595**
filas en 15 tablas

**12**
meses: oct 2025 – sep 2026

**≈ $23.500 M**
en ventas netas (COP)

**CSV + SQL**
PostgreSQL listo para usar
<table><tr><th>Tabla</th><th>Contenido</th><th>Filas</th></tr>
<tr><td><strong>clientes</strong></td><td>Segmento, ciudad, cupo, plazo</td><td>500</td></tr>
<tr><td><strong>vendedores</strong></td><td>Fuerza de ventas por región</td><td>25</td></tr>
<tr><td><strong>productos</strong></td><td>SKU, línea, proveedor, clase ABC</td><td>200</td></tr>
<tr><td><strong>proveedores</strong></td><td>Lead time y país</td><td>40</td></tr>
<tr><td><strong>lista_precios · costos_proveedor</strong></td><td>Precios y costos con vigencias</td><td>2.804</td></tr>
<tr><td><strong>ordenes_compra</strong></td><td>OC a proveedores, retrasos</td><td>3.802</td></tr>
<tr><td><strong>pedidos</strong></td><td>Encabezado, canal y estado</td><td>20.013</td></tr>
<tr><td><strong>pedidos_detalle</strong></td><td>Cantidad, precio, descuento, costo</td><td>60.103</td></tr>
<tr><td><strong>facturas · pagos</strong></td><td>Cartera: vencimientos y pagos</td><td>36.095</td></tr>
<tr><td><strong>inventario_diario</strong></td><td>Existencias por SKU, bodega y día</td><td>146.000</td></tr>
<tr><td><strong>politicas/ (PDF)</strong></td><td>Crédito, descuentos, inventario (RAG)</td><td>3</td></tr></table>

10 | logo: onbusiness

## **Kit de insumos: todo lo necesario para empezar en 5 minutos**

<u>**<** Menú**</u>**

<table><tr><th colspan="2"><strong>Centinela_Kit_Equipos.zip</strong></th></tr>
<tr><td>icon: folder <strong>datos/csv/</strong></td><td>15 tablas en CSV (UTF-8)</td></tr>
<tr><td>icon: document <strong>datos/sql/01_esquema.sql</strong></td><td>Tablas en PostgreSQL</td></tr>
<tr><td>icon: document <strong>datos/sql/02_carga.sql</strong></td><td>Carga de los CSV</td></tr>
<tr><td>icon: document <strong>datos/sql/03_capa_semantica.sql</strong></td><td>7 vistas de métricas</td></tr>
<tr><td>icon: document <strong>datos/metricas.yml</strong></td><td>Definición única de KPIs</td></tr>
<tr><td>icon: folder <strong>politicas/</strong></td><td>3 políticas en PDF</td></tr>
<tr><td>icon: document <strong>diccionario_de_datos.xlsx</strong></td><td>Campos, tipos y ejemplos</td></tr>
<tr><td>icon: folder <strong>evaluaciones/</strong></td><td>Plantilla de casos de prueba</td></tr>
<tr><td>icon: folder <strong>generador/</strong></td><td>Datasets alternativos</td></tr>
<tr><td>icon: document <strong>README.md</strong></td><td>Guía de inicio</td></tr></table>

### **Puesta en marcha**

```text
createdb centinela
cd datos
psql -d centinela -f sql/01_esquema.sql
psql -d centinela -f sql/02_carga.sql
psql -d centinela -f sql/03_capa_semantica.sql
```

logo: onbusiness

<u>< Menú</u>

icon: decorative graphic

## 04 **Solución técnica**

### Arquitectura, stack, backend, frontend e IA responsable

logo: onbusiness

## **<u>Menú</u>**

## **Arquitectura de referencia**

flow_chart: Arquitectura de referencia

```mermaid
flowchart TD
    A["Frontend · Next.js Bandeja de decisiones · Detalle · Chat · Bitácora · Configuración"]
    B["API · FastAPI REST + streaming (SSE) · reloj simulado · roles y permisos"]
    C["Orquestador de agentes · LangGraph"]
    D["Vigía"]
    E["Analista"]
    F["Estratega"]
    G{"Aprobación"}
    H["Ejecutor"]
    I["Herramientas · servidores MCP SQL de solo lectura sobre vistas de métricas · búsqueda en políticas (RAG) · acciones en borrador o sandbox"]
    J["Datos PostgreSQL (dataset + capa semántica) · pgvector (políticas) · bitácora inmutable"]
    A --> B
    B --> C
    C --> I
    I --> J
    subgraph Orquestador ["Orquestador de agentes · LangGraph"]
        D
        E
        F
        G
        H
    end
```

**Los agentes leen con herramientas controladas; solo el Ejecutor actúa, y tras aprobación humana.**

#### **Modelos de lenguaje**
Claude u otro, vía API. Uno grande para razonar, uno rápido para clasificar.

#### **Observabilidad**
Langfuse (trazas) · promptfoo (pruebas)

13 | logo: onbusiness

## **Stack recomendado (los equipos pueden cambiar piezas si lo justifican)**

<u>Menú</u>

<table><tr><th><strong>Capa</strong></th><th><strong>Recomendado</strong></th><th><strong>Alternativas válidas</strong></th></tr>
<tr><td><strong>Modelos de lenguaje</strong></td><td>Claude: un modelo grande para razonar, uno rápido para clasificar</td><td>GPT, Gemini; modelos abiertos vía Ollama</td></tr>
<tr><td><strong>Orquestación de agentes</strong></td><td>LangGraph (estado y pausa para aprobación humana)</td><td>Claude Agent SDK, OpenAI Agents SDK, ADK, CrewAI</td></tr>
<tr><td><strong>Herramientas</strong></td><td>Servidores MCP: SQL de solo lectura, políticas, acciones</td><td>Function calling nativo del modelo</td></tr>
<tr><td><strong>Datos</strong></td><td>PostgreSQL + pgvector</td><td>DuckDB para análisis local</td></tr>
<tr><td><strong>Detección de anomalías</strong></td><td>Reglas de negocio + estadística (z-score, tendencia)</td><td>scikit-learn (Isolation Forest), Prophet</td></tr>
<tr><td><strong>Backend</strong></td><td>Python + FastAPI + Pydantic</td><td>Node.js + Hono / NestJS</td></tr>
<tr><td><strong>Frontend</strong></td><td>Next.js + React + Tailwind + shadcn/ui + Recharts</td><td>Streamlit solo para prototipo (baja la nota de UX)</td></tr>
<tr><td><strong>Observabilidad y evaluaciones</strong></td><td>Langfuse + promptfoo</td><td>LangSmith, Arize Phoenix, Ragas</td></tr>
<tr><td><strong>Despliegue</strong></td><td>Docker Compose; demo en Cloud Run, Render o Vercel</td><td>Local con túnel seguro</td></tr></table>

**Regla de oro:** los números los calcula SQL o Python; el modelo razona, explica y redacta, nunca inventa cifras.

14 | logo: onbusiness

## **Backend: cifras correctas, acciones controladas y costo predecible**

<u>**< Menú**</u>

icon: database
icon: clock
icon: refresh
icon: shield

<table>
  <thead>
    <tr>
      <th>Capa semántica</th>
      <th>Reloj simulado</th>
      <th>Ciclo de vida</th>
      <th>Aprobación humana</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>KPIs definidos una vez como</td>
      <td>Endpoint para avanzar día a día: el</td>
      <td>Nueva → en análisis → propuesta</td>
      <td>El flujo se detiene antes de</td>
    </tr>
    <tr>
      <td>vistas SQL; los agentes no</td>
      <td>jurado adelanta la operación y ve</td>
      <td>→ aprobada o rechazada →</td>
      <td>cualquier acción externa; sin</td>
    </tr>
    <tr>
      <td>consultan tablas crudas.</td>
      <td>aparecer las alertas.</td>
      <td>ejecutada, con estado persistido.</td>
      <td>aprobación no hay acción.</td>
    </tr>
  </tbody>
</table>

icon: lock
icon: list
icon: dollar sign
icon: heartbeat

<table>
  <thead>
    <tr>
      <th>Acciones seguras</th>
      <th>Priorización</th>
      <th>Costo y latencia</th>
      <th>Robustez</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Lista cerrada de herramientas,</td>
      <td>Alertas ordenadas por pesos en</td>
      <td>Modelo rápido para lo simple,</td>
      <td>Reintentos, timeouts y “no tengo</td>
    </tr>
    <tr>
      <td>idempotentes, en borrador o</td>
      <td>riesgo; una misma causa no</td>
      <td>caché, tope de tokens y costo</td>
      <td>evidencia suficiente” como</td>
    </tr>
    <tr>
      <td>sandbox.</td>
      <td>genera 10 alertas.</td>
      <td>registrado por alerta.</td>
      <td>respuesta válida.</td>
    </tr>
  </tbody>
</table>

15 | logo: onbusiness

< Menú

## **API y capa semántica incluidas en el kit**

### **API mínima**

**POST** `/simulacion/avanzar?dias=1`
mueve el reloj y dispara al Vigía

**GET** `/alertas?estado=propuesta`
bandeja de decisiones

**GET** `/alertas/{id}`
causa, evidencia y acciones

**POST** `/alertas/{id}/decision`
aprobar, editar o rechazar + motivo

**POST** `/chat`
preguntas en lenguaje natural (streaming)

**GET** `/bitacora`
auditoría de decisiones y acciones

### **Vistas de métricas (PostgreSQL)**

**v_ventas**
Ventas netas con costo y margen por línea de pedido

**v_margen_semanal_linea**
Margen semanal por línea de producto

**v_cartera_cliente**
Saldo abierto, vencido y días de pago por cliente

**v_dias_pago_mensual**
Tendencia de días de pago por mes de factura

**v_cobertura_inventario**
Cobertura en días y unidades pendientes por SKU y bodega

**v_descuentos_fuera_politica**
Líneas sobre el tope y descuento en exceso

**v_actividad_cliente**
Días sin comprar frente al intervalo habitual

fecha_corte() devuelve el último día del dataset; con el reloj simulado se reemplaza por el día simulado.

16 | logo: onbusiness

< Menú

## **Frontend y UX: una bandeja de decisiones, no un tablero**

**Alta** Margen · línea Hogar

Confianza alta · hoy 7:00 a. m.

### **El margen de la línea Hogar cayó 6 puntos en 3 semanas**

**$42 M/mes recuperables**

#### **POR QUÉ**

El proveedor X subió el costo de 4 SKU y el precio de venta no se ajustó.

#### **PROPUESTA**

Ajustar el precio 3% en esos 4 SKU y renegociar con el proveedor X.

#### Margen semanal (ilustrativo) — series: Margen semanal; unidades: puntos; rango: 18–30
<table><tr><th>Semana</th><th>Margen semanal</th></tr>
<tr><th>1</th><td>27.3</td></tr>
<tr><th>2</th><td>27.1</td></tr>
<tr><th>3</th><td>27.5</td></tr>
<tr><th>4</th><td>27.3</td></tr>
<tr><th>5</th><td>26.9</td></tr>
<tr><th>6</th><td>27.3</td></tr>
<tr><th>7</th><td>27.4</td></tr>
<tr><th>8</th><td>27.6</td></tr>
<tr><th>9</th><td>26.3</td></tr>
<tr><th>10</th><td>24.0</td></tr>
<tr><th>11</th><td>22.8</td></tr>
<tr><th>12</th><td>21.3</td></tr>
<tr><th>13</th><td>22.1</td></tr>
<tr><th>14</th><td>21.1</td></tr></table>

**Aprobar** **Editar** **Rechazar**

Ver cómo llegué aquí ›

<hr/>

icon: checkmark **Valor en 30 segundos**
Al entrar, el dinero en riesgo hoy y las 3 decisiones clave.

icon: checkmark **Explicación en 3 niveles**
Una frase → evidencia → “cómo llegué aquí” con las consultas.

icon: checkmark **El humano decide**
Aprobar, editar o rechazar a un clic; rechazar pide motivo.

icon: checkmark **Confianza visible**
Supuestos y nivel de confianza; si duda, lo dice.

icon: checkmark **Agentes a la vista**
Se ve el paso en curso mientras analizan.

icon: checkmark **Lenguaje de negocio**
Pesos colombianos, fechas claras, cero jerga.

icon: checkmark **Accesible y responsive**
Severidad no solo por color; teclado; celular.

17 | logo: onbusiness

## Pantallas del MVP

<u>Menú</u>

<table><tr><th><strong>Pantalla</strong></th><th><strong>Para quién</strong></th><th><strong>Qué muestra</strong></th></tr>
<tr><td><strong>Bandeja de decisiones</strong></td><td>Gerente, líderes de proceso</td><td>Alertas ordenadas por pesos en riesgo, con urgencia, confianza y acciones</td></tr>
<tr><td><strong>Detalle de alerta</strong></td><td>Líderes de proceso</td><td>Qué pasó, causa con evidencia, acciones propuestas con impacto y aprobación</td></tr>
<tr><td><strong>Chat anclado</strong></td><td>Todos</td><td>Preguntas sobre la alerta o los datos; respuestas con cifra, gráfico y fuente</td></tr>
<tr><td><strong>Bitácora</strong></td><td>Auditoría, gerencia</td><td>Quién aprobó qué, cuándo, qué ejecutó el agente y con qué resultado</td></tr>
<tr><td><strong>Configuración</strong></td><td>Analista</td><td>KPIs vigilados, umbrales, responsables y nivel de autonomía por tipo de acción</td></tr></table>

<table><tr><td>icon: icon **Bandeja**</td><td>icon: icon **Detalle**</td><td>icon: icon **Chat**</td><td>icon: icon **Bitácora**</td><td>icon: icon **Configuración**</td></tr></table>

18 | logo: onbusiness

## IA responsable: un agente que actúa solo se compra si se puede controlar

<u>Menú</u>

<table><tr><th>Riesgo</th><th>Control mínimo exigido</th></tr>
<tr><td><strong>Cifras inventadas</strong></td><td>Todo número viene de una consulta registrada; la respuesta enlaza la consulta que lo produjo</td></tr>
<tr><td><strong>Acción no deseada</strong></td><td>Aprobación humana antes de toda acción externa; lista cerrada de herramientas; modo borrador</td></tr>
<tr><td><strong>Inyección de instrucciones</strong></td><td>Datos y documentos son datos, nunca órdenes; el jurado prueba un texto malicioso en una política</td></tr>
<tr><td><strong>Acceso indebido a datos</strong></td><td>Usuario de base de datos de solo lectura; roles por área</td></tr>
<tr><td><strong>Datos personales</strong></td><td>Enmascarar datos sensibles antes de enviarlos al modelo; Ley 1581 de protección de datos</td></tr>
<tr><td><strong>Falta de trazabilidad</strong></td><td>Bitácora inmutable: alerta, evidencia, propuesta, decisión, acción y resultado</td></tr>
<tr><td><strong>Degradación del agente</strong></td><td>Set de evaluación con los escenarios sembrados, ejecutado en cada cambio importante</td></tr></table>

<table><tr><th><strong>Informa</strong></th><th><strong>Propone</strong></th><th><strong>Ejecuta</strong></th></tr></table>

Niveles de autonomía por tipo de acción. En el hackatón todo queda en “Propone”; la autonomía plena se gana en producción con historial de aciertos.

19 | logo: onbusiness

<u>< Volver al menú</u>

logo: onbusiness

## AI School

## **Éxitos...**

### **Empieza ya a demostrar tus capacidades!!**

logo: onbusiness
