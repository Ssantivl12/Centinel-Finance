import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Pause, Play, SkipForward } from "lucide-react";
import { MensajeError } from "./agentes.jsx";
import { TITULOS } from "./escenarios.jsx";
import { Condiciones, Decidir, useConsulta } from "./decisiones.jsx";
import { planificarTrabajo } from "./movimiento.js";
import { dia, hora, indiceHasta, preparar, MINUTO } from "./reproduccion.js";
import { balance, describir, diferencia, seguir } from "./comparacion.js";
import "./comparacion.css";

const EJEMPLOS = {
  campana: { perfil: "campana", semilla: 11, intensidad: 1.4, dias: 14, inicio: "2026-11-23" },
  presion: { perfil: "habitual", semilla: 23, intensidad: 2, dias: 14, inicio: "2026-11-23" },
};
const instante = t => dia(t) + " · " + hora(t);
const reglas = {
  fuga: "Al contactar, el cliente pide cotización a las 48 h en condiciones base. En condiciones adversas no responde. La demanda espontánea continúa y cada pedido sigue los controles habituales.",
  stock: "A las 12 h se adelanta el saldo que aún falta, o la mitad entera en condiciones adversas. El flete cuesta $600 por unidad adelantada. El proveedor puede llegar primero.",
  descuentos: "La versión 1 se suspende al decidir. La nueva oferta se envía a las 2 h y se resuelve a las 4 h. En condiciones adversas el cliente solo acepta el descuento especial autorizado.",
  mora: "Se conserva la hora y el importe del aviso bancario. Priorizar añade una revisión a los 15 min, o a las 2 h bajo carga. Prevalece la primera verificación. La vía normal conserva la agenda de Cartera.",
  margen: "El neto mínimo se prueba en nuevas ofertas del producto hasta la próxima revisión de lista. En condiciones adversas el cliente acepta la mitad de las unidades si sube el precio.",
  "bajo-costo": "Gerencia registra el acuse en 1 h o en 8 h al cierre. En condiciones adversas se añaden 3 h. La factura y la pérdida permanecen intactas.",
};

function Trayectoria({ serie, escala, inicio, fin, actual }) {
  const [min, max] = escala;
  const x = t => 100 * (t - inicio) / (fin - inicio);
  const y = v => 36 - (v - min) * 32 / (max - min || 1);
  const linea = serie.map(({ tiempo, valor }, i) => i ? "H" + x(tiempo) + "V" + y(valor) : "M0 " + y(valor)).join(" ");
  return <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
    <path d={"M0 " + y(0) + "H100"} stroke="var(--borde-control)" strokeDasharray="2 2" />
    {serie.length > 0 && <path d={linea + "H" + x(actual)} stroke="var(--rama)" strokeWidth="2.5" />}
  </svg>;
}

function Rama({ Planta, titulo, corrida, hitos, serie, escala, actual, flujo, velocidad, reproduciendo, mover }) {
  const escena = useRef(null);
  const controles = useRef(null);
  const [lista, fijarLista] = useState(false);
  const trabajo = useMemo(() => planificarTrabajo(corrida.eventos), [corrida]);
  const visibles = hitos.slice(0, indiceHasta(hitos, actual));
  const [valor, detalle] = balance(flujo, visibles);
  const estado = corrida.cortes[indiceHasta(corrida.eventos, actual)];
  return <article className="panel rama">
    <h2>{titulo}</h2>
    <div className="rama-planta">
      <Planta escena={escena} controles={controles} lista={lista} fijarLista={fijarLista}
        estado={{ visible: true, corrida, actual, velocidad, reproduciendo, trabajo, zona: null, avisos: {} }} />
    </div>
    <div className="rama-cifras" ref={controles}>
      <strong>{valor}</strong><span>{detalle}</span>
      <Trayectoria serie={serie} escala={escala} inicio={hitos[0].tiempo} fin={corrida.fin} actual={actual} />
      <small>Planta · {estado.enTransito} en ruta · {estado.enRecepcion} órdenes abiertas</small>
    </div>
    <ol aria-label={"Historial " + titulo}>{visibles.reverse().map(e =>
      <li key={e.id_evento}><button onClick={() => mover(e.tiempo)}>
        <span>{instante(e.tiempo)} · {e.entidad_id}</span>
        {e === hitos[0] && flujo === "fuga" ? "Pausa detectada al corte" : describir(e)}
      </button></li>)}</ol>
  </article>;
}

function Analisis({ investigacion }) {
  return <details className="cmp-analisis">
    <summary>Qué observó Centinel al decidir</summary>
    <p>{investigacion.resumen} {investigacion.siguiente_paso}</p>
    <ol>{investigacion.traza.map((paso, i) => <li key={i}>{paso.titulo}</li>)}</ol>
    <p>Hecho de origen · {investigacion.caso.hecho_id} · {instante(investigacion.caso.corte)}</p>
  </details>;
}

