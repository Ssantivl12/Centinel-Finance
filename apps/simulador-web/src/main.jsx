import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDown, ChevronDown, ChevronLeft, ChevronRight, Crosshair, Factory, Forklift,
  Minus, PackageCheck, PanelRightClose, PanelRightOpen, Pause, Play, Plus, Route, ShieldCheck, SlidersHorizontal, Truck, Warehouse, Workflow, X,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource/barlow-condensed/latin-600.css";
import "./estilos.css";
import { Comparacion } from "./comparacion.jsx";
import { Decisiones, Evaluacion } from "./decisiones.jsx";
import { Bitacoras, DetalleHecho, ParteOperativo } from "./bitacoras.jsx";
import { Escenario, Escenarios, RUTA_ESCENARIOS, rutaArquitectura, TITULOS } from "./escenarios.jsx";
import { momentosDeCorrida } from "./momentos.js";
import { planificarTrabajo } from "./movimiento.js";
import { DIA, MINUTO, agruparActividad, cambiosDeReproduccion, dia, focoDe, hora, indiceHasta, observar, preparar } from "./reproduccion.js";
import { seguimientoAlCorte } from "./seguimiento.js";
import { DetalleIncidencia, PanelSeguimiento, SelectorCentinel } from "./seguimiento.jsx";

const INICIAL = {
  via: "directa", inicio: "2026-11-23", dias: 7, perfil: "habitual", semilla: 7,
  intensidad: 1, incidentes: "1", corrida: "",
};
const INTENSIDAD_MINIMA = 0.25;
const INTENSIDAD_MAXIMA = 3;
const PANEL_COMPACTO = "(max-width: 799px)";
const FORMATO_INTENSIDAD = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 2 });
const SIN_AVISOS = { entradas: {}, zonas: {}, incidencias: new Set() };
const VACIO = { actividad: [], metricas: {}, cantidades: {}, enTransito: 0, enRecepcion: 0 };
const ZONAS = [
  { id: "A", nombre: "Bodega A", Icono: Warehouse },
  { id: "planta", nombre: "Clasificación", Icono: Forklift },
  { id: "B", nombre: "Bodega B", Icono: Warehouse },
  { id: "recepcion", nombre: "Recepción", Icono: PackageCheck },
  { id: "ruta", nombre: "Patio de camiones", Icono: Truck },
  { id: "calle", nombre: "Calle", Icono: Route },
];

const VISTAS = [
  { id: "planta", titulo: "Planta", href: "/", contenido: "planta" },
  { id: "escenarios", titulo: "Escenarios", href: RUTA_ESCENARIOS, contenido: "contenido-escenarios" },
  { id: "agentes", contenido: "contenido-agentes" },
  { id: "comparar", contenido: "contenido-comparar" },
  { id: "decisiones", titulo: "Caso guiado", href: "/?vista=decisiones", contenido: "contenido-decisiones" },
  { id: "evaluacion", titulo: "Evaluación", href: "/?vista=evaluacion", contenido: "contenido-evaluacion" },
];

const ParteOperativoMemo = memo(ParteOperativo);
const BitacorasMemo = memo(Bitacoras);
const PanelSeguimientoMemo = memo(PanelSeguimiento);

function contenidoDe(vista) {
  return VISTAS.find(({ id }) => id === vista).contenido;
}

function enfocarContenido() {
  const destino = document.getElementById(contenidoDe(vistaActual().vista));
  destino?.scrollIntoView({ block: "start" });
  destino?.focus({ preventScroll: true });
}

function vistaActual() {
  const { search, hash } = window.location;
  const params = new URLSearchParams(search);
  const vista = VISTAS.find(({ id }) => id === params.get("vista"))?.id || "planta";
  const caso = hash.startsWith("#caso-") ? hash.slice("#caso-".length) : "";
  return { vista, caso, flujo: params.get("flujo"), busqueda: search };
}

function BotonIcono({ icono: Icono, titulo, onClick, disabled }) {
  return <button className="boton-icono" type="button" title={titulo} aria-label={titulo} disabled={disabled} onClick={onClick}>
    <Icono size={16} strokeWidth={1.6} aria-hidden="true" />
  </button>;
}

