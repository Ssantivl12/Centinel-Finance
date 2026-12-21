import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, ClipboardCheck, Crosshair, ListFilter } from "lucide-react";
import { rutaAgentes, rutaDecision } from "./escenarios.jsx";
import { dia, focoDe, hora, pesos } from "./reproduccion.js";
import "./agentes.css";

const ESTADOS = {
  requiere_decision: "Pendiente de decisión",
  requiere_revision: "Pendiente de revisión",
  causa_abierta: "Causa por confirmar",
  respaldo: "Revisión básica disponible",
};
const RESULTADOS_CONSULTA = {
  encontrada: "Hechos encontrados", sin_registros: "Sin registros relacionados",
  sin_novedades: "Sin hechos nuevos",
  no_verificable: "Fuente sin verificar", descartada: "Consulta descartada",
};
const NUMERO = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 1 });

export async function consultarAgente(recurso, params, signal) {
  const ruta = recurso === "simulacion" ? "/api/simulacion" : `/api/agentes/${recurso}`;
  const respuesta = await fetch(`${ruta}?${new URLSearchParams(params)}`, { signal }).catch((fallo) => {
    if (signal.aborted) throw fallo;
    throw new Error("El servicio de investigaciones no respondió.");
  });
  const datos = await respuesta.json().catch(() => null);
  if (!respuesta.ok || !datos) {
    const error = new Error(datos?.error || "El servicio de investigaciones no respondió.");
    error.codigo = respuesta.status;
    throw error;
  }
  return datos;
}