function Evolucion({ Planta, datos, corrida, cambiar }) {
  const { caso, decision } = datos;
  const corte = Date.parse(caso.corte);
  const fin = corrida.fin - 1;
  const [actual, fijar] = useState(corte);
  const [activo, reproducir] = useState(false);
  const [velocidad, acelerar] = useState(60);
  const ramas = useMemo(() => [corrida, preparar(datos.alternativa)].map(c => ({
    corrida: c, hitos: seguir(c, caso),
  })), [corrida, datos, caso]);
  const series = useMemo(() => ramas.map(({ hitos }) => {
    const serie = [];
    for (const [i, h] of hitos.entries()) {
      if (i && !["venta_facturada", "solicitud_recibida", "pago_verificado", "recepcion_registrada", "perdida_revisada"].includes(h.tipo)) continue;
      serie.push({ tiempo: h.tiempo, valor: balance(caso.flujo, hitos.slice(0, i + 1))[2] });
    }
    return serie;
  }), [ramas, caso.flujo]);
  const visibles = series.map(s => s.slice(0, indiceHasta(s, actual)));
  const valores = visibles.flat().map(p => p.valor);
  const escala = [Math.min(0, ...valores), Math.max(0, ...valores)];
  const tiempos = useMemo(() => [...new Set(ramas.flatMap(r => r.hitos.map(h => h.tiempo)))].sort((a, b) => a - b), [ramas]);
  const siguiente = tiempos.find(t => t > actual);
  const mover = t => { reproducir(false); fijar(t); };
  useEffect(() => {
    if (!activo) return;
    let previo = performance.now();
    const id = setInterval(() => {
      const ahora = performance.now();
      const avance = (ahora - previo) * velocidad * 60;
      previo = ahora;
      fijar(t => Math.min(fin, t + avance));
    }, 60);
    return () => clearInterval(id);
  }, [activo, velocidad, fin]);
  useEffect(() => { if (actual >= fin) reproducir(false); }, [actual, fin]);
  return <>
    <div className="cmp-decision">
      <div><strong>{decision.rol} · {decision.elegida.titulo}</strong>
        <p>{actual >= corte ? decision.evidencia : "Ambas versiones comparten la misma historia hasta la señal."}</p>
        {actual >= corte && <Analisis investigacion={datos.investigacion} />}</div>
      <button className="boton secundario" onClick={cambiar}>Cambiar decisión</button>
    </div>
    <section className="panel cmp-reloj" aria-label="Reloj compartido">
      <button className="reproducir" aria-label={activo ? "Pausar comparación" : "Reproducir comparación"} onClick={() => {
        if (actual >= fin) fijar(corte);
        reproducir(!activo);
      }}>{activo ? <Pause size={16} /> : <Play size={16} />}</button>
      <strong>{instante(actual)}</strong>
      <select aria-label="Velocidad compartida" value={velocidad} onChange={e => acelerar(Number(e.target.value))}>
        {[5, 15, 60, 240].map(v => <option key={v} value={v}>{v}×</option>)}
      </select>
      <input type="range" aria-label="Tiempo de ambas plantas" aria-valuetext={instante(actual)}
        min={corrida.inicio} max={fin} step={MINUTO} value={actual} onChange={e => mover(Number(e.target.value))} />
      <div className="cmp-saltos">
        <button className="boton secundario" onClick={() => mover(corte)}>Decisión</button>
        <button className="boton primario" onClick={() => mover(siguiente)} disabled={!siguiente}>Siguiente hito <SkipForward size={14} /></button>
        <button className="boton secundario" onClick={() => mover(fin)}>Final</button>
      </div>
    </section>
    <p className="cmp-diferencia" role="status">{diferencia(caso.flujo, visibles, actual >= fin)}</p>
    <div className="cmp-ramas">{ramas.map((r, i) =>
      <Rama key={i} {...r} serie={visibles[i]} escala={escala} titulo={i ? "Con Centinel" : "Sin Centinel"} Planta={Planta}
        flujo={caso.flujo} actual={actual} velocidad={velocidad} reproduciendo={activo} mover={mover} />)}</div>
    <p className="cmp-nota">{actual >= fin && "Fin del período. Los asuntos abiertos siguen pendientes. "}
      {reglas[caso.flujo]} Las líneas muestran el indicador principal desde la decisión hasta el reloj actual, en la misma escala. Los movimientos físicos pueden coincidir.</p>
  </>;
}

