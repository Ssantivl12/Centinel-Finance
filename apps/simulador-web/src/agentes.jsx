import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Banknote, ClipboardCheck, Crosshair, FileText, PackageOpen, Search, ShieldCheck, TrendingDown, Users } from "lucide-react";
import { dia, focoDe, hora, pesos } from "./reproduccion.js";
import "./agentes.css";

export const RUTA_AGENTES = "/?vista=agentes";
export const rutaAgentes = (flujo) => `${RUTA_AGENTES}&flujo=${encodeURIComponent(flujo)}`;

const ICONOS = {
  descuentos: FileText, fuga: Users, mora: Banknote, stock: PackageOpen, margen: TrendingDown, "bajo-costo": ClipboardCheck,
};
const ETAPAS = [
  ["Detectar una señal", "El simulador registra lo que pasó.", Search],
  ["Revisar la evidencia", "Centinel consulta los hechos disponibles.", ShieldCheck],
  ["Decisión humana", "El equipo responsable decide o revisa.", Users],
];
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
  const respuesta = await fetch(`/api/agentes/${recurso}?${new URLSearchParams(params)}`, { signal }).catch((fallo) => {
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

function guardarTraza(resultado) {
  const archivo = new Blob([JSON.stringify(resultado, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(archivo);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = `investigacion-${resultado.id.slice(0, 12)}.json`;
  enlace.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function MensajeError({ error, reintentar, recargar }) {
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
    {resultado.historial_solicitudes.length > 0 && <details className="agente-historial">
      <summary>Fechas de las últimas solicitudes</summary>
      <ul>{resultado.historial_solicitudes.map((fecha) => <li key={fecha}><time dateTime={fecha}>{dia(fecha)} · {hora(fecha)}</time></li>)}</ul>
    </details>}
  </div>;
}

function Resultado({ resultado, eventos, abrirDetalle, comparar, comparacion, comparando, errorComparacion, recargar }) {
  const { metricas, traza } = resultado;
  const titulo = useRef(null);
  const diferencia = useRef(null);
  useEffect(() => { titulo.current.focus(); }, [resultado]);
  useEffect(() => { if (comparacion) diferencia.current.focus(); }, [comparacion]);
  return <div className="agente-resultado">
    <div className="agente-respuesta">
      <div className="agente-estado"><ClipboardCheck size={17} aria-hidden="true" /> {ESTADOS[resultado.estado]}</div>
      <h3 ref={titulo} tabIndex={-1}>{resultado.resumen}</h3>
      {resultado.estado === "respaldo" && <p>Una consulta no se pudo verificar. La respuesta usa los hechos iniciales del caso.</p>}
      {metricas.dias_sin_pedido != null && <p>
        {NUMERO.format(metricas.dias_sin_pedido)} días de pausa. Intervalo habitual de {NUMERO.format(metricas.intervalo_habitual_dias)} días.
      </p>}
      {metricas.resultado_cop != null && <p>Resultado de la venta tras descontar el costo de las unidades: <strong>{pesos(metricas.resultado_cop)}</strong></p>}
      <p className="agente-siguiente"><strong>Qué sigue</strong> {resultado.siguiente_paso}</p>
    </div>
    <details className="agente-demostracion">
      <summary>Ver los hechos usados y los pasos de Centinel</summary>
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
      <p className="agente-pie-traza">Solo lectura · Política {resultado.version_politica} · <button className="agente-texto-boton"
        type="button" onClick={() => guardarTraza(resultado)}>Descargar registro</button></p>
    </details>
  </div>;
}

function Investigacion({ caso, params, eventos, abrirDetalle, verMomento, recargar }) {
  const [resultado, fijarResultado] = useState(null);
  const [comparacion, fijarComparacion] = useState(null);
  const [pendiente, fijarPendiente] = useState("");
  const [error, fijarError] = useState(null);
  const [errorComparacion, fijarErrorComparacion] = useState(null);
  const peticion = useRef(null);
  useEffect(() => () => peticion.current?.abort(), []);

  async function investigar(variante) {
    const fija = variante === "fijo";
    const control = new AbortController();
    peticion.current?.abort();
    peticion.current = control;
    fijarPendiente(variante);
    (fija ? fijarErrorComparacion : fijarError)(null);
    try {
      const datos = await consultarAgente("investigacion", { ...params, caso: caso.id, variante }, control.signal);
      if (!control.signal.aborted) (fija ? fijarComparacion : fijarResultado)(datos);
    } catch (fallo) {
      if (!control.signal.aborted) (fija ? fijarErrorComparacion : fijarError)(fallo);
    } finally {
      if (!control.signal.aborted) fijarPendiente("");
    }
  }

  const hecho = eventos.get(caso.hecho_id);
  const iniciar = () => investigar("actual");
  return <>
    <div className="agente-caso-acciones">
      {!resultado && <button className="boton primario" type="button" onClick={iniciar} disabled={Boolean(pendiente)}>
        {pendiente ? "Investigando…" : <>Investigar caso <ArrowRight size={16} aria-hidden="true" /></>}
      </button>}
      {hecho && <button className="boton secundario" type="button" onClick={() => verMomento({
        titulo: caso.titulo, tiempo: hecho.tiempo, zona: focoDe(hecho), evento: hecho.frente ? hecho : null,
      })}><Crosshair size={16} aria-hidden="true" /> Ver en planta</button>}
    </div>
    <p className="solo-lectores" role="status">{pendiente ? "Consulta en curso…" : resultado && ESTADOS[resultado.estado]}</p>
    {error && <MensajeError error={error} recargar={recargar} reintentar={iniciar} />}
    {resultado && <Resultado resultado={resultado} eventos={eventos} abrirDetalle={abrirDetalle} recargar={recargar}
      comparar={() => investigar("fijo")} comparacion={comparacion} comparando={pendiente === "fijo"} errorComparacion={errorComparacion} />}
  </>;
}

function Flujo({ flujo, params, eventos, abrirDetalle, verMomento, recargar }) {
  const [seleccion, fijarSeleccion] = useState("");
  const caso = flujo.casos.find(({ id }) => id === seleccion) || flujo.casos[0];
  return <article className="panel agente-flujo" aria-labelledby="agente-flujo-titulo">
    <header>
      <h2 id="agente-flujo-titulo">{flujo.titulo}</h2>
      <p>{flujo.alcance}</p>
    </header>
    <div className="agente-flujo-cuerpo">
      <dl className="agente-responsable">
        <div><dt>Quién toma el relevo</dt><dd>{caso?.autoridad || flujo.autoridad}</dd></div>
        <div><dt>Qué requiere</dt><dd>{flujo.tipo}</dd></div>
      </dl>
      {caso ? <>
        <label className="agente-campo" htmlFor="agente-caso">Caso de la corrida</label>
        <select id="agente-caso" value={caso.id} onChange={(evento) => fijarSeleccion(evento.target.value)}>
          {flujo.casos.map((opcion) => <option key={opcion.id} value={opcion.id}>
            {opcion.titulo} · {opcion.entidad} · {dia(opcion.corte)}, {hora(opcion.corte)}
          </option>)}
        </select>
        <p className="agente-caso-compacto"><strong>{caso.titulo}</strong><br />
          <span translate="no">{caso.entidad}</span> · <time dateTime={caso.corte}>{dia(caso.corte)}, {hora(caso.corte)}</time>
        </p>
        <Investigacion key={caso.id} caso={caso} params={params} eventos={eventos}
          abrirDetalle={abrirDetalle} verMomento={verMomento} recargar={recargar} />
      </> : <div className="agente-vacio">
        <p>En este período no apareció una señal para este flujo. Prueba otro período o cambia el perfil de la corrida.</p>
      </div>}
    </div>
  </article>;
}

export function Agentes({ corrida, opciones, flujoActivo, navegarFlujo, abrirDetalle, verMomento, configurar, recargar, falloCorrida }) {
  const [catalogo, fijarCatalogo] = useState(null);
  const [error, fijarError] = useState(null);
  const [intento, reintentar] = useState(0);
  const params = useMemo(() => ({ ...opciones, revision: corrida?.revisionAgentes }), [opciones, corrida]);
  const eventos = useMemo(() => new Map(corrida?.eventos.map((evento) => [evento.id_evento, evento])), [corrida]);

  useEffect(() => {
    if (!params.revision) return;
    const control = new AbortController();
    fijarError(null);
    consultarAgente("casos", params, control.signal).then((datos) => {
      if (!control.signal.aborted) fijarCatalogo(datos);
    }).catch((fallo) => {
      if (!control.signal.aborted) fijarError(fallo);
    });
    return () => control.abort();
  }, [params, intento]);

  const flujo = catalogo?.flujos.find(({ id }) => id === flujoActivo) || catalogo?.flujos[0];
  return <main id="contenido-agentes" className="vista-agentes" aria-labelledby="titulo-agentes" tabIndex={-1}>
    <header className="agente-cabecera">
      <div>
        <h1 id="titulo-agentes">Investigaciones</h1>
        <p>Elige un caso. Centinel reúne los hechos y muestra quién puede dar el siguiente paso.</p>
      </div>
      {corrida && <div className="agente-corrida">
        <span>{opciones.via === "lago" ? opciones.corrida : opciones.perfil === "campana" ? "Semana de campaña" : "Semana habitual"}</span>
        <span>{dia(corrida.inicio)} – {dia(corrida.fin - 1)}</span>
        <button className="boton secundario agente-nueva" type="button" onClick={configurar}>Nueva corrida</button>
      </div>}
    </header>
    <ol className="agente-etapas" aria-label="Recorrido de una investigación">
      {ETAPAS.map(([etapa, descripcion, Icono]) => <li key={etapa}>
        <Icono size={19} strokeWidth={1.7} aria-hidden="true" />
        <div><strong>{etapa}</strong><p>{descripcion}</p></div>
      </li>)}
    </ol>
    {error && <MensajeError error={error} recargar={recargar} reintentar={() => reintentar(intento + 1)} />}
    {!catalogo && !error && <p className="agente-carga" role="status">
      {falloCorrida ? "Carga una corrida para investigar sus casos." : corrida && !params.revision
        ? "Reinicia el servicio del simulador para usar la vista de investigaciones." : "Buscando casos de la corrida…"}
    </p>}
    {catalogo && <div className="agente-espacio">
      <section className="panel agente-lista" aria-labelledby="agente-lista-titulo">
        <h2 id="agente-lista-titulo">Flujos que cubre</h2>
        <nav className="agente-flujos" aria-label="Elegir flujo">
          {catalogo.flujos.map((item) => {
            const Icono = ICONOS[item.id] || Search;
            return <a key={item.id} href={rutaAgentes(item.id)} onClick={navegarFlujo}
              aria-current={item.id === flujo.id ? "true" : undefined}>
              <Icono size={17} strokeWidth={1.7} aria-hidden="true" />
              <span>{item.titulo}</span>
              <span className="agente-total" aria-hidden="true">{item.casos.length}</span>
              <span className="solo-lectores">{item.casos.length} casos de ejemplo</span>
            </a>;
          })}
        </nav>
        <div className="agente-flujos-compacto">
          <label className="solo-lectores" htmlFor="agente-flujo">Elegir flujo</label>
          <select id="agente-flujo" value={flujo.id} onChange={(evento) => navegarFlujo(rutaAgentes(evento.target.value))}>
            {catalogo.flujos.map((item) => <option key={item.id} value={item.id}>{item.titulo}</option>)}
          </select>
        </div>
      </section>
      <Flujo key={flujo.id} flujo={flujo} params={params} eventos={eventos} abrirDetalle={abrirDetalle}
        verMomento={verMomento} recargar={recargar} />
    </div>}
  </main>;
}