export function guardarTraza(resultado) {
  const archivo = new Blob([JSON.stringify(resultado, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(archivo);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = `investigacion-${resultado.id.slice(0, 12)}.json`;
  enlace.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function MensajeError({ error, reintentar, recargar }) {
  return <div className="agente-error">
    <p role="alert">{error.message}</p>
    {error.codigo !== 503 && <button className="boton secundario" type="button"
      onClick={error.codigo === 409 ? recargar : reintentar}>
      {error.codigo === 409 ? "Actualizar corrida" : "Reintentar"}
    </button>}
  </div>;
}

function Evidencias({ resultado, eventos, abrirDetalle }) {
  const referencias = resultado.hechos.map((hecho) => eventos.get(hecho.id)).filter((hecho) => hecho?.frente);
  if (!referencias.length && !resultado.historial_solicitudes.length) return null;
  return <div className="agente-pruebas">
    {referencias.length > 0 && <ul aria-label="Hechos del simulador">
      {referencias.map((evento) => <li key={evento.id_evento}>
        <button type="button" className="boton agente-enlace" onClick={() => abrirDetalle(evento)}>
          {evento.titulo} <span>{dia(evento.tiempo)} · {hora(evento.tiempo)}</span>
        </button>
      </li>)}
    </ul>}
    {resultado.historial_solicitudes.length > 0 && <div className="agente-historial">
      <strong>Fechas de las últimas solicitudes</strong>
      <ul>{resultado.historial_solicitudes.map((fecha) => <li key={fecha}><time dateTime={fecha}>{dia(fecha)} · {hora(fecha)}</time></li>)}</ul>
    </div>}
  </div>;
}

function Resultado({ resultado, eventos, abrirDetalle, comparar, comparacion, comparando, errorComparacion, recargar }) {
  const { metricas, traza } = resultado;
  const diferencia = useRef(null);
  useEffect(() => { if (comparacion) diferencia.current.focus(); }, [comparacion]);
  return <div className="agente-resultado" tabIndex={-1}>
    <div className="agente-respuesta">
      <div className="agente-estado"><ClipboardCheck size={17} aria-hidden="true" />
        <span>Centinel · {resultado.caso.entidad} · {ESTADOS[resultado.estado]}</span>
      </div>
      <h3>{resultado.resumen}</h3>
      {resultado.estado === "respaldo" && <p>Una consulta no se pudo verificar. La respuesta usa los hechos iniciales del caso.</p>}
      {metricas.dias_sin_pedido != null && <p>
        {NUMERO.format(metricas.dias_sin_pedido)} días de pausa. Intervalo habitual de {NUMERO.format(metricas.intervalo_habitual_dias)} días.
      </p>}
      {metricas.resultado_cop != null && <p>Resultado de la venta tras descontar el costo de las unidades: <strong>{pesos(metricas.resultado_cop)}</strong></p>}
      <p className="agente-siguiente"><strong>Qué sigue</strong> {resultado.siguiente_paso}</p>
    </div>
    <details className="agente-demostracion">
      <summary>Fuentes y pasos de Centinel ({resultado.medicion.consultas} {resultado.medicion.consultas === 1 ? "consulta" : "consultas"})</summary>
      <Evidencias resultado={resultado} eventos={eventos} abrirDetalle={abrirDetalle} />
      <ol className="agente-traza">
        {traza.map((paso, indice) => <li key={indice}>
          <span>{paso.titulo}</span>
          {paso.resultado && <small>{RESULTADOS_CONSULTA[paso.resultado]}</small>}
        </li>)}
      </ol>
      {resultado.modo === "adaptativo" && !comparacion && <button className="boton secundario" type="button"
        disabled={comparando} onClick={comparar}>{comparando ? "Comparando…" : "Comparar con revisión fija"}</button>}
      {errorComparacion && <MensajeError error={errorComparacion} recargar={recargar} reintentar={comparar} />}
      {comparacion && <div className="agente-comparacion" role="status" ref={diferencia} tabIndex={-1}>
        <p><strong>Revisión fija · {comparacion.medicion.consultas} consultas adicionales</strong> {comparacion.resumen}</p>
        <p><strong>Investigación adaptativa · {resultado.medicion.consultas} {resultado.medicion.consultas === 1 ? "consulta adicional" : "consultas adicionales"}</strong> {resultado.resumen}</p>
      </div>}
      <p className="agente-pie-traza">Solo lectura · {resultado.modo === "fijo" ? "Revisión fija" : "Investigación adaptativa"} · {resultado.medicion.llamadas_modelo} llamadas a modelos · Política {resultado.version_politica} · <button className="agente-texto-boton"
        type="button" onClick={() => guardarTraza(resultado)}>Descargar investigación</button></p>
    </details>
  </div>;
}

export const FILTROS = {
  todos: "Todos", decision: "Con decisión", revision: "Solo revisión", prioridad: "Priorizados en el período",
};

function SelectorHecho({ flujo, caso, seleccionar, filtro }) {
  const [abierto, abrir] = useState(false);
  const [grupo, filtrar] = useState(filtro);
  const boton = useRef(null);
  const grupos = {
    todos: flujo.casos,
    decision: flujo.casos.filter(c => c.proyectable),
    revision: flujo.casos.filter(c => !c.proyectable),
    prioridad: flujo.casos.filter(c => c.prioridad),
  };
  const activos = grupos[grupo];
  const entidades = new Set(activos.map(c => c.entidad)).size;
  const cerrar = () => {
    abrir(false);
    boton.current.focus();
  };
  return <>
    <div className="agente-seleccion">
      <div><h3>{caso.titulo}</h3>
        <p><span translate="no">{caso.entidad}</span> · <time dateTime={caso.corte}>{dia(caso.corte)}, {hora(caso.corte)}</time>
          {" · "}{caso.proyectable ? "Con decisión" : "Solo revisión"}</p>
      </div>
      {flujo.casos.length > 1 && <button type="button" className="boton secundario" ref={boton}
        aria-expanded={abierto} aria-controls="lista-hechos" onClick={() => { filtrar(filtro); abrir(!abierto); }}>
        <ListFilter size={16} aria-hidden="true" />{abierto ? "Cerrar lista" : "Cambiar hecho"}
      </button>}
    </div>
    <div id="lista-hechos" hidden={!abierto} onKeyDown={e => { if (e.key === "Escape") cerrar(); }}>
      <div className="agente-filtros" role="group" aria-label="Filtrar hechos">
        {Object.entries(FILTROS).map(([id, nombre]) =>
          <button type="button" key={id} aria-pressed={grupo === id} disabled={!grupos[id].length}
            onClick={() => filtrar(id)}>{nombre} ({grupos[id].length})</button>)}
      </div>
      <p className="agente-alcance" role="status">{activos.length} {activos.length === 1 ? "hecho" : "hechos"} de {entidades} {entidades === 1 ? "entidad" : "entidades"}</p>
      {abierto && <ul className="agente-lista" aria-label="Hechos disponibles">
        {activos.map(c => <li key={c.id}><button type="button" aria-current={c.id === caso.id ? "true" : undefined}
          onClick={() => { cerrar(); seleccionar(c.id, grupo); }}>
          <span><strong translate="no">{c.entidad}</strong> · {c.titulo}</span>
          <time dateTime={c.corte}>{dia(c.corte)}, {hora(c.corte)}</time>
        </button></li>)}
      </ul>}
    </div>
    {filtro === "prioridad" && caso.prioridad && <aside className="agente-prioridad">
      <strong>Seguimiento del período · {dia(caso.prioridad.fecha)}, {hora(caso.prioridad.fecha)}</strong>
      <p>{flujo.criterio} La investigación vuelve a la hora de la señal original.</p>
    </aside>}
  </>;
}

export function Investigacion({ flujo, caso, filtro, params, eventos, abrirDetalle, verMomento, recargar, ir,
  resultado, enCurso, configurar, corrida, opciones }) {
  const [comparacion, fijarComparacion] = useState(null);
  const [comparando, fijarPendiente] = useState(false);
  const [error, fijarError] = useState(null);
  const peticion = useRef(null);
  useEffect(() => () => peticion.current?.abort(), []);

  async function comparar() {
    const control = new AbortController();
    peticion.current?.abort();
    peticion.current = control;
    fijarPendiente(true);
    fijarError(null);
    try {
      const datos = await consultarAgente("investigacion", { ...params, caso: caso.id, variante: "fijo" }, control.signal);
      if (!control.signal.aborted) fijarComparacion(datos);
    } catch (fallo) {
      if (!control.signal.aborted) fijarError(fallo);
    } finally {
      if (!control.signal.aborted) fijarPendiente(false);
    }
  }

  const hecho = eventos.get(caso.hecho_id);
  const seleccionar = (id, filtro) => ir(rutaAgentes(flujo.id, { id, revision: params.revision, filtro }), false);
  const investigar = () => {
    const origen = { id: caso.id, revision: params.revision, filtro };
    ir(caso.proyectable ? rutaDecision(flujo.id, origen) : rutaAgentes(flujo.id, { ...origen, revisar: 1 }), false);
  };
  return <article className="panel agente-flujo" aria-labelledby="agente-flujo-titulo">
    <header>
      <h2 id="agente-flujo-titulo">Investigar el hecho</h2>
      <p>{flujo.alcance}</p>
    </header>
    <div className="agente-flujo-cuerpo">
      <div className="agente-corrida">
        <span>{opciones.via === "lago" ? opciones.corrida : opciones.perfil === "campana" ? "Campaña" : "Operación habitual"}</span>
        <span>{dia(corrida.inicio)} – {dia(corrida.fin - 1)}</span>
        <button className="agente-texto-boton" type="button" onClick={configurar}>Nueva corrida</button>
      </div>
      <SelectorHecho flujo={flujo} caso={caso} seleccionar={seleccionar} filtro={filtro} />
      <div className="agente-operacion">
        <dl className="agente-responsable">
          <div><dt>Responsable</dt><dd>{caso.autoridad || flujo.autoridad}</dd></div>
          <div><dt>Intervención</dt><dd>{flujo.tipo}</dd></div>
        </dl>
        <div className="agente-caso-acciones">
          {!enCurso && <button className="boton primario" type="button" onClick={investigar}>
            Investigar caso <ArrowRight size={16} aria-hidden="true" />
          </button>}
          {hecho && <button className="boton secundario" type="button" onClick={() => verMomento({
            titulo: caso.titulo, tiempo: hecho.tiempo, zona: focoDe(hecho), evento: hecho.frente ? hecho : null,
          })}><Crosshair size={16} aria-hidden="true" /> Ver en planta</button>}
        </div>
      </div>
      {resultado && <Resultado resultado={resultado} eventos={eventos} abrirDetalle={abrirDetalle} recargar={recargar}
        comparar={comparar} comparacion={comparacion} comparando={comparando} errorComparacion={error} />}
      {resultado && !caso.proyectable && <p className="agente-aviso">Este hecho solo admite revisión.
        {flujo.casos.some(c => c.proyectable) && " Para simular una acción, usa «Cambiar hecho» y elige uno con decisión."}</p>}
    </div>
  </article>;
}
