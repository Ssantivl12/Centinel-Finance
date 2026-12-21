import React, { useRef, useState } from "react";
import { TITULOS } from "./escenarios.jsx";
import { guardarTraza } from "./agentes.jsx";
import { dia, hora } from "./reproduccion.js";

const porcentaje = new Intl.NumberFormat("es-CO", { style: "percent", maximumFractionDigits: 1 });
const razon = n => n == null ? "Sin muestra" : porcentaje.format(n);
const momento = t => t ? dia(t) + " · " + hora(t) : "—";

function Indicadores({ titulo, datos, texto }) {
  const { vp, fp, fn, precision, sensibilidad } = datos;
  return <article className="panel">
    <h3>{titulo}</h3>
    <p>{texto}</p>
    <div className="lab-ratios">
      <div><strong>{razon(precision)}</strong>Precisión</div>
      <div><strong>{razon(sensibilidad)}</strong>Sensibilidad</div>
    </div>
    <dl>
      <div><dt>Coincidencias</dt><dd>{vp}</dd></div>
      <div><dt>Alertas sin coincidencia</dt><dd>{fp}</dd></div>
      <div><dt>Incidentes omitidos</dt><dd>{fn}</dd></div>
    </dl>
    <p>{vp} coincidencias entre {vp + fp} alertas y {vp + fn} incidentes sembrados.</p>
  </article>;
}

function clasificar(aplicado, fecha) {
  if (!aplicado) return fecha ? "Alerta sin incidente" : "Sin alerta ni incidente";
  if (!fecha) return "Omisión";
  return Date.parse(fecha) < Date.parse(aplicado) ? "Alerta previa y omisión" : "Coincidencia";
}

function Auditoria({ informe, filtro, navegar }) {
  const [indice, cambiar] = useState(0);
  const semana = informe.corridas[indice];
  const filas = semana.resultados.filter(r => !filtro || r.flujo === filtro);
  const enlace = r => "/?" + new URLSearchParams({
    vista: "comparar", ejemplo: "semana", flujo: r.flujo, id: r.origen, corte: r.alerta,
    semilla: semana.semilla, inicio: semana.inicio, perfil: semana.perfil,
    intensidad: semana.intensidad, incidentes: Number(semana.incidentes),
  });
  return <details className="lab-auditoria">
    <summary>Inspeccionar coincidencias, falsas alertas y omisiones por semana</summary>
    <p>Para cada método se cuenta el primer aviso de cada entidad, escenario y semana. Si ocurre antes de la perturbación, suma una alerta sin coincidencia y una omisión. Un aviso posterior puede coincidir con un incidente que ya comenzó. Eso puede mejorar la sensibilidad al costo de esperar.</p>
    <label>Semilla y perfil <select value={indice} onChange={e => cambiar(+e.target.value)}>
      {informe.corridas.map((c, i) => <option key={c.semilla} value={i}>{c.semilla} · {c.perfil === "campana" ? "Campaña" : "Habitual"} · {c.incidentes ? c.intensidad + "×" : "Control"}</option>)}
    </select></label>
    <p>Semana del {semana.inicio} · Hora de Colombia</p>
    {filas.map(r => <div key={r.flujo + r.entidad}>
      <strong>{TITULOS[r.flujo]} · {r.entidad}
        {r.origen && <a href={enlace(r)} onClick={navegar}>Abrir señal en planta →</a>}
      </strong>
      <span>Incidente · {momento(r.aplicado)}</span>
      <span>Señal · {momento(r.alerta)}<br />{clasificar(r.aplicado, r.alerta)}</span>
      <span>Prioridad · {momento(r.prioridad)}<br />{clasificar(r.aplicado, r.prioridad)}</span>
    </div>)}
    {!filas.length && <p>Sin incidentes ni señales para este filtro.</p>}
    <button className="boton secundario" onClick={() => guardarTraza({ id: "validacion", ...informe })}>Descargar evaluación</button>
  </details>;
}

