import React, { useEffect, useRef, useState } from "react";
import { ArrowUpRight, CircleAlert, CircleCheck, ShieldCheck, X } from "lucide-react";
import { consultarAgente } from "./agentes.jsx";
import { catalogar, dia, diaCorto, hora } from "./reproduccion.js";
import "./seguimiento.css";

const GRUPOS = [
  ["pendiente", "Pendientes", "Sin incidencias pendientes a esta hora."],
  ["resuelta", "Resueltas", "Todavía no hay resoluciones en esta corrida."],
  ["otros", "Otros cierres", "Aquí verás los impactos registrados y los casos que terminaron sin solución."],
];
const ESTADOS = {
  pendiente: "Pendiente",
  resuelta: "Resuelta",
  impacto: "Impacto registrado",
  sin_resolver: "Cerró sin solución",
};

export function SelectorCentinel({ activo, cambiar }) {
  return <fieldset className="modo-operacion">
    <legend className="solo-lectores">Modo de simulación</legend>
    <label>
      <input type="radio" name="modo-operacion" checked={!activo} onChange={() => cambiar(false)} />
      <span>Operación normal</span>
    </label>
    <label>
      <input type="radio" name="modo-operacion" checked={activo} onChange={() => cambiar(true)} />
      <span><ShieldCheck size={15} aria-hidden="true" /> Con Centinel</span>
    </label>
  </fieldset>;
}

export function PanelSeguimiento({ navegar, grupos, activo, abrir, inicio, avisos, panelIncidencias }) {
  const [grupo, elegirGrupo] = useState("pendiente");
  const [expandido, expandir] = useState(false);
  const casos = grupos[grupo];
  const visibles = expandido ? casos : casos.slice(0, 5);
  const vacio = GRUPOS.find(([clave]) => clave === grupo)[2];
  const Icono = grupo === "resuelta" ? CircleCheck : CircleAlert;
  return <section ref={panelIncidencias} className="seguimiento" aria-labelledby="titulo-incidencias">
    <header><Icono size={17} aria-hidden="true" /><h3 id="titulo-incidencias">Incidencias al corte</h3></header>
    <p className="seguimiento-modo">
      {activo ? "Abre una incidencia para ver qué encontró Centinel y a quién le toca decidir."
        : "Activa «Con Centinel» para investigar una alerta y ver qué hacer después."}
    </p>
    <details className="seguimiento-comparacion">
      <summary>¿Qué cambia con Centinel?</summary>
      <dl>
        <div><dt>Operación normal</dt><dd>El equipo revisa la bitácora y decide cómo actuar.</dd></div>
        <div><dt>Con Centinel</dt><dd>El sistema reúne los hechos de los casos compatibles y propone el siguiente paso.</dd></div>
      </dl>
      <p>En «Comparar en planta» ves qué pasaría con tu decisión. La operación original se conserva.</p>
      <a href="/?vista=decisiones" onClick={navegar}>Probar el caso guiado →</a>
    </details>
    <fieldset className="seguimiento-filtros">
      <legend className="solo-lectores">Estado de incidencia</legend>
      {GRUPOS.map(([clave, titulo]) => <label key={clave}>
        <input type="radio" name="grupo-incidencias" checked={grupo === clave}
          onChange={() => { elegirGrupo(clave); expandir(false); }} />
        <span><b>{grupos[clave].length}</b>{titulo}</span>
      </label>)}
    </fieldset>
    {visibles.length ? <ol id="incidencias-al-corte" className="incidencias-lista">
      {visibles.map((caso) => {
        const { tiempo, hecho, nota } = caso.ultimo;
        return <li key={caso.id}>
          <button type="button" className={`incidencia incidencia-caso${avisos.incidencias.has(hecho.id_evento) ? " incidencia-nueva" : ""}`}
            onClick={() => abrir(caso)}>
            <time dateTime={hecho.disponible_en}>{diaCorto(tiempo)}<br />{hora(tiempo)}</time>
            <span><strong>{caso.titulo}</strong>
              <small>{caso.entidad} · {nota}</small>
              {grupo === "pendiente" && caso.hitos[0].tiempo < inicio &&
                <small className="seguimiento-arrastre">Pendiente desde antes de esta corrida</small>}
              {grupo === "otros" && <small>{ESTADOS[caso.estado]}</small>}
            </span>
          </button>
        </li>;
      })}
    </ol> : <p className="incidencias-vacias">{vacio}</p>}
    {casos.length > 5 && <button type="button" className="bitacora-expandir seguimiento-expandir"
      aria-controls="incidencias-al-corte" aria-expanded={expandido} onClick={() => expandir(!expandido)}>
      {expandido ? "Ver solo 5 casos" : `Ver los ${casos.length} casos`}
    </button>}
  </section>;
}