function Planta3D({ estado, escena, controles, lista, fijarLista }) {
  const contenedor = useRef(null);
  const encuadre = useRef(null);
  const estadoActual = useRef(estado);
  const [sinWebGL, setSinWebGL] = useState(false);
  const [montar, habilitarMontaje] = useState(estado.visible);
  useEffect(() => {
    estadoActual.current = estado;
    if (estado.visible && !montar) habilitarMontaje(true);
    escena.current?.actualizar();
  }, [estado, escena, montar]);
  useEffect(() => {
    if (!montar) return;
    let descartado = false;
    let motor;
    import("./escena.js").then(({ montarEscena }) => {
      if (descartado) return;
      motor = montarEscena(contenedor.current, encuadre.current, controles.current,
        () => estadoActual.current, () => fijarLista(true));
      escena.current = motor;
      if (estadoActual.current.zona) motor.foco(estadoActual.current.zona);
    }).catch((error) => {
      if (descartado) return;
      console.warn("Vista 3D no disponible", error);
      setSinWebGL(true);
    });
    return () => {
      descartado = true;
      motor?.liberar();
      escena.current = null;
    };
  }, [escena, controles, fijarLista, montar]);

  return <>
    <div className="visor" aria-hidden="true">
      <div className="lienzo" ref={contenedor} />
      <div className="encuadre-visor" ref={encuadre} />
    </div>
    {!lista && !sinWebGL && <div className="sin-webgl" role="status">Cargando la planta 3D…</div>}
    {sinWebGL && <div className="sin-webgl" role="status">
      <Factory size={32} aria-hidden="true" /><strong>Vista 3D no disponible</strong>
      <span>La actividad y el reloj de la corrida siguen disponibles.</span>
    </div>}
  </>;
}

function Zonas({ zona, activarZona }) {
  return <nav className="zonas" aria-label="Áreas de la planta">
    {ZONAS.map(({ id, nombre, Icono }) => <button key={id} type="button" className="zona" aria-pressed={zona === id}
        onClick={() => activarZona(zona === id ? null : id)}>
      <Icono size={16} strokeWidth={1.6} />{nombre}
    </button>)}
  </nav>;
}

function Reloj({ corrida, actual, reproduciendo, velocidad, cambiaVelocidad, toggle, mover }) {
  const diaIndice = corrida ? Math.floor((actual - corrida.inicio) / DIA) : 0;
  const totalDias = corrida ? Math.round((corrida.fin - corrida.inicio) / DIA) : 0;
  const inicioDia = corrida ? corrida.inicio + diaIndice * DIA : 0;
  const minuto = corrida ? Math.floor((actual - inicioDia) / MINUTO) : 0;
  const ticks = ["00:00", "06:00", "12:00", "18:00", "24:00"];
  const irDia = (cambio) => mover(actual + cambio * DIA, true);

  return <section className="reloj" aria-label="Control de reproducción">
    <button type="button" className="reproducir" onClick={toggle} disabled={!corrida} aria-label={reproduciendo ? "Pausar" : "Reproducir"} title={reproduciendo ? "Pausar" : "Reproducir"}>
      {reproduciendo ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}
    </button>
    <div className="reloj-lectura">
      <div>{corrida ? dia(actual) : "Reloj simulado"}</div>
      <strong>{corrida ? hora(actual) : "–:–"}</strong>
    </div>
    <div className="reloj-lateral">
      <div className="selector velocidad">
        <select value={velocidad} onChange={(e) => cambiaVelocidad(Number(e.target.value))} aria-label="Velocidad de reproducción" disabled={!corrida}>
          {[1, 5, 15, 60].map((valor) => <option value={valor} key={valor}>{valor}×</option>)}
        </select><ChevronDown size={16} strokeWidth={1.6} />
      </div>
      <div className="dias-control">
        <BotonIcono icono={ChevronLeft} titulo="Día anterior" onClick={() => irDia(-1)} disabled={!corrida || diaIndice === 0} />
        <span>{totalDias ? `Día ${diaIndice + 1} / ${totalDias}` : "—"}</span>
        <BotonIcono icono={ChevronRight} titulo="Día siguiente" onClick={() => irDia(1)} disabled={!corrida || diaIndice >= totalDias - 1} />
      </div>
    </div>
    <div className="linea-tiempo">
      <input type="range" aria-label="Hora del día simulado" aria-valuetext={corrida ? hora(actual) : "Sin corrida"}
        min="0" max="1439" value={minuto} disabled={!corrida}
        onChange={(e) => mover(inicioDia + Number(e.target.value) * MINUTO, true)}
        style={{ "--progreso": `${minuto / 1439 * 100}%` }} />
      <div className="linea-ticks" aria-hidden="true">{ticks.map((tick) => <span key={tick}>{tick}</span>)}</div>
    </div>
  </section>;
}