export function Comparacion({ busqueda, opciones, corrida, ir, navegar, Planta }) {
  const q = new URLSearchParams(busqueda);
  const [editando, editar] = useState(false);
  const flujo = Object.hasOwn(TITULOS, q.get("flujo")) ? q.get("flujo") : "stock";
  const contexto = q.get("contexto") || "base";
  const semana = q.get("ejemplo") === "semana";
  const ejemplo = semana || Object.hasOwn(EJEMPLOS, q.get("ejemplo")) ? q.get("ejemplo") : opciones.via === "lago" ? "campana" : "";
  const parametros = semana ? Object.fromEntries(["inicio", "semilla", "perfil", "intensidad", "incidentes"].map(k => [k, q.get(k)])) : {};
  const config = semana ? { ...parametros, dias: 7 } : EJEMPLOS[ejemplo] || opciones;
  const carga = useConsulta("simulacion", ejemplo ? config : null);
  const control = useMemo(() => ejemplo ? carga.datos && preparar(carga.datos) : corrida, [ejemplo, carga.datos, corrida]);
  const revision = control?.revisionAgentes;
  const catalogo = useConsulta("casos", revision ? { ...config, revision } : null);
  const casos = catalogo.datos?.flujos.find(f => f.id === flujo)?.casos.filter(c => c.proyectable);
  const caso = q.has("id") ? casos?.find(c => c.id === q.get("id")) :
    casos?.find(c => c.senal === "recepcion_parcial") || casos?.[0];
  const cambio = (q.has("revision") && q.get("revision") !== revision) || (q.has("corte") && caso?.corte !== q.get("corte"));
  const pasos = q.get("pasos") || "";
  const consulta = useConsulta(pasos ? "comparacion" : "decision", caso && !cambio
    ? { ...config, revision, caso: caso.id, contexto, pasos } : null);
  const destino = params => ir("/?" + new URLSearchParams({ vista: "comparar", flujo, ejemplo, contexto,
    ...(params.ejemplo === undefined ? parametros : {}), ...params }));
  const seleccionar = (pasos = "") => {
    editar(false);
    destino({ revision, id: caso.id, pasos });
  };
  const fallo = [carga, catalogo, consulta].find(p => p.error);
  const datos = consulta.datos;
  const principal = useRef(null);
  useEffect(() => {
    if (datos && pasos) principal.current?.focus({ preventScroll: true });
  }, [datos, pasos]);
  return <main ref={principal} id="contenido-comparar" className="cmp" tabIndex={-1}>
    <header><h1>Una corrida, dos plantas</h1>
      <a href="/" className="boton secundario" onClick={navegar}><ArrowLeft size={16} /> Volver a planta</a></header>
    <div className="cmp-origen">
      <div><strong>{TITULOS[flujo]}{caso && !cambio && " · " + caso.entidad}</strong>
        <p>{semana ? "Evaluación" : ejemplo === "campana" ? "Campaña" : ejemplo ? "Alta intensidad" : "Corrida actual"}
          {" · Semilla "}{config.semilla} · {config.dias} días · Intensidad {config.intensidad}×
          {caso && !cambio && " · " + instante(caso.corte)}</p>
      </div>
      <button type="button" className="boton secundario" aria-controls="origen" aria-expanded={editando}
        onClick={() => editar(!editando)}>{editando ? "Cerrar ajustes" : "Cambiar origen"}</button>
      <Condiciones contexto={contexto} cambiar={valor => destino({ contexto: valor, ...(caso && !cambio ? { revision, id: caso.id, pasos } : {}) })} />
    </div>
    <div id="origen" className="cmp-selectores" hidden={!editando}>
      <label>Corrida<select value={ejemplo} onChange={e => destino({ ejemplo: e.target.value })}>
        {opciones.via !== "lago" && <option value="">Actual · semilla {opciones.semilla}</option>}
        {semana && <option value="semana">Evaluación · {config.semilla}</option>}
        <option value="campana">Campaña · 11</option><option value="presion">Intensidad · 23</option>
      </select></label>
      <label>Escenario<select value={flujo} onChange={e => destino({ flujo: e.target.value })}>
        {Object.entries(TITULOS).map(([id, titulo]) => <option value={id} key={id}>{titulo}</option>)}
      </select></label>
      <label>Hecho de origen<select value={caso?.id || ""} disabled={!casos?.length} onChange={e => destino({ revision, id: e.target.value })}>
        {casos?.map(c => <option key={c.id} value={c.id}>{c.entidad} · {instante(c.corte)}{c.senal === "recepcion_parcial" ? " · Parcial" : ""}</option>)}
      </select></label>
    </div>
    {fallo ? <MensajeError {...fallo} recargar={() => destino({})} /> :
      casos && (!caso || cambio) ? <div className="lab-vacio"><p>{casos.length ? "El hecho pertenece a otra corrida." : "No hay señales compatibles en este período."}</p>
        <button className="boton secundario" onClick={() => destino(casos.length ? {} : { ejemplo: "campana" })}>{casos.length ? "Ver casos actuales" : "Probar campaña"}</button></div> :
      datos?.etapa ? <section className="panel lab-ficha">
        <Analisis investigacion={datos.investigacion} />
        <p className="cmp-regla">Tu decisión se aplica a una copia de la planta. {reglas[flujo]}</p>
        <Decidir enPlanta datos={datos} elegir={lista => seleccionar(lista[0])} />
      </section> : datos ? <Evolucion key={busqueda} Planta={Planta} datos={datos} corrida={control} cambiar={() => seleccionar()} /> :
      <p role="status">Preparando la comparación…</p>}
  </main>;
}