function Asistencia({ caso, corte, opciones, revision }) {
  const [lectura, fijarLectura] = useState({ cargando: true });
  const [intento, fijarIntento] = useState(0);

  useEffect(() => {
    const control = new AbortController();
    fijarLectura({ cargando: true });
    consultarAgente("incidencia", {
      ...opciones, revision, incidencia: caso.id, corte: new Date(corte).toISOString(),
    }, control.signal).then((resultado) => {
      if (!control.signal.aborted) fijarLectura(resultado);
    }).catch((error) => {
      if (!control.signal.aborted) fijarLectura({ error });
    });
    return () => control.abort();
  }, [caso.id, corte, opciones, revision, intento]);

  const diagnostico = lectura.investigacion;
  return <section className="seguimiento-asistencia" aria-label="Asistencia de Centinel">
    <h3><ShieldCheck size={17} aria-hidden="true" /> Asistencia de Centinel</h3>
    {lectura.cargando ? <p role="status">Consultando la evidencia del caso…</p> : lectura.error ? <>
      <p role="alert">{lectura.error.message}</p>
      {lectura.error.codigo !== 409 && lectura.error.codigo !== 503 &&
        <button type="button" className="boton secundario" onClick={() => fijarIntento(intento + 1)}>Reintentar consulta</button>}
    </> : diagnostico ? <div role="status">
      <p className="seguimiento-fecha">Diagnóstico del {dia(diagnostico.caso.corte)}, {hora(diagnostico.caso.corte)}</p>
      <p><strong>{diagnostico.resumen}</strong></p>
      {(caso.estado === "pendiente" || caso.clase === "perdida") && <p>{diagnostico.siguiente_paso}</p>}
      {caso.estado === "resuelta" && <p>La resolución registrada se muestra en el historial del caso.</p>}
    </div> : <p>Centinel aún no tiene un diagnóstico para este tipo de incidencia. Puedes seguirla en el historial.</p>}
  </section>;
}

export function DetalleIncidencia({ seleccion, activo, opciones, revision, inicio, cerrar, abrirHecho }) {
  const dialogo = useRef(null);
  useEffect(() => {
    const elemento = dialogo.current;
    if (seleccion && !elemento.open) elemento.showModal();
    if (!seleccion && elemento.open) elemento.close();
  }, [seleccion]);
  const caso = seleccion?.caso;
  return <dialog className="configuracion detalle-incidencia" ref={dialogo}
    aria-labelledby="titulo-detalle-incidencia" onCancel={cerrar}>
    {caso && <>
      <header>
        <div><p className="seguimiento-estado" data-estado={caso.estado}>{ESTADOS[caso.estado]} · {caso.entidad}</p>
          <h2 id="titulo-detalle-incidencia">{caso.titulo}</h2></div>
        <button type="button" className="boton-icono" autoFocus aria-label="Cerrar incidencia"
          onClick={cerrar}><X size={19} aria-hidden="true" /></button>
      </header>
      <div className="detalle-incidencia-contenido">
        {caso.estado !== "pendiente" && <section className="seguimiento-desenlace" data-estado={caso.estado}>
          <h3>{caso.estado === "resuelta" ? "Cómo se resolvió" : ESTADOS[caso.estado]}</h3>
          <p>{caso.ultimo.nota}.</p>
          <time dateTime={caso.ultimo.hecho.disponible_en}>{dia(caso.ultimo.tiempo)} · {hora(caso.ultimo.tiempo)}</time>
        </section>}
        {activo && <Asistencia key={caso.id + seleccion.corte} caso={caso} corte={seleccion.corte}
          opciones={opciones} revision={revision} />}
        <section aria-labelledby="titulo-historial-incidencia">
          <h3 id="titulo-historial-incidencia">Historial del caso</h3>
          <ol className="seguimiento-hitos">
            {caso.hitos.map(({ hecho, nota, tiempo }) => {
              const ficha = catalogar(hecho);
              return <li key={hecho.id_evento + nota}>
                <time dateTime={hecho.disponible_en}>{dia(tiempo)} · {hora(tiempo)}</time>
                <span>{nota}.</span>
                {ficha?.frente && tiempo >= inicio && <button className="seguimiento-evidencia" type="button"
                  aria-label={`Ver evidencia de ${nota.toLowerCase()}`}
                  onClick={() => abrirHecho({ ...hecho, ...ficha, tiempo })}>Ver evidencia <ArrowUpRight size={14} aria-hidden="true" /></button>}
              </li>;
            })}
          </ol>
        </section>
      </div>
    </>}
  </dialog>;
}