function ConfiguracionModal({ visible, cerrar, opciones, lago, iniciar }) {
  const dialogo = useRef(null);
  const [campos, fijarCampos] = useState(opciones);
  useEffect(() => {
    const modal = dialogo.current;
    if (visible && !modal.open) {
      fijarCampos(opciones);
      modal.showModal();
    } else if (!visible && modal.open) {
      modal.close();
    }
  }, [visible, opciones]);
  const cambiar = (evento) => {
    const { name, value, checked, type } = evento.target;
    fijarCampos((anterior) => ({ ...anterior, [name]: type === "checkbox" ? (checked ? "1" : "0") : value }));
  };
  const directa = campos.via === "directa";
  const intensidad = `${FORMATO_INTENSIDAD.format(campos.intensidad)}×`;
  const progreso = (campos.intensidad - INTENSIDAD_MINIMA) / (INTENSIDAD_MAXIMA - INTENSIDAD_MINIMA) * 100;
  return <dialog ref={dialogo} className="configuracion" onCancel={cerrar} aria-labelledby="titulo-config">
    <form onSubmit={(e) => { e.preventDefault(); iniciar(campos); }}>
      <header><div><h2 id="titulo-config">Nueva corrida</h2><p>Elige el período y la fuente de los hechos</p></div>
        <BotonIcono icono={X} titulo="Cerrar configuración" onClick={cerrar} /></header>
      <div className="campos">
        <label>Fuente<select name="via" value={campos.via} onChange={cambiar}>
          <option value="directa">Generación directa</option>
          <option value="lago" disabled={!lago.corridas.length}>Lotes del data lake</option>
        </select></label>
        {directa ? <label>Perfil<select name="perfil" value={campos.perfil} onChange={cambiar}>
          <option value="habitual">Semana habitual</option><option value="campana">Semana de campaña</option>
        </select></label> : <label>Corrida publicada<select name="corrida" value={campos.corrida} onChange={cambiar} required>
          <option value="">Selecciona una corrida</option>{lago.corridas.map((id) => <option key={id}>{id}</option>)}
        </select></label>}
        {directa && <p className="perfil-ayuda">{campos.perfil === "campana"
          ? "En campaña llegan más pedidos y los traslados pueden tardar más."
          : "Una semana habitual mantiene el ritmo normal de pedidos, con sus variaciones y demoras."}
          {" "}Desactiva los incidentes para observar solo las variaciones del perfil.</p>}
        <label>Primer día<input name="inicio" type="date" onChange={cambiar} value={campos.inicio} required /></label>
        <label>Días a reproducir<input name="dias" type="number" min="1" max="31" onChange={cambiar} value={campos.dias} required /></label>
        {directa && <>
          <div className="campo-intensidad">
            <div className="intensidad-lectura"><label htmlFor="intensidad">Intensidad</label><span aria-hidden="true">{intensidad}</span></div>
            <input id="intensidad" name="intensidad" type="range" min={INTENSIDAD_MINIMA} max={INTENSIDAD_MAXIMA} step=".05"
              value={campos.intensidad} aria-valuetext={intensidad} aria-describedby="ayuda-intensidad" onChange={cambiar}
              style={{ "--progreso": `${progreso}%` }} />
            <div className="intensidad-escala" aria-hidden="true"><span>Suave</span><span>Máxima</span></div>
            <p id="ayuda-intensidad">Aumenta el impacto de los incidentes habilitados y la demanda durante una campaña.</p>
          </div>
          <label>Semilla<input name="semilla" type="number" step="1" onChange={cambiar} value={campos.semilla} required /></label>
          <div className="opciones-avanzadas">
            <label><input name="incidentes" type="checkbox" onChange={cambiar} checked={campos.incidentes === "1"} /> Incidentes operativos</label>
          </div>
        </>}
      </div>
      <footer><button className="boton secundario" type="button" onClick={cerrar}>Cancelar</button>
        <button className="boton primario" type="submit"><Play size={16} strokeWidth={1.6} /> Iniciar corrida</button></footer>
    </form>
  </dialog>;
}