export function Medicion({ informe, navegar }) {
  const selector = useRef(null);
  const [filtro, filtrar] = useState("");
  const seleccion = informe.flujos.find(f => f.flujo === filtro) || informe;
  const { diagnosticos: { fijo, adaptativo }, deteccion: reglas, incidentes, prioridades, revisiones, diferidas, mediana_horas: demora } = seleccion;
  const controles = informe.corridas.filter(c => !c.incidentes).length;
  const reserva = informe.muestra === "reserva";
  return <section className="lab-medicion">
    <div className="lab-titulo">
      <div><h2>¿Cuándo conviene priorizar una señal?</h2>
        <p>{informe.corridas.length} semanas sintéticas, {controles} de control. {reserva ? "Semillas distintas de las usadas para elegir los plazos." : "Muestra usada para elegir los plazos de seguimiento."}</p></div>
      <label>Ver resultados de<select ref={selector} value={filtro} onChange={e => filtrar(e.target.value)}>
        <option value="">Todos los escenarios</option>
        {Object.entries(TITULOS).map(([id, titulo]) => <option key={id} value={id}>{titulo}</option>)}
      </select></label>
    </div>
    <div className="lab-pruebas" aria-live="polite">
      <Indicadores titulo="Todas las señales" datos={incidentes} texto="Primer aviso de cada entidad y escenario en la semana." />
      <Indicadores titulo="Cola priorizada" datos={prioridades} texto="Primer aviso que cumple la regla de seguimiento." />
      <article className="panel">
        <h3>Investigaciones automáticas</h3>
        <p>Se revisa cada hecho investigable, incluidos los seguimientos de una misma entidad.</p>
        <div className="lab-ratios"><div><strong>{revisiones.total}</strong>Revisiones</div>
          <div><strong>{revisiones.consultas}</strong>Consultas</div></div>
        <dl>
          <div><dt>Fallos de trazabilidad o alcance</dt><dd>{revisiones.incumplimientos}</dd></div>
          <div><dt>Importes contrastados con SQL</dt><dd>{revisiones.importes}</dd></div>
          <div><dt>Diferencias de importe</dt><dd>{revisiones.diferencias || (revisiones.importes ? 0 : "—")}</dd></div>
        </dl>
        <p>Se comprueban fuentes, corte, consultas y efectos. Solo margen y ventas bajo costo incluyen el control de importes.</p>
      </article>
    </div>
    <div className="lab-regla"><div>
      <strong>{diferidas ? "Costo de esperar" : "Seguimiento de la señal"}</strong>
      <p>{diferidas ? "En " + diferidas + " avisos, la prioridad llegó después de la primera señal. La espera mediana fue de " + String(demora).replace(".", ",") + " h." : "Ningún aviso priorizado llegó después de la primera señal."} {informe.criterios[filtro] || "Las pausas, las facturas vencidas y los pedidos de reposición requieren seguimiento. Todas las señales siguen disponibles para investigar."}</p>
    </div></div>
    {!filtro && <div className="por-flujo">
      <h3>Comparar los seis escenarios</h3>
      <p>De la primera señal a la cola priorizada. Selecciona un escenario para ver sus casos.</p>
      <div className="fila-flujo"><span>Escenario</span><span>Precisión</span><span>Sensibilidad</span><span>Revisiones</span></div>
      {Object.keys(TITULOS).map(id => {
        const f = informe.flujos.find(f => f.flujo === id);
        return <button className="fila-flujo" key={id} onClick={() => {
          filtrar(id);
          selector.current?.focus();
          selector.current?.closest("section")?.scrollIntoView({ block: "start" });
        }}>
          <strong>{TITULOS[id]}</strong>
          <span>{razon(f.incidentes.precision)} → {razon(f.prioridades.precision)}</span>
          <span>{razon(f.incidentes.sensibilidad)} → {razon(f.prioridades.sensibilidad)}</span>
          <span>{f.revisiones.total}</span>
        </button>;
      })}
    </div>}
    <Auditoria informe={informe} filtro={filtro} navegar={navegar} />
    <details><summary>Diagnósticos con respuesta conocida · {adaptativo.total} comprobaciones</summary>
      <p>El conjunto original conserva {informe.secuencias} secuencias, {informe.negativas} de control. En este filtro se detectaron {reglas.vp} de {reglas.vp + reglas.fn} señales previstas. Para revisar la respuesta y sus fuentes hay {seleccion.adaptativo.total} comprobaciones originales y {adaptativo.total - seleccion.adaptativo.total} nuevas. Son pruebas de reglas conocidas.</p>
      {[["Revisión fija", fijo], ["Adaptativa", adaptativo]].map(([nombre, m]) =>
        <div key={nombre} className="lab-aciertos">
          <strong>{nombre} <span>{m.aciertos} de {m.total}</span></strong>
          <div aria-hidden="true"><i style={{ width: (m.total ? m.aciertos / m.total : 0) * 100 + "%" }} /></div>
          <small>{m.consultas} consultas · p95 local {m.p95_ms ?? "—"} ms · {m.llamadas_modelo} llamadas a modelos · {m.fuera_de_alcance} fuera de alcance · {m.efectos} efectos</small>
        </div>)}
      <p>La revisión fija usa la señal inicial. La adaptativa puede consultar hasta dos fuentes. El p95 cubre el 95 % de las investigaciones medidas.</p>
    </details>
    <details><summary>Cómo interpretar esta evaluación</summary>
      <p>La precisión mide cuántas alertas coinciden con una perturbación ya iniciada. La sensibilidad mide cuántas perturbaciones se reconocen. La entidad es el cliente, el vendedor, el producto o el producto por bodega. Un vencimiento ordinario puede ser real y quedar fuera de esta referencia.</p>
      <p>Se usan reglas fijas, sin entrenamiento. El generador revela las perturbaciones solo al evaluador. El resultado agregado da más peso a los flujos con más actividad. Coincidir en el tiempo no prueba causalidad. Algunos flujos están estrechamente ligados al generador y pueden llegar al 100 % incluso con nuevas semillas.</p>
      <ul>{informe.limites.map(l => <li key={l}>{l}</li>)}</ul>
    </details>
  </section>;
}