function App() {
  const [{ vista, caso, flujo, busqueda }, fijarVista] = useState(vistaActual);
  const escenario = vista === "escenarios" ? caso : vista === "agentes" && !Object.hasOwn(TITULOS, flujo) ? "descuentos" : flujo;
  const [registro, fijarRegistro] = useState([]);
  const registrar = useCallback((entrada) => fijarRegistro((prev) =>
    prev.some((item) => item.clave === entrada.clave) ? prev : [entrada, ...prev].slice(0, 50)), []);
  const seccion = vista === "comparar" ? "planta" :
    vista === "agentes" || (vista === "decisiones" && Object.hasOwn(TITULOS, flujo)) ? "escenarios" : vista;
  const arquitectura = vista === "evaluacion" && new URLSearchParams(busqueda).get("seccion") === "tecnologia";
  useEffect(() => {
    const nombre = TITULOS[escenario];
    const titulo = arquitectura ? "Cómo funciona" : VISTAS.find(v => v.id === seccion).titulo;
    document.title = [seccion === "escenarios" && typeof nombre === "string" ? nombre : "", titulo, "Centinel"].filter(Boolean).join(" · ");
  }, [seccion, escenario, arquitectura]);
  const [opciones, fijarOpciones] = useState(INICIAL);
  const [corrida, fijarCorrida] = useState(null);
  const [actual, fijarActual] = useState(0);
  const [reproduciendo, reproducir] = useState(false);
  useEffect(() => {
    if (vista === "comparar") reproducir(false);
  }, [vista, corrida]);
  const [velocidad, cambiaVelocidad] = useState(5);
  const [cargando, cargar] = useState(true);
  const [error, fijarError] = useState("");
  const [configurar, fijarConfigurar] = useState(false);
  const [lago, fijarLago] = useState({ corridas: [] });
  const [zona, fijarZona] = useState(null);
  const [seleccion, fijarSeleccion] = useState(null);
  const [incidencia, fijarIncidencia] = useState(null);
  const [centinelActivo, fijarCentinelActivo] = useState(false);
  const [momentoVisto, fijarMomentoVisto] = useState(null);
  const [panelAbierto, fijarPanelAbierto] = useState(() => !matchMedia(PANEL_COMPACTO).matches);
  const [zonasAbiertas, fijarZonasAbiertas] = useState(false);
  const [plantaLista, fijarPlantaLista] = useState(false);
  const [soloIncidencias, filtrarIncidencias] = useState(false);
  const [avisos, fijarAvisos] = useState(SIN_AVISOS);
  const cursor = useRef(null);
  const sacudida = useRef(null);
  const panelIncidencias = useRef(null);
  const escena = useRef(null);
  const peticion = useRef(null);
  const configSolicitada = useRef(INICIAL);
  const botonReintentar = useRef(null);
  const planta = useRef(null);
  const controlesPlanta = useRef(null);
  const botonZonas = useRef(null);
  const anclaInicial = useRef(window.location.hash);
  const limpiarAvisos = useCallback(() => {
    fijarAvisos(SIN_AVISOS);
    sacudida.current?.cancel();
  }, []);
  const abrir = useCallback(async (config, reintento = false) => {
    configSolicitada.current = config;
    peticion.current?.abort();
    const control = new AbortController();
    peticion.current = control;
    cargar(true);
    if (!reintento) fijarError("");
    reproducir(false);
    limpiarAvisos();
    try {
      const consulta = new URLSearchParams(config);
      const respuesta = await fetch(`/api/simulacion?${consulta}`, { signal: control.signal });
      if (!respuesta.ok) throw new Error((await respuesta.json().catch(() => ({}))).error || "No se pudo cargar el simulador.");
      const datos = preparar(await respuesta.json());
      if (control.signal.aborted) return;
      if (reintento && document.activeElement === botonReintentar.current) enfocarContenido();
      fijarError("");
      fijarCorrida(datos);
      fijarOpciones(config);
      fijarActual(datos.inicio + 10.6 * 60 * MINUTO);
      fijarZona(null);
      fijarSeleccion(null);
      fijarIncidencia(null);
      fijarMomentoVisto(null);
      filtrarIncidencias(false);
      escena.current?.reiniciar();
      reproducir(!matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch (fallo) {
      if (!control.signal.aborted) {
        fijarError(fallo instanceof TypeError ? "El servicio del simulador no respondió." : fallo.message);
      }
    } finally {
      if (!control.signal.aborted) cargar(false);
    }
  }, [limpiarAvisos]);

  useEffect(() => {
    abrir(INICIAL);
    return () => peticion.current?.abort();
  }, [abrir]);

  useEffect(() => {
    const sincronizarVista = () => {
      const destino = vistaActual();
      fijarVista(destino);
      if (destino.vista === "planta") {
        const seccion = window.location.hash.slice(1) || "planta";
        requestAnimationFrame(() => document.getElementById(seccion)?.scrollIntoView({ block: "start" }));
      }
    };
    if (window.location.hash) sincronizarVista();
    window.addEventListener("popstate", sincronizarVista);
    return () => window.removeEventListener("popstate", sincronizarVista);
  }, []);

  useEffect(() => {
    if (cargando || !anclaInicial.current) return;
    const ancla = anclaInicial.current;
    anclaInicial.current = "";
    if (vista === "planta" && window.location.hash === ancla) {
      document.getElementById(ancla.slice(1))?.scrollIntoView({ block: "start" });
    }
  }, [cargando, vista]);

  useEffect(() => {
    const consulta = matchMedia(PANEL_COMPACTO);
    const ajustarPanel = (evento) => fijarPanelAbierto(!evento.matches);
    consulta.addEventListener("change", ajustarPanel);
    return () => consulta.removeEventListener("change", ajustarPanel);
  }, []);

  useEffect(() => {
    if (!corrida || !reproduciendo) return;
    let previo = performance.now();
    const intervalo = setInterval(() => {
      const ahora = performance.now();
      const transcurrido = Math.min(250, ahora - previo);
      previo = ahora;
      fijarActual((tiempo) => Math.min(corrida.fin - 1, tiempo + transcurrido * velocidad * 60));
    }, 120);
    return () => clearInterval(intervalo);
  }, [corrida, reproduciendo, velocidad]);

  useEffect(() => {
    if (corrida && actual >= corrida.fin - 1) reproducir(false);
  }, [actual, corrida]);

  const limite = corrida ? indiceHasta(corrida.eventos, actual) : 0;
  useEffect(() => {
    const anterior = cursor.current;
    cursor.current = { corrida, limite };
    if (!corrida || anterior?.corrida !== corrida || limite <= anterior.limite || !reproduciendo || vista !== "planta") return;

    const cambios = cambiosDeReproduccion(corrida.eventos, anterior.limite, limite);
    if (!Object.keys(cambios.zonas).length) return;
    const ahora = performance.now();
    fijarAvisos((previos) => {
      const entradas = { ...previos.entradas };
      const zonas = { ...previos.zonas };
      for (const [frente, cantidad] of Object.entries(cambios.entradas)) entradas[frente] = { cantidad, limite };
      for (const [id, incidencia] of Object.entries(cambios.zonas)) {
        if (incidencia || !zonas[id]?.incidencia || zonas[id].hasta <= ahora) {
          zonas[id] = { incidencia, hasta: ahora + (incidencia ? 1400 : 700) };
        }
      }
      return { entradas, zonas, incidencias: cambios.incidencias.size ? cambios.incidencias : previos.incidencias };
    });
    if (cambios.incidencias.size && !sacudida.current?.pending && sacudida.current?.playState !== "running"
        && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      sacudida.current = panelIncidencias.current?.animate([
        { transform: "translateX(0)" }, { transform: "translateX(-3px)" }, { transform: "translateX(2px)" },
        { transform: "translateX(-1px)" }, { transform: "translateX(0)" },
      ], { duration: 280, easing: "ease-out" });
    }
  }, [corrida, limite, reproduciendo, vista]);

  const inicioDia = corrida ? corrida.inicio + Math.floor((actual - corrida.inicio) / DIA) * DIA : 0;
  const resumen = useMemo(() => corrida ? observar(corrida, limite, inicioDia) : VACIO, [corrida, limite, inicioDia]);
  const actividad = useMemo(() => agruparActividad(resumen.actividad, inicioDia), [resumen, inicioDia]);
  const corteSeguimiento = corrida?.eventos[limite - 1]?.tiempo ?? corrida?.inicio ?? 0;
  const seguimiento = useMemo(() => seguimientoAlCorte(corrida?.seguimiento ?? [], corteSeguimiento), [corrida, corteSeguimiento]);
  const trabajo = useMemo(() => planificarTrabajo(corrida?.eventos || []), [corrida]);
  const momentos = useMemo(() => corrida ? momentosDeCorrida(corrida) : {}, [corrida]);
  const activarZona = useCallback((id) => {
    fijarZona(id);
    escena.current?.foco(id);
  }, []);
  const abrirDetalle = useCallback((evento) => {
    reproducir(false);
    fijarIncidencia(null);
    fijarSeleccion(evento);
  }, []);
  const abrirIncidencia = useCallback((caso) => {
    reproducir(false);
    fijarIncidencia({ caso, corte: corteSeguimiento });
  }, [corteSeguimiento]);
  const cambiarModo = useCallback((activo) => {
    fijarCentinelActivo(activo);
    if (activo) fijarPanelAbierto(true);
  }, []);
  const volverAPlanta = useCallback(() => {
    if (matchMedia(PANEL_COMPACTO).matches) fijarPanelAbierto(false);
    requestAnimationFrame(() => {
      planta.current?.scrollIntoView({ block: "start" });
      planta.current?.focus({ preventScroll: true });
    });
  }, []);
  const mover = useCallback((nuevo, pausar = false) => {
    if (!corrida) return;
    limpiarAvisos();
    fijarMomentoVisto(null);
    fijarActual(Math.max(corrida.inicio, Math.min(corrida.fin - 1, nuevo)));
    if (pausar) reproducir(false);
  }, [corrida, limpiarAvisos]);
  const toggle = () => {
    if (actual >= corrida.fin - 1) mover(corrida.inicio);
    if (!reproduciendo) fijarMomentoVisto(null);
    reproducir(!reproduciendo);
  };
  const verConfiguracion = useCallback(async () => {
    fijarConfigurar(true);
    try {
      const respuesta = await fetch("/api/lago");
      if (respuesta.ok) fijarLago(await respuesta.json());
    } catch { }
  }, []);
  const recargarCorrida = useCallback(() => abrir(opciones), [abrir, opciones]);
  const navegarA = useCallback((href, desplazar = true) => {
    const destino = new URL(href, window.location.href).href;
    if (destino === window.location.href) return;
    window.history.pushState(null, "", destino);
    fijarVista(vistaActual());
    if (desplazar) window.scrollTo(0, 0);
  }, []);
  const cambiarVista = useCallback((evento) => {
    if (evento.button !== 0 || evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
    evento.preventDefault();
    navegarA(evento.currentTarget.href);
    if (evento.currentTarget.getAttribute("href") === "/") volverAPlanta();
    if (evento.detail === 0 && vistaActual().vista !== "planta") requestAnimationFrame(enfocarContenido);
  }, [navegarA, volverAPlanta]);
  const verMomento = useCallback((momento) => {
    mover(momento.tiempo, true);
    fijarMomentoVisto(momento);
    fijarSeleccion(null);
    navegarA("/");
    activarZona(momento.zona);
    volverAPlanta();
  }, [activarZona, mover, navegarA, volverAPlanta]);
  const ubicar = (evento) => {
    if (vista !== "planta") {
      verMomento({ titulo: evento.titulo, tiempo: evento.tiempo, zona: focoDe(evento), evento });
      return;
    }
    fijarSeleccion(null);
    activarZona(focoDe(evento));
    volverAPlanta();
  };

  return <>
    <a className="saltar-contenido boton primario" href={"#" + contenidoDe(vista)}
      onClick={(evento) => { evento.preventDefault(); enfocarContenido(); }}>Saltar al contenido</a>
    <header className="barra">
      <div className="barra-contenido">
        <div className="marca"><span className="marca-icono"><Factory size={16} strokeWidth={1.6} /></span><strong>Centinel</strong></div>
        <span className="barra-divisor" />
        <span className="barra-producto">Simulación de negocio</span>
        <nav className="barra-vistas" aria-label="Vistas del simulador">
          {VISTAS.filter(destino => destino.href).map((destino) => <a key={destino.id} href={destino.href}
            aria-current={!arquitectura && seccion === destino.id ? "page" : undefined}
            onClick={cambiarVista}>{destino.titulo}</a>)}
        </nav>
        <a className="barra-arquitectura" href={rutaArquitectura(seccion === "escenarios" || arquitectura ? escenario : null)}
          onClick={cambiarVista} aria-current={arquitectura ? "page" : undefined}>
          <Workflow size={16} aria-hidden="true" /> Cómo funciona
        </a>
        <span className="barra-modo">Datos sintéticos · Hora de Colombia</span>
      </div>
      <div className="estado-carga" data-visible={Boolean(error)}>
        <p role="status" className={error ? undefined : "solo-lectores"}>
          {cargando ? "Cargando la corrida…" : error
            ? `No se pudo cargar la corrida. ${error} ${corrida ? "Sigues viendo la corrida anterior." : ""}`
            : "Corrida cargada."}
        </p>
        {error && <button className="boton secundario" type="button" ref={botonReintentar}
          aria-disabled={cargando} onClick={() => { if (!cargando) abrir(configSolicitada.current, true); }}>
          Reintentar carga
        </button>}
      </div>
    </header>
    {vista === "comparar" && <Comparacion busqueda={busqueda} corrida={corrida} opciones={opciones}
      ir={navegarA} navegar={cambiarVista} Planta={Planta3D} />}
    {seccion === "escenarios" && (Object.hasOwn(TITULOS, escenario) ?
      <Escenario key={escenario} flujo={escenario} navegar={cambiarVista} momentos={momentos}
        cargando={cargando && !corrida} fallo={error && !corrida} verMomento={verMomento} abrirDetalle={abrirDetalle}>
        <Decisiones vista={vista} flujo={escenario} busqueda={busqueda} corrida={corrida} opciones={opciones}
          navegar={cambiarVista} ir={navegarA} registrar={registrar} abrirDetalle={abrirDetalle} verMomento={verMomento}
          configurar={verConfiguracion} recargar={recargarCorrida} fallo={error && !corrida} />
      </Escenario> : <Escenarios navegar={cambiarVista} />)}
    {seccion === "decisiones" && <Decisiones flujo="guia" busqueda={busqueda} navegar={cambiarVista}
      ir={navegarA} registrar={registrar} recargar={recargarCorrida} />}
    {vista === "evaluacion" && <Evaluacion ir={navegarA} busqueda={busqueda} registro={registro} navegar={cambiarVista} revision={corrida?.revisionAgentes} />}
    <main className="vista-planta" hidden={vista !== "planta"}>
      <section id="planta" className="escenario" data-centinel={centinelActivo} aria-labelledby="titulo-planta"
        aria-describedby={momentoVisto ? "momento-en-planta" : undefined} ref={planta} tabIndex={-1}>
        <div className="area-visor">
          <header className="planta-cabecera">
            <p className="empresa">Distribuidora Andina</p>
            <h1 id="titulo-planta">Planta de operaciones</h1>
            {centinelActivo && <p className="centinel-en-planta"><ShieldCheck size={15} aria-hidden="true" /> Centinel activo</p>}
          </header>
          <Planta3D escena={escena} controles={controlesPlanta} lista={plantaLista} fijarLista={fijarPlantaLista}
            estado={{ visible: vista === "planta" && !configurar && !seleccion && !incidencia,
              reproduciendo, velocidad, actual, corrida, trabajo, zona, avisos: avisos.zonas }} />
        </div>
        <div className="pie-planta">
          {momentoVisto && <div className="momento-en-planta">
            <Crosshair size={16} aria-hidden="true" />
            <div id="momento-en-planta"><strong>{momentoVisto.titulo}</strong>{momentoVisto.descripcion && <p>{momentoVisto.descripcion}</p>}</div>
            {momentoVisto.evento && <button className="boton secundario" type="button"
              aria-describedby="momento-en-planta" onClick={() => abrirDetalle(momentoVisto.evento)}>Evidencia</button>}
            <BotonIcono icono={X} titulo="Cerrar momento de la corrida" onClick={() => {
              fijarMomentoVisto(null);
              controlesPlanta.current?.focus({ preventScroll: true });
            }} />
          </div>}
          <section className="controles-simulacion" aria-label="Controles de simulación" ref={controlesPlanta} tabIndex={-1}>
            <div className="visor-datos">
              <span>{opciones.via === "lago" ? "Data lake" : opciones.perfil === "campana" ? "Semana de campaña" : "Semana habitual"}</span>
              <span className={`estado-reloj ${reproduciendo ? "activo" : ""}`}><i />
                {cargando ? "Cargando" : !corrida ? "Sin datos" : reproduciendo ? "En marcha" : actual >= corrida.fin - 1 ? "Finalizada" : "En pausa"}
              </span>
            </div>
            <div className="modo-y-comparacion">
              <SelectorCentinel activo={centinelActivo} cambiar={cambiarModo} />
              <a className="boton secundario" href="/?vista=comparar" onClick={cambiarVista}>Comparar en planta</a>
            </div>
            <Reloj corrida={corrida} actual={actual} reproduciendo={reproduciendo} velocidad={velocidad} cambiaVelocidad={cambiaVelocidad} toggle={toggle} mover={mover} />
            <div className="acciones-simulacion">
              <button className="boton secundario mostrar-zonas" type="button" ref={botonZonas} aria-expanded={zonasAbiertas} aria-controls="zonas-simulacion"
                onClick={() => fijarZonasAbiertas(!zonasAbiertas)}>Zonas</button>
              <div className="zonas-simulacion" id="zonas-simulacion" data-abierto={zonasAbiertas}>
                <Zonas zona={zona} activarZona={(id) => {
                  activarZona(id);
                  if (zonasAbiertas) {
                    fijarZonasAbiertas(false);
                    botonZonas.current?.focus({ preventScroll: true });
                  }
                }} />
              </div>
              <div className="controles-vista" role="group" aria-label="Cámara">
                <BotonIcono icono={Plus} titulo="Acercar cámara" onClick={() => escena.current?.zoom(1.21)} disabled={!plantaLista} />
                <BotonIcono icono={Minus} titulo="Alejar cámara" onClick={() => escena.current?.zoom(1 / 1.21)} disabled={!plantaLista} />
                <BotonIcono icono={Crosshair} titulo="Restablecer cámara" onClick={() => { fijarZona(null); escena.current?.reiniciar(); }} disabled={!plantaLista} />
              </div>
              <button className="boton nueva-corrida" type="button" onClick={verConfiguracion}><SlidersHorizontal size={16} strokeWidth={1.6} /> Nueva corrida</button>
            </div>
          </section>
        </div>
        <aside className="panel-operacion" aria-label="Actividad de la corrida" data-abierto={panelAbierto}>
          <header className="panel-operacion-cabecera">
            <h2 hidden={!panelAbierto}>Actividad de la planta</h2>
            <button className="boton secundario panel-operacion-toggle" type="button" aria-expanded={panelAbierto}
              aria-controls="contenido-panel" aria-label={panelAbierto ? "Ocultar actividad de la corrida" : "Mostrar actividad de la corrida"}
              onClick={() => fijarPanelAbierto(!panelAbierto)}>
              {panelAbierto ? <PanelRightClose size={17} aria-hidden="true" /> : <><PanelRightOpen size={17} aria-hidden="true" /> Actividad</>}
            </button>
          </header>
          <div className="panel-operacion-contenido" id="contenido-panel" role="region" aria-label="Resumen e incidencias"
            tabIndex={0} hidden={!panelAbierto}>
            <PanelSeguimientoMemo navegar={cambiarVista} grupos={seguimiento} activo={centinelActivo} abrir={abrirIncidencia}
              inicio={corrida?.inicio} avisos={avisos} panelIncidencias={panelIncidencias} />
            <ParteOperativoMemo resumen={resumen} avisos={avisos} />
          </div>
          <footer className="panel-operacion-pie" hidden={!panelAbierto}>
            <a className="boton secundario enlace-bitacoras" href="#actividad-corrida">
              Ver bitácoras <ArrowDown size={16} aria-hidden="true" />
            </a>
          </footer>
        </aside>
      </section>
      <BitacorasMemo actividad={actividad} diaActivo={inicioDia} soloIncidencias={soloIncidencias}
        filtrar={filtrarIncidencias} abrirDetalle={abrirDetalle} />
    </main>
    <DetalleIncidencia seleccion={incidencia} activo={centinelActivo} opciones={opciones}
      revision={corrida?.revisionAgentes} inicio={corrida?.inicio} cerrar={() => fijarIncidencia(null)} abrirHecho={abrirDetalle} />
    <DetalleHecho evento={seleccion} cerrar={() => fijarSeleccion(null)} ubicar={ubicar} />
    <ConfiguracionModal visible={configurar} opciones={configSolicitada.current} lago={lago} cerrar={() => fijarConfigurar(false)} iniciar={(config) => {
      fijarConfigurar(false);
      abrir(config);
    }} />
  </>;
}

createRoot(document.getElementById("root")).render(<App />);
